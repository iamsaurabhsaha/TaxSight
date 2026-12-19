"""CLI interview command — interactive terminal interview loop."""

import typer
from rich.console import Console
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn

from ai_tax_prep.core.interview_engine import InterviewEngine
from ai_tax_prep.core.interview_steps import get_step
from ai_tax_prep.core.session import SessionManager

console = Console()

HELP_TEXT = """
[bold]Available commands during the interview:[/bold]
  /skip    — Skip the current step (if optional)
  /back    — Go back to the previous step
  /status  — Show progress and collected data
  /help    — Show this help message
  /quit    — Save and exit (you can resume later)

[bold]Document upload:[/bold]
  During the document upload step, type a file path to upload:
    ~/Documents/w2.png
    /path/to/1099.pdf
  Extracted values are staged until you explicitly accept, correct, or reject them.
  Type 'done' when finished uploading.
"""


def run_interview(
    session_name: str | None = None,
    session_id: str | None = None,
):
    """Run the interactive tax interview."""
    manager = SessionManager()

    # Find session
    session = None
    if session_id:
        session = manager.get_session(session_id)
    elif session_name:
        session = manager.get_session_by_name(session_name)

    if not session:
        console.print("[red]Session not found.[/red] Create one first with: taxsight session create --name <name>")
        raise typer.Exit(1)

    console.print()
    console.print(
        Panel(
            f"[bold]TaxSight Interview[/bold] — {session.name} (Tax Year {session.tax_year})\n"
            f"Type [bold]/help[/bold] for commands, [bold]/quit[/bold] to save and exit.",
            border_style="blue",
        )
    )
    console.print()

    # Initialize engine
    try:
        engine = InterviewEngine(session_id=session.id)
    except Exception as e:
        console.print(f"[red]Error initializing interview:[/red] {e}")
        raise typer.Exit(1)

    # Generate opening message for current step
    _display_step_message(engine)

    # Main interview loop
    while True:
        console.print()
        try:
            user_input = console.input("[bold green]You:[/bold green] ").strip()
        except (KeyboardInterrupt, EOFError):
            console.print("\n[dim]Saving progress and exiting...[/dim]")
            break

        if not user_input:
            # Empty input = done uploading (if documents were uploaded)
            doc_summary = engine._get_document_summary()
            if "No documents uploaded" not in doc_summary:
                if _finish_document_upload(engine):
                    break
                continue
            continue

        # "done" / "Done" also triggers document review
        if user_input.lower().strip() == "done":
            doc_summary = engine._get_document_summary()
            if "No documents uploaded" not in doc_summary:
                if _finish_document_upload(engine):
                    break
                continue
            # No docs, treat as regular input

        # Check for file paths on ANY income-related step (not just document_upload)
        # This handles cases where the step already advanced but user still has documents
        # Check for file paths on ANY step — users may paste documents at any point
        if True:
            cleaned = user_input.replace("\\ ", " ")
            first_word = cleaned.split()[0] if cleaned.split() else cleaned
            is_slash_cmd = first_word.lower() in ("/skip", "/back", "/status", "/help", "/quit", "/exit")
            if not is_slash_cmd and not cleaned.lower() == "done" and _looks_like_file_path(first_word):
                _handle_multi_upload(engine, user_input)
                continue

        # Handle slash commands
        if user_input.startswith("/") and user_input.split()[0].lower() in (
            "/skip",
            "/back",
            "/status",
            "/help",
            "/quit",
            "/exit",
        ):
            command = user_input.lower().split()[0]

            if command == "/quit" or command == "/exit":
                console.print("[dim]Progress saved. You can resume with:[/dim]")
                console.print(f'  taxsight interview --name "{session.name}"')
                break

            elif command == "/help":
                console.print(HELP_TEXT)
                continue

            elif command == "/status":
                status = engine.get_status_display()
                console.print(Panel(status, title="Interview Status", border_style="cyan"))
                continue

            elif command == "/back":
                prev = engine.go_back()
                if prev:
                    console.print(f"[dim]Going back to: {get_step(prev).title}[/dim]")
                    console.print()
                    _display_step_message(engine)
                else:
                    console.print("[dim]Already at the first step.[/dim]")
                continue

            elif command == "/skip":
                step = engine.get_current_step()
                if step and step.skippable:
                    from ai_tax_prep.core.interview_steps import get_next_step

                    next_id = get_next_step(step.id, engine.profile)
                    if next_id:
                        engine.current_step_id = next_id
                        engine._update_session_step(next_id)
                        console.print(f"[dim]Skipped. Moving to: {get_step(next_id).title}[/dim]")
                        console.print()
                        _display_step_message(engine)
                    else:
                        console.print("[dim]No next step to skip to.[/dim]")
                else:
                    console.print("[dim]This step cannot be skipped.[/dim]")
                continue

            else:
                console.print(f"[dim]Unknown command: {command}. Type /help for options.[/dim]")
                continue

        # Process user input through the engine
        with Progress(
            SpinnerColumn(),
            TextColumn("[dim]Thinking...[/dim]"),
            console=console,
            transient=True,
        ):
            result = engine.process_user_input(user_input)

        # Display response
        response = result["response"]
        if response:
            console.print()
            console.print(f"[bold blue]Assistant:[/bold blue] {response}")

        # Display any warnings
        for warning in result.get("warnings", []):
            console.print()
            console.print(Panel(warning, title="Note", border_style="yellow"))

        # Handle action
        action = result["action"]
        if action == "complete":
            console.print()
            # The core state machine reaches its terminal step before the
            # calculation is attempted. Keep the session resumable unless the
            # calculation itself succeeds.
            _set_session_status(engine, "in_progress")
            if _run_auto_calculate(engine, session):
                _set_session_status(engine, "completed")
            break

        elif action == "next":
            # Auto-generate the next step's opening message
            console.print()
            _display_step_message(engine)


