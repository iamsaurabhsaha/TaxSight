"""Run the TaxSight local web API."""

import errno
import socket
import sys
import threading
import webbrowser

import uvicorn

from ai_tax_prep.config.settings import get_settings
from ai_tax_prep.llm.launcher import local_ollama


def port_in_use(host: str, port: int) -> bool:
    """Return True when another process already listens on the UI address."""
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as probe:
        # Match uvicorn so a just-stopped server in TIME_WAIT is not reported as busy.
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((host, port))
        except OSError as exc:
            return exc.errno == errno.EADDRINUSE
    return False


def storage_problem() -> str | None:
    """Open the local database once so start-up problems surface in the terminal."""
    from ai_tax_prep.db.database import init_db

    try:
        init_db()
    except Exception as exc:  # noqa: BLE001 - report any storage failure, keep serving guidance
        settings = get_settings()
        # SQLAlchemy wraps the driver error and appends a docs link; show the plain cause.
        cause = getattr(exc, "orig", None) or exc
        return f"{settings.db_path.parent}: {cause}"
    return None


def run_server(*, open_browser: bool | None = None) -> None:
    """Start the loopback-only server, optionally opening the local interface."""
    settings = get_settings()
    browser_host = f"[{settings.ui_host}]" if ":" in settings.ui_host else settings.ui_host
    url = f"http://{browser_host}:{settings.ui_port}"

    if port_in_use(settings.ui_host, settings.ui_port):
        print(
            f"\nPort {settings.ui_port} is already in use, so TaxSight did not start.\n"
            f"Another TaxSight (possibly an older copy) may still be running. Close its Terminal window\n"
            f"or press Ctrl+C there, then run this again. To use a different port instead:\n"
            f"  TAX_PREP_UI_PORT={settings.ui_port + 1} taxsight ui\n",
            file=sys.stderr,
        )
        raise SystemExit(1)

    problem = storage_problem()
    if problem:
        print(
            "\nWarning: TaxSight can't open its local data store:\n"
            f"  {problem}\n"
            "General tax questions still work, but returns can't be opened until this is fixed.\n"
            "Make sure your user account can read and write that folder. If you launched TaxSight from\n"
            "a sandboxed tool (for example an AI coding assistant), start it from a regular Terminal instead.\n",
            file=sys.stderr,
        )

    should_open = settings.ui_open_browser if open_browser is None else open_browser
    if should_open:
        timer = threading.Timer(0.8, webbrowser.open, args=(url,))
        timer.daemon = True
        timer.start()
    with local_ollama(settings):
        uvicorn.run(
            "ai_tax_prep.web.app:app",
            host=settings.ui_host,
            port=settings.ui_port,
            reload=False,
        )


def main() -> None:
    run_server()


if __name__ == "__main__":
    main()
