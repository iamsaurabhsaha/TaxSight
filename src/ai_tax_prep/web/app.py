"""FastAPI adapter for the local TaxSight web experience."""

from __future__ import annotations

import base64
import binascii
import importlib.util
import json
import logging
import re
import sqlite3
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.exc import OperationalError as SQLAlchemyOperationalError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ai_tax_prep import __version__
from ai_tax_prep.config.settings import get_settings
from ai_tax_prep.core.session import SessionManager
from ai_tax_prep.core.tax_profile import (
    DividendIncome,
    Income,
    InterestIncome,
    Payments,
    PersonalInfo,
    TaxProfile,
    W2Income,
)
from ai_tax_prep.db.database import DatabaseStateError, get_session_factory
from ai_tax_prep.db.models import CalculationResult
from ai_tax_prep.documents.parser import DocumentParser
from ai_tax_prep.documents.schemas import (
    DOC_TYPE_NAMES,
    DOC_TYPE_SCHEMAS,
    Consolidated1099Data,
)
from ai_tax_prep.export.pdf_report import render_report
from ai_tax_prep.llm.general import router as general_router
from ai_tax_prep.tax.capabilities import assess_tax_profile
from ai_tax_prep.tax.deductions import find_deductions_and_credits
from ai_tax_prep.tax.engine import TaxCalculationUnavailableError, TaxEngine, financial_hash
from ai_tax_prep.tax.savings import apply_savings_amount, savings_questions

API_PREFIX = "/api"
logger = logging.getLogger(__name__)
ALLOWED_UPLOAD_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg", ".webp"}
ALLOWED_CALCULATION_MODES = {"local", "external"}


class CreateSessionRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    tax_year: int = Field(default=2025, ge=2020, le=2030)
    demo: bool = False

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if not normalized:
            raise ValueError("Return name cannot be empty.")
        return normalized


class DeleteSessionRequest(BaseModel):
    confirmation: str


class CalculationRequest(BaseModel):
    mode: Literal["local", "external"] = "local"


class WhatIfRequest(CalculationRequest):
    changes: dict[str, float | str | bool] = Field(default_factory=dict)


class SavingsRequest(BaseModel):
    answer: Literal["no", "follow_up", "checked", "reopen", "apply"]
    amount: float | None = Field(default=None, gt=0, allow_inf_nan=False, strict=True)
    revision: str


class UploadDocumentRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    content_base64: str = Field(min_length=1)
    doc_type: str = "unclassified"
    allow_external_processing: bool = False

    @field_validator("doc_type")
    @classmethod
    def validate_doc_type(cls, value: str) -> str:
        allowed = {*DOC_TYPE_NAMES, "unclassified"}
        if value not in allowed:
            raise ValueError("Unsupported document type.")
        return value