def _display_step_message(engine: InterviewEngine):
    """Display the step header and LLM's opening message."""
    step = engine.get_current_step()
    if not step:
        return

    progress = engine.get_progress()
    console.print(f"[dim]({progress['progress_pct']}%) {step.category.upper()} — {step.title}[/dim]")

    # Stream the response
    console.print()
    console.print("[bold blue]Assistant:[/bold blue] ", end="")

    try:
        for chunk in engine.stream_step_message():
            console.print(chunk, end="", highlight=False)
        console.print()  # Newline after streaming
    except Exception:
        # Fallback to non-streaming
        console.print()
        try:
            msg = engine.generate_step_message()
            console.print(f"[bold blue]Assistant:[/bold blue] {msg}")
        except Exception as e2:
            console.print(f"[red]Error generating message:[/red] {e2}")
            console.print("[dim]You can still type your answer or /skip to continue.[/dim]")


def _handle_multi_upload(engine: InterviewEngine, raw_input: str):
    """Parse input that may contain one or multiple file paths and upload each."""
    import re
    from pathlib import Path

    raw = raw_input.strip()

    # Remove trailing "done" if user appended it
    if raw.lower().endswith(" done"):
        raw = raw[:-5].strip()

    # Replace backslash-escaped spaces with regular spaces
    raw = raw.replace("\\ ", " ")

    # Insert a newline between files at extension boundaries:
    # ".pdf /Users" becomes ".pdf\n/Users", ".png ~/Doc" becomes ".png\n~/Doc"
    raw = re.sub(r"\.(pdf|png|jpg|jpeg|tiff|bmp|gif|webp)\s+(?=[/~])", r".\1\n", raw, flags=re.IGNORECASE)

    # Split by newlines to get individual paths
    paths = [p.strip() for p in raw.split("\n") if p.strip()]

    # Validate each path exists
    valid_paths = []
    not_found = []
    for p in paths:
        expanded = Path(p).expanduser()
        if expanded.exists():
            valid_paths.append(str(expanded))
        else:
            not_found.append(p)

    if not valid_paths and not_found:
        console.print("[red]File(s) not found:[/red]")
        for nf in not_found[:3]:
            console.print(f"  {nf}")
        console.print("[dim]Check the path and try again, or press Enter to skip.[/dim]")
        return

    # Upload each file
    success_count = 0
    for file_path in valid_paths:
        if _handle_document_upload(engine, file_path):
            success_count += 1

    if not_found:
        console.print()
        console.print(f"[yellow]Could not find {len(not_found)} file(s):[/yellow]")
        for nf in not_found:
            console.print(f"  [dim]{nf}[/dim]")

    console.print()
    console.print(f"[green]Staged {success_count} document(s) for review.[/green]")
    console.print()
    console.print("[bold]Paste more file paths to upload, or press Enter to review and calculate your taxes.[/bold]")


