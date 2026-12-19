"""Local web interface for TaxSight.

The web package is intentionally thin: it exposes the existing session,
profile, document, and tax services over a localhost-only FastAPI app.
"""

from ai_tax_prep.web.app import app, create_app

__all__ = ["app", "create_app"]