class DocumentReviewRequest(BaseModel):
    action: Literal["accept", "correct", "reject"]
    corrected_data: dict[str, Any] | None = None

    @field_validator("corrected_data")
    @classmethod
    def validate_fields(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is None:
            return None
        if len(value) > 80:
            raise ValueError("Too many document fields.")
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            safe_key = str(key).strip()[:80]
            if not safe_key or isinstance(item, (dict, list)):
                continue
            cleaned[safe_key] = item
        return cleaned


def get_session_manager() -> SessionManager:
    """FastAPI dependency kept replaceable for endpoint tests."""
    return SessionManager()


ManagerDependency = Annotated[SessionManager, Depends(get_session_manager)]


def _as_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


def _serialize_session(session: Any) -> dict[str, Any]:
    return {
        "id": session.id,
        "name": session.name,
        "tax_year": session.tax_year,
        "status": session.status,
        "current_step": session.current_step,
        "created_at": _as_iso(session.created_at),
        "updated_at": _as_iso(session.updated_at),
    }


def _session_or_404(manager: SessionManager, session_id: str):
    session = manager.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Return not found.")
    return session


def _load_json_object(value: str | None) -> dict[str, Any]:
    if not value:
        return {}
    try:
        parsed = json.loads(value)
    except (json.JSONDecodeError, TypeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _document_field_schema(doc_type: str) -> list[dict[str, str]]:
    schema = Consolidated1099Data if doc_type == "consolidated_1099" else DOC_TYPE_SCHEMAS.get(doc_type)
    if schema is None:
        return []
    fields = []
    for name, model_field in schema.model_fields.items():
        fields.append(
            {
                "name": name,
                "label": name.replace("_", " ").title(),
                "description": model_field.description or "",
                "kind": {float: "money", bool: "boolean"}.get(model_field.annotation, "text"),
            }
        )
    return fields


def _serialize_document(document: dict[str, Any]) -> dict[str, Any]:
    display_name = document.get("original_filename") or Path(document.get("file_path", "")).name or "Document"
    return {
        "id": document["id"],
        "doc_type": document["doc_type"],
        "doc_type_label": DOC_TYPE_NAMES.get(document["doc_type"], "Document to classify"),
        "filename": display_name,
        "original_filename": display_name,
        "confidence": document.get("confidence"),
        "classification_confidence": document.get("classification_confidence"),
        "needs_review": bool(document.get("needs_review")),
        "review_status": document.get("review_status", "pending"),
        "applied": bool(document.get("applied")),
        "errors": document.get("errors", []),
        "tax_year": document.get("tax_year"),
        "extracted_data": document.get("extracted_data", {}),
        "field_schema": _document_field_schema(document["doc_type"]),
        "created_at": document.get("created_at"),
    }


def _list_documents(session_id: str) -> list[dict[str, Any]]:
    documents = DocumentParser(session_id).get_documents()
    return [_serialize_document(document) for document in documents]


def _latest_result(session_id: str, profile: TaxProfile, documents: list[dict]) -> dict[str, Any] | None:
    db = get_session_factory()()
    try:
        result = (
            db.query(CalculationResult)
            .filter(CalculationResult.session_id == session_id)
            .order_by(CalculationResult.created_at.desc())
            .first()
        )
        if result is None or any(d["needs_review"] for d in documents):
            return None
        if result.input_hash != financial_hash(profile) or result.app_version != __version__:
            return None
        data = _load_json_object(result.result_data)
        if not data.get("success") or data.get("input_hash") != result.input_hash:
            return None
        data["deduction_credit_suggestions"] = find_deductions_and_credits(profile, data)
        return {
            "id": result.id,
            "engine_used": result.engine_used,
            "created_at": _as_iso(result.created_at),
            "result": data,
        }
    finally:
        db.close()


def _gross_income(profile: TaxProfile) -> float:
    return (
        profile.income.total_wages()
        + profile.income.total_self_employment()
        + profile.income.total_interest()
        + profile.income.total_dividends()
        + profile.federal_capital_income()
        + profile.income.total_rental()
        + profile.income.total_retirement()
        + profile.income.other_income
    )


def _scope(profile: TaxProfile) -> dict[str, Any]:
    limited_items: list[str] = []
    if profile.income.self_employment:
        limited_items.append("self-employment income")
    if profile.income.capital_gains:
        limited_items.append("capital gains or losses")
    if profile.income.rental:
        limited_items.append("rental income")
    if profile.income.retirement:
        limited_items.append("retirement distributions")
    if profile.income.other_income:
        limited_items.append("other income")
    if profile.use_itemized or profile.itemized_deductions.total() > 0:
        limited_items.append("itemized deductions")

    if not limited_items and assess_tax_profile(profile)["warnings"]:
        limited_items.append("household or deduction eligibility")
    return {
        "level": "limited_estimate" if limited_items else "guided_estimate",
        "label": "Limited estimate" if limited_items else "Guided estimate",
        "limited_items": limited_items,
        "message": (
            "TaxSight can organize these details, but this return includes situations "
            "that need additional professional or filing-software review."
            if limited_items
            else "This profile fits the current guided estimate workflow."
        ),
    }


def _readiness(
    profile: TaxProfile, documents: list[dict[str, Any]], has_estimate: bool, agi: float | None = None
) -> dict[str, Any]:
    mode = get_settings().pe_mode
    if mode == "local" and importlib.util.find_spec("policyengine_us") is None:
        mode = "fallback"
    blockers = assess_tax_profile(profile, mode)["blockers"]
    if _gross_income(profile) <= 0:
        blockers.append("Add at least one source of income.")

    profile_complete = not blockers
    pending_documents = [document for document in documents if document["needs_review"]]
    if pending_documents:
        blockers.append(f"Review {len(pending_documents)} document(s) before calculating.")

    documents_complete = bool(documents) and not pending_documents
    ready = not blockers

    remaining = sum(not q.answer for q in savings_questions(profile, agi)) if ready else 0
    checklist = [
        {
            "id": "privacy",
            "title": "Privacy choice",
            "status": "complete",
            "detail": "Review calculation and document settings under Privacy & data.",
        },
        {
            "id": "profile",
            "title": "Tax profile",
            "status": "complete" if profile_complete else "current",
            "detail": "Filing status, state, household, and income.",
        },
        {
            "id": "documents",
            "title": "Document inbox",
            "status": "complete" if documents_complete else ("current" if documents else "optional"),
            "detail": "Optional when you enter figures manually.",
        },
        {
            "id": "review",
            "title": "Review and confirm",
            "status": "blocked" if pending_documents else "complete",
            "detail": (
                f"{len(pending_documents)} document(s) still need attention."
                if pending_documents
                else "No unresolved document fields."
            ),
        },
        {
            "id": "savings",
            "title": "Find tax savings",
            "status": ("ready" if remaining else "complete") if ready else "blocked",
            "detail": "Review potential deductions and credits. You can estimate at any time once ready.",
        },
        {
            "id": "estimate",
            "title": "Tax estimate",
            "status": "complete" if has_estimate else ("ready" if ready else "blocked"),
            "detail": "An informational estimate, not a filed return.",
        },
    ]
    return {
        "ready_to_calculate": ready,
        "blockers": blockers,
        "pending_document_count": len(pending_documents),
        "checklist": checklist,
    }


def _install_demo_data(session_id: str, manager: SessionManager, tax_year: int) -> None:
    profile = TaxProfile(
        tax_year=tax_year,
        personal_info=PersonalInfo(
            first_name="Alex",
            age=34,
            filing_status="single",
            state_of_residence="NJ",
        ),
        income=Income(
            w2s=[
                W2Income(
                    employer_name="Northstar Studio",
                    wages=82_400,
                    federal_withholding=10_950,
                    ss_wages=82_400,
                    ss_tax=5_108.80,
                    medicare_wages=82_400,
                    medicare_tax=1_194.80,
                    state="NJ",
                    state_wages=82_400,
                    state_withholding=3_210,
                )
            ],
            interest=[InterestIncome(payer_name="Community Credit Union", amount=462.18)],
            dividends=[
                DividendIncome(
                    payer_name="Harbor Investments",
                    ordinary_dividends=318.42,
                    qualified_dividends=246.10,
                )
            ],
        ),
        payments=Payments(federal_withholding=10_950, state_withholding=3_210),
    )
    manager.save_tax_profile(session_id, profile)


def _save_uploaded_document(session_id: str, payload: UploadDocumentRequest) -> dict[str, Any]:
    settings = get_settings()
    suffix = Path(payload.filename).suffix.lower()
    if suffix not in ALLOWED_UPLOAD_SUFFIXES:
        raise HTTPException(
            status_code=415,
            detail="Use a PDF, PNG, JPG, JPEG, or WebP document.",
        )
    try:
        content = base64.b64decode(payload.content_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Document data is not valid base64.") from exc
    if not content:
        raise HTTPException(status_code=400, detail="The selected document is empty.")
    max_bytes = settings.max_document_size_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"Documents must be {settings.max_document_size_mb} MB or smaller.",
        )
    if not settings.llm_is_local and not payload.allow_external_processing:
        raise HTTPException(
            status_code=409,
            detail=(
                "Document analysis is configured to use an external provider. "
                "Explicitly allow external processing for this upload or configure local Ollama."
            ),
        )

    original_name = Path(payload.filename).name
    safe_stem = re.sub(r"[^A-Za-z0-9._ -]+", "_", Path(original_name).stem).strip(" .") or "document"
    safe_name = f"{safe_stem[:160]}{suffix}"
    parser = DocumentParser(session_id)
    try:
        with tempfile.TemporaryDirectory(prefix="taxsight-upload-") as temporary_directory:
            temporary_path = Path(temporary_directory) / safe_name
            temporary_path.write_bytes(content)
            result = parser.parse_document(
                temporary_path,
                doc_type=None if payload.doc_type == "unclassified" else payload.doc_type,
            )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Document analysis could not finish: {type(exc).__name__}",
        ) from exc

    document_id = result.get("document_id") or result.get("id")
    if document_id is None:
        raise HTTPException(status_code=502, detail="Document analysis returned no review record.")
    stored = next(
        (document for document in parser.get_documents() if document["id"] == document_id),
        None,
    )
    if stored is None:
        raise HTTPException(status_code=502, detail="Document review record could not be loaded.")
    serialized = _serialize_document(stored)
    serialized["duplicate"] = bool(result.get("duplicate"))
    return serialized


def _calculation_warnings(result: dict[str, Any], mode: str, scope: dict[str, Any]) -> list[str]:
    warnings = [str(item) for item in result.get("warnings", [])]
    if mode == "external":
        warnings.append("Calculation inputs were sent to the configured PolicyEngine service for this estimate.")
    if scope["limited_items"]:
        warnings.append("Additional review is needed for: " + ", ".join(scope["limited_items"]) + ".")
    warnings.append("This is an informational estimate, not tax advice or a filed return.")
    return list(dict.fromkeys(warnings))


def _validate_engine_request(mode: str) -> None:
    if mode not in ALLOWED_CALCULATION_MODES:
        raise HTTPException(status_code=400, detail="Unknown calculation mode.")
    settings = get_settings()
    if mode == "external":
        if not settings.external_policyengine_enabled:
            raise HTTPException(
                status_code=409,
                detail=(
                    "External calculation is not enabled. It requires PolicyEngine API mode "
                    "and explicit external-service consent in TaxSight settings."
                ),
            )
        return
    if settings.pe_mode == "api":
        raise HTTPException(
            status_code=409,
            detail=(
                "This installation is configured for external PolicyEngine calculation. "
                "Choose external mode or change the application configuration to local or disabled."
            ),
        )


def _save_checked(manager: SessionManager, session_id: str, profile: TaxProfile, revision: str | None):
    try:
        manager.save_tax_profile(session_id, profile, expected=revision)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


STORAGE_UNAVAILABLE_MESSAGE = (
    "TaxSight is running but can't open its local data folder (~/.taxsight by default). "
    "Quit every TaxSight window, then start it again from Terminal with `taxsight ui` "
    "or by double-clicking Start-TaxSight.command. Sandboxed launchers, such as AI coding "
    "assistants, can block access to that folder."
)
STORAGE_LOCKED_MESSAGE = (
    "Another TaxSight window is using your local data right now. Quit the other TaxSight windows, then try again."
)
UNEXPECTED_ERROR_MESSAGE = (
    "TaxSight hit an unexpected error while handling that request. "
    "Details were printed in the Terminal window running TaxSight."
)


def _storage_problem(message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"detail": {"code": "storage_unavailable", "message": message}},
    )