def _run_auto_calculate(engine: InterviewEngine, session) -> bool:
    """Calculate and display results; return whether calculation succeeded."""
    from ai_tax_prep.export.templates import format_currency
    from ai_tax_prep.tax.engine import TaxEngine

    console.print(Panel("[bold]Calculating your tax estimate...[/bold]", border_style="green"))

    calculation_succeeded = False
    try:
        tax_engine = TaxEngine(session_id=session.id)
        from ai_tax_prep.cli.savings import review_savings

        review_savings(engine.profile, tax_engine, lambda: engine._save_profile(), console)
        result = tax_engine.calculate(engine.profile)
        calculation_succeeded = True

        federal_ro = result.get("federal_refund_or_owed", 0)
        state_ro = result.get("state_refund_or_owed", 0)
        total_ro = result.get("total_refund_or_owed", 0)

        # Step-by-step breakdown
        breakdown = []
        breakdown.append("[bold underline]INCOME[/bold underline]")
        breakdown.append(f"  Wages (W-2):                {format_currency(engine.profile.income.total_wages())}")
        interest = engine.profile.income.total_interest()
        if interest > 0:
            breakdown.append(f"  Interest Income:            {format_currency(interest)}")
        dividends = engine.profile.income.total_dividends()
        if dividends > 0:
            qual = engine.profile.income.total_qualified_dividends()
            breakdown.append(
                f"  Dividends:                  {format_currency(dividends)} ({format_currency(qual)} qualified)"
            )
        se = engine.profile.income.total_self_employment()
        if se > 0:
            breakdown.append(f"  Self-Employment:            {format_currency(se)}")
        cg = engine.profile.federal_capital_income()
        if cg != 0:
            breakdown.append(f"  Capital Gains/Losses:       {format_currency(cg)}")
        rental = engine.profile.income.total_rental()
        if rental != 0:
            breakdown.append(f"  Rental Income:              {format_currency(rental)}")
        retirement = engine.profile.income.total_retirement()
        if retirement > 0:
            breakdown.append(f"  Retirement (taxable):       {format_currency(retirement)}")
        breakdown.append(
            f"  [bold]Total Gross Income:        {format_currency(result.get('total_gross_income', 0))}[/bold]"
        )

        breakdown.append("")
        breakdown.append("[bold underline]ADJUSTMENTS[/bold underline]")
        adj = engine.profile.adjustments
        if adj.student_loan_interest > 0:
            breakdown.append(
                f"  Student Loan Interest:      {format_currency(adj.student_loan_interest)} (before limits)"
            )
        if adj.hsa_contributions > 0:
            breakdown.append(f"  HSA Contributions:          {format_currency(adj.hsa_contributions)}")
        if adj.ira_contributions > 0:
            breakdown.append(f"  IRA Contributions:          {format_currency(adj.ira_contributions)}")
        if adj.educator_expenses:
            breakdown.append(f"  Educator expenses:          {format_currency(adj.educator_expenses)}")
        if adj.self_employment_health_insurance:
            breakdown.append(f"  SE health insurance:        {format_currency(adj.self_employment_health_insurance)}")
        if adj.total() == 0:
            breakdown.append("  (none)")
        breakdown.append(f"  [bold]Adjusted Gross Income:     {format_currency(result.get('agi', 0))}[/bold]")

        breakdown.append("")
        breakdown.append("[bold underline]DEDUCTIONS[/bold underline]")
        if result.get("itemizes"):
            breakdown.append("  Method: Itemized")
            breakdown.append(f"  Itemized Total:             {format_currency(result.get('itemized_total', 0))}")
        else:
            breakdown.append("  Method: Standard Deduction")
            breakdown.append(f"  Standard Deduction:         {format_currency(result.get('standard_deduction', 0))}")
        breakdown.append(
            f"  [bold]Taxable Income:            {format_currency(result.get('taxable_income', 0))}[/bold]"
        )

        breakdown.append("")
        breakdown.append("[bold underline]FEDERAL TAX[/bold underline]")
        breakdown.append(f"  Income Tax:                 {format_currency(result.get('federal_income_tax', 0))}")
        se_tax = result.get("self_employment_tax", 0)
        if se_tax > 0:
            breakdown.append(f"  Self-Employment Tax:        {format_currency(se_tax)}")
        breakdown.append(
            f"  [bold]Total Federal Tax:         {format_currency(result.get('total_federal_tax', 0))}[/bold]"
        )

        if result.get("eitc", 0) > 0 or result.get("child_tax_credit", 0) > 0:
            breakdown.append("")
            breakdown.append("[bold underline]CREDITS[/bold underline]")
            if result.get("eitc", 0) > 0:
                breakdown.append(f"  Earned Income Credit:       {format_currency(result['eitc'])}")
            if result.get("child_tax_credit", 0) > 0:
                breakdown.append(f"  Child Tax Credit:           {format_currency(result['child_tax_credit'])}")

        breakdown.append("")
        breakdown.append("[bold underline]STATE TAX ({})[/bold underline]".format(result.get("state", "")))
        breakdown.append(f"  State Income Tax:           {format_currency(result.get('state_income_tax', 0))}")

        breakdown.append("")
        breakdown.append("[bold underline]PAYMENTS & WITHHOLDING[/bold underline]")
        breakdown.append(f"  Federal Withholding:        {format_currency(result.get('federal_withholding', 0))}")
        if result.get("estimated_federal_payments", 0) > 0:
            breakdown.append(f"  Estimated Payments:         {format_currency(result['estimated_federal_payments'])}")
        breakdown.append(f"  State Withholding:          {format_currency(result.get('state_withholding', 0))}")

        breakdown.append("")
        breakdown.append("[bold underline]RESULT[/bold underline]")
        if federal_ro >= 0:
            breakdown.append(f"  [green]Federal Refund:            {format_currency(federal_ro)}[/green]")
        else:
            breakdown.append(f"  [red]Federal Amount Owed:       {format_currency(abs(federal_ro))}[/red]")
        if state_ro >= 0:
            breakdown.append(f"  [green]State Refund:              {format_currency(state_ro)}[/green]")
        else:
            breakdown.append(f"  [red]State Amount Owed:         {format_currency(abs(state_ro))}[/red]")

        breakdown.append("")
        if total_ro >= 0:
            breakdown.append(f"  [bold green]>>> NET POSITIVE BALANCE: {format_currency(total_ro)} <<<[/bold green]")
        else:
            breakdown.append(f"  [bold red]>>> NET NEGATIVE BALANCE: {format_currency(abs(total_ro))} <<<[/bold red]")
        breakdown.append("")
        breakdown.append(f"  Effective Tax Rate: {result.get('effective_total_rate', 0):.1f}%")

        console.print(Panel("\n".join(breakdown), title="Tax Estimate Breakdown", border_style="cyan"))

        # Show warnings
        for warning in result.get("warnings", []):
            console.print(Panel(warning, title="Note", border_style="yellow"))

        # Show suggestions summary
        suggestions = result.get("deduction_credit_suggestions", [])
        applicable = [s for s in suggestions if s.get("applies") is True]
        if applicable:
            console.print()
            console.print("[bold]Credits already included in this estimate[/bold]")
            for s in applicable[:3]:
                value = f" ({format_currency(s['estimated_value'])})" if s.get("estimated_value") else ""
                console.print(f"  [green]•[/green] {s['name']}{value}")

        console.print()
        console.print(
            "[dim]Disclaimer: This is an estimate for informational purposes only. Not professional tax advice.[/dim]"
        )

        # Interactive post-calculation prompts
        console.print()
        gen_pdf = (
            console.input("[bold green]Would you like to generate a PDF report? (yes/no):[/bold green] ")
            .strip()
            .lower()
        )
        if gen_pdf in ("yes", "y"):
            from pathlib import Path

            from ai_tax_prep.export.pdf_report import generate_report as gen_report

            output_path = Path(f"tax_report_{session.name}_{result['tax_year']}.pdf")
            with console.status("Generating PDF..."):
                explanation = tax_engine.explain_results(result)
                gen_report(result, output_path, explanation)
            console.print(f"[green]PDF saved to:[/green] {output_path.absolute()}")

        console.print()
        do_whatif = (
            console.input("[bold green]Would you like to explore any what-if scenarios? (yes/no):[/bold green] ")
            .strip()
            .lower()
        )
        if do_whatif in ("yes", "y"):
            _run_whatif_loop(tax_engine, engine.profile, session, format_currency)

        console.print()
        console.print("[bold]Thank you for using TaxSight![/bold]")
        console.print(
            "For feedback or questions: [link=https://www.linkedin.com/in/iamsaurabhsaha/]linkedin.com/in/iamsaurabhsaha[/link]"
        )
        console.print()

        return True

    except Exception as e:
        if calculation_succeeded:
            console.print(f"[yellow]The calculation succeeded, but a follow-up step failed:[/yellow] {e}")
        else:
            console.print(f"[red]Error calculating taxes:[/red] {e}")
            console.print('You can try manually: taxsight calculate --name "' + session.name + '"')
        return calculation_succeeded


