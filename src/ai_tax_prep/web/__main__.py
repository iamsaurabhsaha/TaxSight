"""Run the TaxSight local web API."""

import threading
import webbrowser

import uvicorn

from ai_tax_prep.config.settings import get_settings
from ai_tax_prep.llm.launcher import local_ollama


def run_server(*, open_browser: bool | None = None) -> None:
    """Start the loopback-only server, optionally opening the local interface."""
    settings = get_settings()
    should_open = settings.ui_open_browser if open_browser is None else open_browser
    if should_open:
        browser_host = f"[{settings.ui_host}]" if ":" in settings.ui_host else settings.ui_host
        url = f"http://{browser_host}:{settings.ui_port}"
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
