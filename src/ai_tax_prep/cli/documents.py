"""CLI commands for document upload, listing, and review."""

import math
from pathlib import Path

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from ai_tax_prep.core.session import SessionManager
from ai_tax_prep.documents.parser import DocumentParser
from ai_tax_prep.documents.schemas import DOC_TYPE_NAMES

console = Console()

docs_app = typer.Typer(help="Upload and manage tax documents.")

VALID_DOC_TYPES = list(DOC_TYPE_NAMES.keys())


@docs_app.command("upload")
def upload(
    file: Path = typer.Argument(..., help="Path to the document image or PDF"),
    session_name: str = typer.Option(..., "--session", "-s", help="Session name"),
    doc_type: str | None = typer.Option(None, "--type", "-t", help=f"Document type: {', '.join(VALID_DOC_TYPES)}"),
):
    """Upload and parse a tax document (W-2, 1099, etc.)."""
    if not file.exists():
        console.print(f"[red]File not found:[/red] {file}")
        raise typer.Exit(1)

    if doc_type and doc_type not in VALID_DOC_TYPES:
        console.print(f"[red]Invalid document type:[/red] {doc_type}")
        console.print(f"Valid types: {', '.join(VALID_DOC_TYPES)}")
        raise typer.Exit(1)

    manager = SessionManager()
    session = manager.get_session_by_name(session_name)
    if not session:
        console.print(f"[red]Session '{session_name}' not found.[/red]")
        raise typer.Exit(1)

    console.print(f"Parsing [bold]{file.name}[/bold]...")

    parser = DocumentParser(session_id=session.id)

    with console.status("Extracting data with OCR + AI vision..."):
        result = parser.parse_document(file, doc_type=doc_type)

    doc_type_label = DOC_TYPE_NAMES.get(result["doc_type"], result["doc_type"])
    confidence = result["confidence"]
    confidence_color = "green" if confidence >= 0.85 else "yellow" if confidence >= 0.6 else "red"

    console.print()
    console.print(
        Panel(
            f"[bold]Document Type:[/bold] {doc_type_label}\n"
            f"[bold]Confidence:[/bold] [{confidence_color}]{confidence:.0%}[/{confidence_color}]\n"
            f"[bold]Needs Review:[/bold] {'Yes' if result['needs_review'] else 'No'}",
            title="Extraction Result",
            border_style="blue",
        )
    )

    # Show extracted data
    if result["extracted_data"]:
        console.print()
        console.print("[bold]Extracted Fields:[/bold]")
        for key, value in result["extracted_data"].items():
            if value and value != 0 and value != 0.0:
                if isinstance(value, float):
                    console.print(f"  {key}: ${value:,.2f}")
                else:
                    console.print(f"  {key}: {value}")

    if result["needs_review"]:
        console.print()
        console.print("[yellow]This document needs review due to low confidence.[/yellow]")
        console.print(
            "Run [bold]taxsight docs review --session "
            f'"{session_name}" --id {result["document_id"][:8]}[/bold] to verify it.'
        )

    if result.get("duplicate"):
        console.print("[yellow]This exact file was already added; it was not imported twice.[/yellow]")
    else:
        console.print(
            "[cyan]The values are staged only.[/cyan] They will not affect your estimate "
            "until you review and accept them."
        )


@docs_app.command("list")
def list_docs(
    session_name: str = typer.Option(..., "--session", "-s", help="Session name"),
):
    """List all uploaded documents for a session."""
    manager = SessionManager()
    session = manager.get_session_by_name(session_name)
    if not session:
        console.print(f"[red]Session '{session_name}' not found.[/red]")
        raise typer.Exit(1)

    parser = DocumentParser(session_id=session.id)
    docs = parser.get_documents()

    if not docs:
        console.print("[dim]No documents uploaded yet.[/dim]")
        return

    table = Table(title="Uploaded Documents")
    table.add_column("Type", style="bold")
    table.add_column("File")
    table.add_column("Confidence")
    table.add_column("Status")
    table.add_column("Applied")
    table.add_column("ID", style="dim")

    for doc in docs:
        conf = doc["confidence"]
        conf_color = "green" if conf >= 0.85 else "yellow" if conf >= 0.6 else "red"
        table.add_row(
            DOC_TYPE_NAMES.get(doc["doc_type"], doc["doc_type"]),
            Path(doc["file_path"]).name,
            f"[{conf_color}]{conf:.0%}[/{conf_color}]",
            doc.get("review_status", "pending").title(),
            "Yes" if doc.get("applied") else "No",
            doc["id"][:8],
        )

    console.print(table)