def _run_whatif_loop(tax_engine, profile, session, format_currency):
    """Interactive what-if scenario loop."""
    console.print()
    console.print("[bold]What-if Scenarios[/bold] — see how changes affect your taxes.")
    console.print("[dim]Type 'done' when finished exploring.[/dim]")
    console.print()
    console.print("Examples you can try:")
    console.print("  • ira_contribution=7000")
    console.print("  • hsa_contribution=4150")
    console.print("  • charitable_donation=5000")
    console.print("  • additional_income=10000")
    console.print()

    while True:
        try:
            scenario_input = console.input("[bold green]What-if scenario (or 'done'):[/bold green] ").strip()
        except (KeyboardInterrupt, EOFError):
            break

        if not scenario_input or scenario_input.lower() == "done":
            break

        # Parse scenario
        changes = {}
        for part in scenario_input.split(","):
            if "=" in part:
                key, value = part.strip().split("=", 1)
                try:
                    changes[key.strip()] = float(value.strip())
                except ValueError:
                    changes[key.strip()] = value.strip()

        if not changes:
            console.print("[dim]Format: key=value (e.g., ira_contribution=7000)[/dim]")
            continue

        with console.status("Calculating scenario..."):
            result = tax_engine.what_if(profile, changes)

        diff = result["difference"]
        console.print()
        if diff["total_tax_change"] < 0:
            console.print(f"  [green]Tax savings: {format_currency(abs(diff['total_tax_change']))}[/green]")
            console.print(f"  [green]Refund change: +{format_currency(abs(diff['refund_change']))}[/green]")
        elif diff["total_tax_change"] > 0:
            console.print(f"  [yellow]Tax increase: {format_currency(diff['total_tax_change'])}[/yellow]")
            console.print(f"  [yellow]Refund change: {format_currency(diff['refund_change'])}[/yellow]")
        else:
            console.print("  [dim]No change in taxes.[/dim]")
        console.print()

    console.print("[dim]Done exploring what-if scenarios.[/dim]")


