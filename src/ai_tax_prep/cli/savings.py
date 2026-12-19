"""A local, optional review shared by the manual and upload interviews."""

from rich.console import Console

from ai_tax_prep.core.tax_profile import TaxProfile
from ai_tax_prep.tax.engine import TaxCalculationUnavailableError, TaxEngine
from ai_tax_prep.tax.savings import apply_savings_amount, savings_questions


def review_savings(profile: TaxProfile, engine: TaxEngine, save, console: Console) -> None:
    questions = [q for q in savings_questions(profile) if not q.answer]
    if not questions:
        return
    try:
        if console.input(
            f"Check {len(questions)} potential tax savings before estimating? (yes/skip) "
        ).strip().lower() not in {"yes", "y"}:
            return
        for q in questions:
            console.print(f"\n[bold]{q.title}[/bold] · {q.reason}")
            console.print(q.prompt)
            console.print(q.guidance)
            console.print(q.source)
            choice = console.input("Yes / no / later / checked / stop: ").strip().lower()
            if choice == "stop":
                return
            if choice in {"no", "n"}:
                profile.interview_state.savings_answers[q.id] = "no"
            elif choice == "checked":
                profile.interview_state.savings_answers[q.id] = "checked"
            elif choice in {"yes", "y"} and q.section:
                raw = console.input("Verified annual amount (blank to flag for review): $").strip()
                if raw:
                    try:
                        amount = float(raw.replace(",", ""))
                        if engine.settings.pe_mode == "api" and console.input(
                            "Send baseline and scenario to PolicyEngine for this preview? (yes/no) "
                        ).strip().lower() not in {"yes", "y"}:
                            profile.interview_state.savings_answers[q.id] = "follow_up"
                            save()
                            continue
                        result = engine.what_if(profile, {"savings_id": q.id, "savings_amount": amount})
                        change = result["difference"]["total_tax_change"]
                        console.print(f"Estimated change in total tax: {change:+,.2f} USD (negative means lower tax).")
                        console.print("Engine: " + result["scenario"]["engine_used"])
                        for warning in result["scenario"]["warnings"]:
                            console.print(warning, markup=False)
                        if console.input("Save this verified amount? (yes/no) ").strip().lower() in {"yes", "y"}:
                            apply_savings_amount(profile, q.id, amount)
                            save()
                            continue
                    except (ValueError, TaxCalculationUnavailableError) as exc:
                        console.print(f"Unable to preview. {exc}", markup=False)
                profile.interview_state.savings_answers[q.id] = "follow_up"
            else:
                profile.interview_state.savings_answers[q.id] = "follow_up"
            save()
        for q in savings_questions(profile):
            if q.answer == "follow_up":
                console.print(f"Review later: {q.title} · {q.source}")
    except (EOFError, KeyboardInterrupt):
        console.print("Stopped the savings review. Prior answers were saved.")