def _find_document(documents: list[dict], document_id: str | None) -> dict:
    if document_id:
        matches = [doc for doc in documents if doc["id"].startswith(document_id)]
        if len(matches) != 1:
            raise ValueError("Document ID was not found or is ambiguous")
        return matches[0]
    pending = [doc for doc in documents if doc.get("review_status") == "pending"]
    if len(pending) == 1:
        return pending[0]
    if not pending:
        raise ValueError("There are no documents awaiting review")
    raise ValueError("More than one document needs review; provide --id from docs list")


def _parse_value(raw: str, current):
    if isinstance(current, bool):
        normalized = raw.strip().lower()
        if normalized in {"true", "yes", "1"}:
            return True
        if normalized in {"false", "no", "0"}:
            return False
        raise ValueError("Boolean corrections must be true or false")
    if isinstance(current, (int, float)) and not isinstance(current, bool):
        value = float(raw.replace("$", "").replace(",", "").strip())
        if not math.isfinite(value):
            raise ValueError("Numeric corrections must be finite")
        return value
    return raw.strip()


@docs_app.command("review")
def review_doc(
    session_name: str = typer.Option(..., "--session", "-s", help="Session name"),
    document_id: str | None = typer.Option(None, "--id", help="Document ID or unique prefix"),
    accept: bool = typer.Option(False, "--accept", help="Accept the extracted values"),
    reject: bool = typer.Option(False, "--reject", help="Reject the document"),
    corrections: list[str] | None = typer.Option(
        None,
        "--set",
        help="Correct a field as key=value; may be repeated",
    ),
):
    """Review, correct, and explicitly apply one staged document."""
    if accept and reject:
        console.print("[red]Choose either --accept or --reject, not both.[/red]")
        raise typer.Exit(2)

    manager = SessionManager()
    session = manager.get_session_by_name(session_name)
    if not session:
        console.print(f"[red]Session '{session_name}' not found.[/red]")
        raise typer.Exit(1)

    parser = DocumentParser(session_id=session.id)
    try:
        document = _find_document(parser.get_documents(), document_id)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc

    console.print(
        Panel(
            f"[bold]File:[/bold] {document['original_filename']}\n"
            f"[bold]Type:[/bold] {DOC_TYPE_NAMES.get(document['doc_type'], document['doc_type'])}\n"
            f"[bold]Confidence:[/bold] {document['confidence']:.0%}",
            title="Document Review",
        )
    )
    for key, value in document["extracted_data"].items():
        console.print(f"  [bold]{key}[/bold]: {value}")
    for error in document.get("errors", []):
        console.print(f"[yellow]{error}[/yellow]")

    corrected_data = dict(document["extracted_data"])
    try:
        for correction in corrections or []:
            if "=" not in correction:
                raise ValueError("Corrections must use key=value")
            key, raw = correction.split("=", 1)
            key = key.strip()
            if key not in corrected_data:
                raise ValueError(f"Unknown extracted field: {key}")
            corrected_data[key] = _parse_value(raw, corrected_data[key])
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(2) from exc

    if reject:
        action = "reject"
    elif corrections:
        action = "correct"
    elif accept:
        action = "accept"
    else:
        choice = typer.prompt("Action: accept, reject, or cancel", default="cancel")
        if choice.lower() == "cancel":
            console.print("No changes made.")
            return
        action = choice.lower()

    try:
        reviewed = parser.review_document(
            document["id"],
            action,
            corrected_data if action == "correct" else None,
        )
        if action != "reject":
            profile = manager.get_tax_profile(session.id)
            parser.apply_reviewed_document(reviewed["id"], profile)
            console.print("[green]Reviewed values were applied to the profile.[/green]")
        else:
            console.print("[green]Document rejected; it will not affect the estimate.[/green]")
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc


@docs_app.command("check")
def check_docs(
    session_name: str = typer.Option(..., "--session", "-s", help="Session name"),
):
    """Cross-reference uploaded documents and flag issues."""
    manager = SessionManager()
    session = manager.get_session_by_name(session_name)
    if not session:
        console.print(f"[red]Session '{session_name}' not found.[/red]")
        raise typer.Exit(1)

    parser = DocumentParser(session_id=session.id)
    profile = manager.get_tax_profile(session.id)
    warnings = parser.cross_reference_documents(profile)

    if not warnings:
        console.print("[green]All documents look consistent. No issues found.[/green]")
    else:
        console.print(f"[yellow]Found {len(warnings)} issue(s):[/yellow]")
        for i, warning in enumerate(warnings, 1):
            console.print(f"  {i}. {warning}")