def _set_session_status(engine: InterviewEngine, status: str) -> None:
    """Persist CLI completion state without relying on the interview terminal step."""
    from ai_tax_prep.db.repository import SessionRepository

    db = engine._get_db()
    try:
        SessionRepository(db).update_status(engine.session_id, status)
    finally:
        db.close()


def _parse_review_corrections(existing: dict, raw: str) -> dict:
    """Merge JSON or ``field=value`` corrections into staged extracted data."""
    import json

    from ai_tax_prep.documents.parser import _safe_bool, _safe_float

    raw = raw.strip()
    if not raw:
        raise ValueError("Enter at least one corrected field")

    if raw.startswith("{"):
        corrections = json.loads(raw)
        if not isinstance(corrections, dict):
            raise ValueError("Corrections JSON must be an object")
    else:
        separator = ";" if ";" in raw else ","
        corrections = {}
        for entry in raw.split(separator):
            if "=" not in entry:
                raise ValueError("Use field=value corrections separated by semicolons")
            key, value = entry.split("=", 1)
            key = key.strip()
            if not key:
                raise ValueError("Correction field names cannot be empty")
            corrections[key] = value.strip()

    merged = dict(existing)
    for key, value in corrections.items():
        current = existing.get(key)
        if isinstance(current, bool):
            merged[key] = _safe_bool(value, key)
        elif isinstance(current, int) and not isinstance(current, bool):
            number = _safe_float(value, key)
            if not number.is_integer():
                raise ValueError(f"{key} must be a whole number")
            merged[key] = int(number)
        elif isinstance(current, float):
            merged[key] = _safe_float(value, key)
        else:
            merged[key] = value
    return merged


