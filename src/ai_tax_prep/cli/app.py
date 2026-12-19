"""Typer CLI application — main entry point."""

import typer
from rich.console import Console
from rich.table import Table

from ai_tax_prep import __version__
from ai_tax_prep.config.settings import get_settings
from ai_tax_prep.core.session import SessionManager
from ai_tax_prep.llm.client import LLMClient

app = typer.Typer(
    name="taxsight",
    help="TaxSight — Local-first US tax organizer and estimator.",
    no_args_is_help=True,
)
console = Console()

DISCLAIMER = (
    "[dim]Disclaimer: This tool provides tax estimates for informational purposes only. "
    "It is not professional tax advice and should not be used for official tax filing. "
    "Consult a qualified tax professional for your specific situation.[/dim]"
)


# --- Config commands ---
config_app = typer.Typer(help="Configure document/interview providers and privacy settings.")
app.add_typer(config_app, name="config")


@config_app.command("show")
def config_show():
    """Show current configuration."""
    settings = get_settings()
    console.print(f"[bold]Provider:[/bold]  {settings.llm_provider}")
    console.print(f"[bold]Model:[/bold]     {settings.resolved_model}")
    console.print(f"[bold]API Key:[/bold]   {'****' + settings.api_key[-4:] if settings.api_key else 'not set'}")
    console.print(f"[bold]DB Path:[/bold]   {settings.db_path}")
    console.print(f"[bold]PE Mode:[/bold]   {settings.pe_mode}")
    console.print(
        f"[bold]External data sharing:[/bold] "
        f"{'enabled by consent' if settings.allow_external_services else 'disabled'}"
    )
    console.print(f"[bold]Raw OCR storage:[/bold] {'enabled' if settings.store_raw_ocr_text else 'disabled'}")


@config_app.command("test")
def config_test():
    """Test LLM connection."""
    settings = get_settings()
    console.print(f"Testing connection to [bold]{settings.llm_provider}[/bold]...")
    client = LLMClient(settings)
    result = client.test_connection()
    if result["status"] == "ok":
        console.print(f"[green]Connected![/green] Response: {result['response']}")
    else:
        console.print(f"[red]Failed:[/red] {result['error']}")
        raise typer.Exit(1)


# --- Session commands ---
session_app = typer.Typer(help="Manage local return workspaces.")
app.add_typer(session_app, name="session")


@session_app.command("create")
def session_create(
    name: str = typer.Option(..., "--name", "-n", help="Session name"),
    tax_year: int = typer.Option(2025, "--year", "-y", help="Tax year"),
):
    """Create a new tax preparation session."""
    manager = SessionManager()
    try:
        session = manager.create_session(name=name, tax_year=tax_year)
        console.print("[green]Session created![/green]")
        console.print(f"  Name: {session.name}")
        console.print(f"  ID:   {session.id}")
        console.print(f"  Year: {session.tax_year}")
        console.print()
        console.print(DISCLAIMER)
    except ValueError as e:
        console.print(f"[red]Error:[/red] {e}")
        raise typer.Exit(1)


@session_app.command("list")
def session_list(
    status: str | None = typer.Option(None, "--status", "-s", help="Filter by status"),
):
    """List all tax preparation sessions."""
    manager = SessionManager()
    sessions = manager.list_sessions(status=status)

    if not sessions:
        console.print("[dim]No sessions found.[/dim]")
        return

    table = Table(title="TaxSight Sessions")
    table.add_column("Name", style="bold")
    table.add_column("Year")
    table.add_column("Status")
    table.add_column("Step")
    table.add_column("Updated")
    table.add_column("ID", style="dim")

    for s in sessions:
        updated = s.updated_at.strftime("%Y-%m-%d %H:%M") if s.updated_at else ""
        table.add_row(
            s.name,
            str(s.tax_year),
            s.status,
            s.current_step or "—",
            updated,
            s.id[:8],
        )

    console.print(table)


@session_app.command("delete")
def session_delete(
    name: str = typer.Option(..., "--name", "-n", help="Session name to delete"),
):
    """Delete a tax preparation session."""
    manager = SessionManager()
    session = manager.get_session_by_name(name)
    if not session:
        console.print(f"[red]Session '{name}' not found.[/red]")
        raise typer.Exit(1)

    confirm = typer.confirm(f"Delete session '{name}' and all its data?")
    if confirm:
        manager.delete_session(session.id)
        console.print(f"[green]Session '{name}' deleted.[/green]")


# --- Document commands ---
from ai_tax_prep.cli.documents import docs_app

app.add_typer(docs_app, name="docs")


# --- Interview command ---
@app.command()
def interview(
    name: str | None = typer.Option(None, "--name", "-n", help="Session name to start/resume"),
    session_id: str | None = typer.Option(None, "--id", help="Session ID to start/resume"),
):
    """Start or resume a guided tax-information interview."""
    if not name and not session_id:
        console.print("[red]Please specify a session:[/red] --name <name> or --id <id>")
        raise typer.Exit(1)

    from ai_tax_prep.cli.interview import run_interview

    run_interview(session_name=name, session_id=session_id)


# --- Calculate command ---
@app.command()
def calculate(
    name: str = typer.Option(..., "--name", "-n", help="Session name"),
):
    """Calculate tax estimate for a session."""
    from ai_tax_prep.cli.report import run_calculate

    run_calculate(session_name=name)


# --- Report command ---
@app.command()
def report(
    name: str = typer.Option(..., "--name", "-n", help="Session name"),
    output: str | None = typer.Option(None, "--output", "-o", help="Output PDF path"),
):
    """Generate a PDF tax report."""
    from ai_tax_prep.cli.report import run_report

    run_report(session_name=name, output=output)


# --- What-If command ---
@app.command("what-if")
def what_if(
    name: str = typer.Option(..., "--name", "-n", help="Session name"),
    scenario: str = typer.Option(..., "--scenario", "-s", help="Scenario (e.g., ira_contribution=5000)"),
):
    """Run a what-if tax scenario comparison."""
    from ai_tax_prep.cli.report import run_whatif

    run_whatif(session_name=name, scenario=scenario)


# --- Top-level commands ---
@app.command()
def ui(
    no_open: bool = typer.Option(
        False,
        "--no-open",
        help="Start the local interface without opening a browser window.",
    ),
):
    """Launch the private, loopback-only graphical interface."""
    settings = get_settings()
    browser_host = f"[{settings.ui_host}]" if ":" in settings.ui_host else settings.ui_host

    from ai_tax_prep.web.__main__ import port_in_use, run_server

    # When the port is busy, run_server explains why and exits; don't announce a URL first.
    if not port_in_use(settings.ui_host, settings.ui_port):
        console.print(f"[green]TaxSight is available locally at[/green] http://{browser_host}:{settings.ui_port}")
        console.print("[dim]Keep this terminal open. Press Ctrl+C to stop TaxSight.[/dim]")

    run_server(open_browser=not no_open)


@app.command()
def version():
    """Show version."""
    console.print(f"TaxSight v{__version__}")


@app.callback()
def main(
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Show detailed output"),
    debug: bool = typer.Option(False, "--debug", help="Show debug information"),
):
    """TaxSight — Local-first US tax organizer and estimator."""
    import logging

    if debug:
        logging.basicConfig(level=logging.DEBUG, format="%(name)s %(levelname)s: %(message)s")
    elif verbose:
        logging.basicConfig(level=logging.INFO, format="%(message)s")
    else:
        logging.basicConfig(level=logging.WARNING)


if __name__ == "__main__":
    app()