def create_app() -> FastAPI:
    settings = get_settings()
    configured_origin_host = f"[{settings.ui_host}]" if ":" in settings.ui_host else settings.ui_host
    allowed_origins = [
        f"http://{configured_origin_host}:{settings.ui_port}",
        f"http://localhost:{settings.ui_port}",
        f"http://127.0.0.1:{settings.ui_port}",
        f"http://[::1]:{settings.ui_port}",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://[::1]:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
        "http://[::1]:4173",
    ]
    app = FastAPI(
        title="TaxSight Local API",
        version=__version__,
        description="Local-only API adapter for the TaxSight graphical experience.",
    )
    app.include_router(general_router, prefix=API_PREFIX)
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=list({"localhost", "127.0.0.1", "[::1]", "testserver", settings.ui_host}),
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "If-Match"],
    )

    @app.middleware("http")
    async def reject_non_loopback_origins(request: Request, call_next):
        """Block browser cross-site requests before they can read or mutate local data."""
        origin = request.headers.get("origin")
        if request.url.path.startswith(API_PREFIX) and origin and origin not in allowed_origins:
            return JSONResponse(
                status_code=403,
                content={"detail": "TaxSight only accepts requests from its local interface."},
            )
        response = await call_next(request)
        if request.url.path.startswith(API_PREFIX):
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.exception_handler(DatabaseStateError)
    async def database_state_error(_request: Request, exc: DatabaseStateError) -> JSONResponse:
        logger.error("TaxSight database needs attention: %s", exc)
        return _storage_problem(str(exc))

    @app.exception_handler(PermissionError)
    @app.exception_handler(SQLAlchemyOperationalError)
    @app.exception_handler(sqlite3.OperationalError)
    async def storage_unavailable(request: Request, exc: Exception) -> JSONResponse:
        logger.error("TaxSight could not use its local data store for %s", request.url.path, exc_info=exc)
        if "locked" in str(exc).lower():
            return _storage_problem(STORAGE_LOCKED_MESSAGE)
        return _storage_problem(STORAGE_UNAVAILABLE_MESSAGE)

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        # Starlette still re-raises after this response, so uvicorn prints the
        # full traceback in the terminal that is running TaxSight.
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": {"code": "internal_error", "message": UNEXPECTED_ERROR_MESSAGE}},
        )

    @app.get(f"{API_PREFIX}/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "service": "TaxSight Local API",
            "bound_for": "127.0.0.1",
            "telemetry": False,
        }

    @app.get(f"{API_PREFIX}/privacy")
    def privacy() -> dict[str, Any]:
        settings = get_settings()
        local_policyengine_installed = importlib.util.find_spec("policyengine_us") is not None
        if settings.pe_mode == "api" and settings.external_policyengine_enabled:
            calculation_status = "external_enabled"
        elif settings.pe_mode == "local" and local_policyengine_installed:
            calculation_status = "local_engine_ready"
        else:
            calculation_status = "limited_fallback_available"
        return {
            "storage": "Local SQLite database",
            "telemetry": False,
            "llm_provider": settings.llm_provider,
            "llm_is_local": settings.llm_is_local,
            "external_services_allowed": settings.allow_external_services,
            "configured_calculation_mode": settings.pe_mode,
            "external_calculation_available": settings.external_policyengine_enabled,
            "calculation_status": calculation_status,
            "max_document_size_mb": settings.max_document_size_mb,
            "raw_document_retention": settings.store_raw_ocr_text,
            "calculation_modes": {
                "local": (
                    "Uses an installed local PolicyEngine package when available; otherwise a simplified fallback."
                ),
                "external": (
                    "Sends tax calculation inputs to the configured PolicyEngine API only after explicit selection."
                ),
            },
        }

    @app.get(f"{API_PREFIX}/sessions")
    def list_sessions(manager: ManagerDependency) -> list[dict[str, Any]]:
        return [_serialize_session(session) for session in manager.list_sessions()]

    @app.post(f"{API_PREFIX}/sessions", status_code=status.HTTP_201_CREATED)
    def create_session(payload: CreateSessionRequest, manager: ManagerDependency) -> dict[str, Any]:
        try:
            session = manager.create_session(payload.name, payload.tax_year)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if payload.demo:
            _install_demo_data(session.id, manager, payload.tax_year)
        return _serialize_session(session)

    @app.get(f"{API_PREFIX}/sessions/{{session_id}}")
    def get_session(session_id: str, manager: ManagerDependency) -> dict[str, Any]:
        session = _session_or_404(manager, session_id)
        profile = manager.get_tax_profile(session_id)
        documents = _list_documents(session_id)
        latest = _latest_result(session_id, profile, documents)
        agi = latest["result"]["agi"] if latest else None
        readiness = _readiness(profile, documents, latest is not None, agi)
        questions = savings_questions(profile, agi) if readiness["ready_to_calculate"] else []
        return {
            "revision": profile.revision(),
            "savings": questions,
            "session": _serialize_session(session),
            "profile": profile.model_dump(mode="json"),
            "documents": documents,
            "latest_estimate": latest,
            "scope": _scope(profile),
            "readiness": readiness,
        }

    @app.delete(f"{API_PREFIX}/sessions/{{session_id}}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_session(
        session_id: str,
        payload: DeleteSessionRequest,
        manager: ManagerDependency,
    ) -> Response:
        session = _session_or_404(manager, session_id)
        if payload.confirmation != session.name:
            raise HTTPException(status_code=400, detail="Type the return name exactly to confirm deletion.")
        if not manager.delete_session(session_id):
            raise HTTPException(status_code=404, detail="Return not found.")
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.get(f"{API_PREFIX}/sessions/{{session_id}}/profile")
    def get_profile(session_id: str, manager: ManagerDependency) -> dict[str, Any]:
        _session_or_404(manager, session_id)
        return manager.get_tax_profile(session_id).model_dump(mode="json")

    @app.put(f"{API_PREFIX}/sessions/{{session_id}}/profile")
    def save_profile(
        session_id: str,
        profile: TaxProfile,
        manager: ManagerDependency,
        request: Request,
    ) -> dict[str, Any]:
        session = _session_or_404(manager, session_id)
        profile.tax_year = session.tax_year
        _save_checked(manager, session_id, profile, request.headers.get("if-match"))
        documents = _list_documents(session_id)
        return {
            "profile": profile.model_dump(mode="json"),
            "scope": _scope(profile),
            "readiness": _readiness(profile, documents, _latest_result(session_id, profile, documents) is not None),
        }

    @app.patch(f"{API_PREFIX}/sessions/{{session_id}}/savings/{{key}}")
    def answer_savings(session_id: str, key: str, payload: SavingsRequest, manager: ManagerDependency):
        _session_or_404(manager, session_id)
        profile = manager.get_tax_profile(session_id)
        if payload.revision != profile.revision():
            raise HTTPException(409, "The profile has changed. Reload to review the updated return.")
        if not _readiness(profile, _list_documents(session_id), False)["ready_to_calculate"]:
            raise HTTPException(409, "Resolve outstanding profile and document checks first.")
        if not any(q.id == key for q in savings_questions(profile)):
            raise HTTPException(422, "This question is no longer available.")
        answers = profile.interview_state.savings_answers
        if payload.answer == "apply":
            if payload.amount is None:
                raise HTTPException(422, "Verify the annual amount first.")
            try:
                apply_savings_amount(profile, key, payload.amount)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
        elif payload.answer == "reopen":
            answers.pop(key, None)
        else:
            answers[key] = payload.answer
        _save_checked(manager, session_id, profile, payload.revision)
        return get_session(session_id, manager)

    @app.get(f"{API_PREFIX}/sessions/{{session_id}}/documents")
    def list_documents(session_id: str, manager: ManagerDependency) -> list[dict[str, Any]]:
        _session_or_404(manager, session_id)
        return _list_documents(session_id)

    @app.post(
        f"{API_PREFIX}/sessions/{{session_id}}/documents",
        status_code=status.HTTP_201_CREATED,
    )
    def upload_document(
        session_id: str,
        payload: UploadDocumentRequest,
        manager: ManagerDependency,
    ) -> dict[str, Any]:
        _session_or_404(manager, session_id)
        return _save_uploaded_document(session_id, payload)

    @app.patch(f"{API_PREFIX}/sessions/{{session_id}}/documents/{{document_id}}")
    def review_document(
        session_id: str,
        document_id: str,
        payload: DocumentReviewRequest,
        manager: ManagerDependency,
    ) -> dict[str, Any]:
        _session_or_404(manager, session_id)
        try:
            parser = DocumentParser(session_id)
            reviewed = parser.review_document(
                document_id,
                action=payload.action,
                corrected_data=payload.corrected_data,
            )
            if payload.action in {"accept", "correct"}:
                profile = manager.get_tax_profile(session_id)
                parser.apply_reviewed_document(document_id, profile)
                reviewed = next(document for document in parser.get_documents() if document["id"] == document_id)
            return _serialize_document(reviewed)
        except (ValueError, StopIteration) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get(f"{API_PREFIX}/sessions/{{session_id}}/estimate")
    def get_estimate(session_id: str, manager: ManagerDependency) -> dict[str, Any] | None:
        _session_or_404(manager, session_id)
        return _latest_result(session_id, manager.get_tax_profile(session_id), _list_documents(session_id))

    @app.get(f"{API_PREFIX}/sessions/{{session_id}}/estimate/{{estimate_id}}/report.pdf")
    def download_report(session_id: str, estimate_id: str, manager: ManagerDependency):
        latest = get_estimate(session_id, manager)
        if not latest or latest["id"] != estimate_id:
            raise HTTPException(409, "The estimate changed. Recalculate before downloading.")
        result = latest["result"]
        pdf = render_report(result, TaxEngine(session_id).explain_results(result))
        return Response(
            content=pdf,
            media_type="application/pdf",
            headers={"Content-Disposition": 'attachment; filename="TaxSight-2025.pdf"'},
        )

    @app.post(f"{API_PREFIX}/sessions/{{session_id}}/estimate")
    def calculate_estimate(
        session_id: str,
        payload: CalculationRequest,
        manager: ManagerDependency,
    ) -> dict[str, Any]:
        _session_or_404(manager, session_id)
        profile = manager.get_tax_profile(session_id)
        documents = _list_documents(session_id)
        readiness = _readiness(profile, documents, False)
        if not readiness["ready_to_calculate"]:
            raise HTTPException(
                status_code=409,
                detail={"message": "This return needs attention before estimating.", **readiness},
            )

        _validate_engine_request(payload.mode)
        engine = TaxEngine(session_id)
        try:
            result = engine.calculate(profile, persist=False)
        except TaxCalculationUnavailableError as exc:
            raise HTTPException(409, str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Calculation could not be completed: {exc}") from exc

        scope = _scope(profile)
        result["warnings"] = _calculation_warnings(result, payload.mode, scope)
        result["calculation_mode"] = payload.mode
        engine.save_result(profile, result)
        return {"result": result, "scope": scope, "readiness": _readiness(profile, documents, True, result["agi"])}

    @app.post(f"{API_PREFIX}/sessions/{{session_id}}/what-if")
    def calculate_what_if(
        session_id: str,
        payload: WhatIfRequest,
        manager: ManagerDependency,
    ) -> dict[str, Any]:
        _session_or_404(manager, session_id)
        profile = manager.get_tax_profile(session_id)
        documents = _list_documents(session_id)
        readiness = _readiness(profile, documents, False)
        if not readiness["ready_to_calculate"]:
            raise HTTPException(status_code=409, detail={"message": "Resolve blockers first.", **readiness})

        changes = payload.changes
        if not changes:
            raise HTTPException(status_code=400, detail="Add at least one what-if change.")

        _validate_engine_request(payload.mode)
        engine = TaxEngine(session_id)
        try:
            comparison = engine.what_if(profile, changes)
        except (ValueError, TaxCalculationUnavailableError) as exc:
            raise HTTPException(422, str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Scenario could not be completed: {exc}") from exc
        comparison["baseline"]["warnings"] = _calculation_warnings(
            comparison["baseline"], payload.mode, _scope(profile)
        )
        comparison["scenario"]["warnings"] = _calculation_warnings(
            comparison["scenario"], payload.mode, _scope(profile)
        )
        return comparison

    frontend_dist = Path(__file__).resolve().parent / "static"
    assets_directory = frontend_dist / "assets"
    if assets_directory.exists():
        app.mount("/assets", StaticFiles(directory=assets_directory), name="assets")

    @app.get("/", include_in_schema=False)
    def frontend_index():
        index_path = frontend_dist / "index.html"
        if index_path.exists():
            return FileResponse(index_path)
        return {
            "message": "TaxSight Local API is running.",
            "next": "Build the frontend directory to serve the graphical interface here.",
        }

    @app.get("/{requested_path:path}", include_in_schema=False)
    def frontend_fallback(requested_path: str):
        index_path = frontend_dist / "index.html"
        if index_path.exists() and not requested_path.startswith("api/"):
            return FileResponse(index_path)
        raise HTTPException(status_code=404, detail="Not found.")

    return app


app = create_app()