def _review_and_apply_documents(engine: InterviewEngine, parser, documents: list[dict]) -> bool:
    """Resolve every staged document; return false while any review remains open."""
    for document in documents:
        if document.get("applied") or document.get("review_status") == "rejected":
            continue

        document_id = document.get("id") or document.get("document_id")
        status = document.get("review_status", "pending")

        try:
            if status in {"accepted", "corrected"}:
                engine.profile = parser.apply_reviewed_document(document_id, engine.profile)
                continue

            if status != "pending":
                console.print(
                    f"[yellow]Document {document.get('original_filename', document_id)} "
                    "has an unresolved review status.[/yellow]"
                )
                return False

            filename = document.get("original_filename") or document_id
            action = console.input(
                f"[bold green]Review {filename}: accept, correct, reject, upload more, or later?[/bold green] "
            ).strip()
            normalized = action.lower()

            cleaned_action = action.replace("\\ ", " ")
            if _looks_like_file_path(cleaned_action):
                _handle_document_upload(engine, cleaned_action)
                return False
            if normalized in {"upload", "upload more", "more"}:
                console.print("[dim]Paste the additional document path to upload it.[/dim]")
                return False
            if normalized in {"", "no", "n", "later", "cancel"}:
                console.print("[dim]Review is still pending; nothing was applied or calculated.[/dim]")
                return False

            if normalized in {"accept", "accepted", "yes", "y"}:
                parser.review_document(document_id, "accept")
                engine.profile = parser.apply_reviewed_document(document_id, engine.profile)
                console.print(f"[green]Accepted and applied {filename}.[/green]")
            elif normalized in {"correct", "correction", "edit"}:
                raw_corrections = console.input(
                    "[bold green]Enter corrections as field=value separated by semicolons, or as JSON:[/bold green] "
                )
                corrected_data = _parse_review_corrections(document.get("extracted_data", {}), raw_corrections)
                parser.review_document(
                    document_id,
                    "correct",
                    corrected_data=corrected_data,
                )
                engine.profile = parser.apply_reviewed_document(document_id, engine.profile)
                console.print(f"[green]Corrected and applied {filename}.[/green]")
            elif normalized in {"reject", "rejected"}:
                parser.review_document(document_id, "reject")
                console.print(f"[dim]Rejected {filename}; its values were not applied.[/dim]")
            else:
                console.print("[dim]Choose accept, correct, reject, upload more, or later.[/dim]")
                return False
        except (ValueError, TypeError, KeyError) as exc:
            console.print(f"[red]Could not complete document review:[/red] {exc}")
            return False

    unresolved = [
        document
        for document in parser.get_documents()
        if not document.get("applied") and document.get("review_status") != "rejected"
    ]
    if unresolved:
        console.print(
            f"[yellow]{len(unresolved)} document review(s) remain unresolved; calculation has not started.[/yellow]"
        )
        return False
    return True


def _finish_document_upload(engine: InterviewEngine) -> bool:
    """Review staged documents and calculate only after every review resolves."""
    from ai_tax_prep.documents.parser import DocumentParser

    parser = DocumentParser(engine.session_id, engine.llm)
    documents = parser.get_documents()
    if not documents:
        console.print()
        console.print("[dim]No documents uploaded. Moving to manual entry...[/dim]")
        # Fall back to manual interview flow
        engine.current_step_id = "income_sources"
        engine._update_session_step("income_sources")
        _display_step_message(engine)
        return False

    # Staged extraction is reference material only until each document is
    # explicitly accepted or corrected below.
    docs = engine._get_document_summary()
    console.print()
    console.print(Panel(docs, title="Documents Staged for Review", border_style="blue"))
    console.print()

    if not _review_and_apply_documents(engine, parser, documents):
        return False

    # Quick questions that documents can't answer
    console.print()
    dependents = (
        "already_recorded"
        if engine.profile.personal_info.dependents
        else console.input("[bold green]Do you have any dependents? (yes/no):[/bold green] ").strip().lower()
    )
    if dependents == "already_recorded":
        console.print(
            f"[dim]Keeping {len(engine.profile.personal_info.dependents)} dependent(s) already in the profile.[/dim]"
        )
    elif dependents in ("yes", "y"):
        num = console.input(
            "[bold green]How many, and their ages? (e.g., '2 kids, ages 5 and 8'):[/bold green] "
        ).strip()
        engine._save_message("user", f"Dependents: {num}")
        # Parse basic dependent info
        import re

        age_text = re.split(r"\bages?\b", num, maxsplit=1, flags=re.IGNORECASE)
        ages = re.findall(r"\b(\d{1,3})\b", age_text[-1])
        if len(age_text) == 1 and len(ages) > 1 and int(ages[0]) == len(ages) - 1:
            ages = ages[1:]
        from ai_tax_prep.core.tax_profile import Dependent

        try:
            parsed_dependents = [Dependent(relationship="child", age=int(age_str)) for age_str in ages]
        except ValueError as exc:
            console.print(f"[red]Invalid dependent age:[/red] {exc}")
            return False
        engine.profile.personal_info.dependents.extend(parsed_dependents)
        engine._save_profile()
        console.print(f"[dim]Added {len(ages)} dependent(s).[/dim]")

    console.print()
    deduction = (
        console.input("[bold green]Standard deduction or itemized? (standard/itemized/auto):[/bold green] ")
        .strip()
        .lower()
    )
    if deduction == "itemized":
        engine.profile.use_itemized = True
        console.print("[dim]Using itemized deductions.[/dim]")
        console.print()
        console.print("[dim]I'll need a few amounts:[/dim]")
        try:
            salt = console.input("  Actual state/local taxes paid (SALT): $").strip()
            mortgage = console.input("  Mortgage interest: $").strip()
            charity = console.input("  Charitable donations: $").strip()
            from ai_tax_prep.documents.parser import _safe_float

            parsed_salt = _safe_float(salt, "state/local taxes")
            parsed_mortgage = _safe_float(mortgage, "mortgage interest")
            parsed_charity = _safe_float(charity, "charitable donations")
            engine.profile.itemized_deductions.state_local_taxes = parsed_salt
            engine.profile.itemized_deductions.mortgage_interest = parsed_mortgage
            engine.profile.itemized_deductions.charitable_cash = parsed_charity
            total = engine.profile.itemized_deductions.total()
            console.print(f"[dim]Itemized total: ${total:,.2f}[/dim]")
        except (KeyboardInterrupt, EOFError):
            console.print("[dim]Itemized entry canceled; calculation has not started.[/dim]")
            return False
        except ValueError as exc:
            console.print(f"[red]Invalid itemized amount:[/red] {exc}")
            return False
    elif deduction == "auto":
        engine.profile.use_itemized = None
        console.print("[dim]Auto mode — I'll compare both and use whichever saves you more.[/dim]")
    else:
        engine.profile.use_itemized = False
        console.print(
            "[dim]Using the 2025 standard deduction ($15,750 single/MFS; $31,500 MFJ/QSS; $23,625 HOH).[/dim]"
        )

    engine._save_profile()

    # Go straight to calculation — no more LLM chat steps
    console.print()
    # Need session object for _run_auto_calculate
    from ai_tax_prep.core.session import SessionManager

    mgr = SessionManager()
    session = mgr.get_session(engine.session_id)
    if not session:
        console.print("[red]Session not found; calculation has not started.[/red]")
        return False
    if not _run_auto_calculate(engine, session):
        _set_session_status(engine, "in_progress")
        return False
    _set_session_status(engine, "completed")
    return True


def _looks_like_file_path(text: str) -> bool:
    """Check if input looks like a file path."""
    from pathlib import Path

    text = text.strip().replace("\\ ", " ")
    if not text:
        return False
    # Common file path indicators
    if text.startswith(("~/", "/", "./", "../")):
        return True
    if any(text.lower().endswith(ext) for ext in (".png", ".jpg", ".jpeg", ".pdf", ".tiff", ".bmp", ".gif", ".webp")):
        return True
    # Check if the expanded path actually exists
    try:
        return Path(text).expanduser().exists()
    except Exception:
        return False


def _handle_document_upload(engine: InterviewEngine, file_path: str) -> bool:
    """Parse and stage a document without implying that values were applied."""
    from ai_tax_prep.documents.schemas import DOC_TYPE_NAMES

    console.print(f"\n[dim]Uploading {file_path}...[/dim]")

    with console.status("Parsing document with AI vision..."):
        result = engine.upload_document(file_path)

    if not result["success"]:
        console.print(f"[red]Error:[/red] {result['error']}")
        console.print("[dim]Try another file or type 'done' to continue.[/dim]")
        return False

    doc_type = result["doc_type"]
    confidence = result["confidence"]
    data = result["extracted_data"]
    label = DOC_TYPE_NAMES.get(doc_type, doc_type)
    conf_color = "green" if confidence >= 0.85 else "yellow" if confidence >= 0.6 else "red"

    console.print()
    console.print(
        Panel(
            f"[bold]Document:[/bold] {label}\n[bold]Confidence:[/bold] [{conf_color}]{confidence:.0%}[/{conf_color}]",
            title="Staged Extraction",
            border_style="blue",
        )
    )

    # Show key extracted fields
    if data:
        for key, value in data.items():
            if value and value != 0 and value != 0.0 and value != "":
                if isinstance(value, float):
                    console.print(f"  {key}: ${value:,.2f}")
                else:
                    console.print(f"  {key}: {value}")

    console.print()
    console.print("[green]Extraction staged for review; no document values have been applied yet.[/green]")
    if result.get("extraction_needs_review"):
        console.print("[yellow]Low confidence — carefully verify the staged values.[/yellow]")

    console.print("[dim]Paste another file path, or press Enter to review & calculate.[/dim]")
    return True
