"""Endpoint tests for the localhost-only TaxSight web API."""

from __future__ import annotations

import base64
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ai_tax_prep.core.tax_profile import Income, Payments, PersonalInfo, TaxProfile, W2Income


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("TAX_PREP_DB_PATH", str(tmp_path / "web-test.db"))
    monkeypatch.setenv("TAX_PREP_LLM_PROVIDER", "ollama")
    monkeypatch.setenv("TAX_PREP_PE_MODE", "disabled")
    monkeypatch.setenv("TAX_PREP_ALLOW_EXTERNAL_SERVICES", "false")

    # The database module intentionally caches its engine in normal use. Tests
    # reset those handles so every case gets a genuinely isolated local store.
    from ai_tax_prep.db import database

    if database._engine is not None:
        database._engine.dispose()
    database._engine = None
    database._SessionLocal = None

    from ai_tax_prep.web.app import create_app

    with TestClient(create_app()) as test_client:
        yield test_client

    if database._engine is not None:
        database._engine.dispose()
    database._engine = None
    database._SessionLocal = None


def _create_return(client: TestClient, name: str = "Web test") -> dict:
    response = client.post(
        "/api/sessions",
        json={"name": name, "tax_year": 2025, "demo": False},
    )
    assert response.status_code == 201
    return response.json()


def _simple_profile() -> dict:
    return TaxProfile(
        tax_year=2025,
        personal_info=PersonalInfo(
            age=32,
            filing_status="single",
            state_of_residence="NJ",
        ),
        income=Income(
            w2s=[
                W2Income(
                    employer_name="Example Employer",
                    wages=72_000,
                    federal_withholding=9_000,
                    state="NJ",
                    state_wages=72_000,
                    state_withholding=2_800,
                )
            ]
        ),
        payments=Payments(federal_withholding=9_000, state_withholding=2_800),
    ).model_dump(mode="json")


def test_privacy_endpoint_does_not_expose_database_path(client: TestClient):
    response = client.get("/api/privacy")

    assert response.status_code == 200
    payload = response.json()
    assert payload["telemetry"] is False
    assert payload["raw_document_retention"] is False
    assert payload["calculation_status"] == "limited_fallback_available"
    assert "database_path" not in payload


def test_api_rejects_cross_site_origins_and_untrusted_hosts(client: TestClient):
    cross_site = client.get(
        "/api/privacy",
        headers={"Origin": "https://example-attacker.test"},
    )
    assert cross_site.status_code == 403

    rebinding = client.get(
        "/api/privacy",
        headers={"Host": "example-attacker.test"},
    )
    assert rebinding.status_code == 400


def test_session_profile_estimate_and_confirmed_delete(client: TestClient):
    session = _create_return(client)
    session_id = session["id"]

    saved = client.put(f"/api/sessions/{session_id}/profile", json=_simple_profile())
    assert saved.status_code == 200
    assert saved.json()["profile"]["personal_info"]["filing_status"] == "single"

    estimate = client.post(f"/api/sessions/{session_id}/estimate", json={"mode": "local"})
    assert estimate.status_code == 200
    result = estimate.json()["result"]
    assert result["calculation_status"] == "limited_estimate"
    assert result["engine_used"] == "fallback"
    assert result["calculation_mode"] == "local"
    assert any("informational estimate" in warning for warning in result["warnings"])

    refused = client.post(f"/api/sessions/{session_id}/estimate", json={"mode": "external"})
    assert refused.status_code == 409

    wrong_confirmation = client.request(
        "DELETE",
        f"/api/sessions/{session_id}",
        json={"confirmation": "not the name"},
    )
    assert wrong_confirmation.status_code == 400

    deleted = client.request(
        "DELETE",
        f"/api/sessions/{session_id}",
        json={"confirmation": session["name"]},
    )
    assert deleted.status_code == 204
    assert client.get(f"/api/sessions/{session_id}").status_code == 404


def test_document_upload_is_transient_then_review_applies_once(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
):
    session = _create_return(client, "Document test")
    session_id = session["id"]
    seen_path: list[Path] = []

    def fake_extract(file_path, doc_type, llm, fallback_text=None):
        path = Path(file_path)
        assert path.exists()
        seen_path.append(path)
        return {
            "extracted_data": {
                "employer_name": "Example Employer",
                "wages": 70_000,
                "federal_withholding": 8_500,
                "ss_wages": 70_000,
                "ss_tax": 4_340,
                "medicare_wages": 70_000,
                "medicare_tax": 1_015,
                "state": "NJ",
                "state_wages": 70_000,
                "state_tax": 2_700,
            },
            "confidence": 0.9,
        }

    monkeypatch.setattr("ai_tax_prep.documents.parser.is_tesseract_available", lambda: False)
    monkeypatch.setattr("ai_tax_prep.documents.parser.extract_with_vision", fake_extract)

    upload = client.post(
        f"/api/sessions/{session_id}/documents",
        json={
            "filename": "2025 wages.png",
            "content_base64": base64.b64encode(b"synthetic image bytes").decode(),
            "doc_type": "w2",
            "allow_external_processing": False,
        },
    )
    assert upload.status_code == 201
    document = upload.json()
    assert document["original_filename"] == "2025 wages.png"
    assert document["review_status"] == "pending"
    assert document["applied"] is False
    assert document["needs_review"] is True
    assert seen_path and not seen_path[0].exists()
    assert "file_path" not in document

    corrected = dict(document["extracted_data"])
    corrected["wages"] = 71_000
    review = client.patch(
        f"/api/sessions/{session_id}/documents/{document['id']}",
        json={"action": "correct", "corrected_data": corrected},
    )
    assert review.status_code == 200
    reviewed = review.json()
    assert reviewed["review_status"] == "corrected"
    assert reviewed["applied"] is True
    assert reviewed["needs_review"] is False

    profile = client.get(f"/api/sessions/{session_id}/profile").json()
    assert profile["income"]["w2s"][0]["wages"] == 71_000

    second_apply = client.patch(
        f"/api/sessions/{session_id}/documents/{document['id']}",
        json={"action": "accept"},
    )
    assert second_apply.status_code == 422


def test_built_frontend_is_served_from_package_static_directory(client: TestClient):
    response = client.get("/")

    assert response.status_code == 200
    assert "TaxSight" in response.text
    assert "src/main.tsx" not in response.text


def test_reconcile_manual_forms_and_hide_stale_estimate(client):
    url = "/api/sessions/" + _create_return(client)["id"]
    profile = _simple_profile()
    profile["income"]["w2s"].append({"wages": 2000, "federal_withholding": 350.25, "state_withholding": 75})
    profile["payments"]["other_federal_withholding"] = 55
    profile["payments"]["estimated_state_payments"] = 100.5
    saved = client.put(url + "/profile", json=profile).json()["profile"]
    assert saved["payments"]["federal_withholding"] == 9350.25
    result = client.post(url + "/estimate", json={}).json()["result"]
    assert result["federal_withholding"] == 9405.25
    assert result["state_withholding"] == 2875
    detail = client.get(url).json()
    report = url + "/estimate/" + detail["latest_estimate"]["id"] + "/report.pdf"
    pdf = client.get(report)
    assert pdf.content.startswith(b"%PDF") and pdf.headers["cache-control"] == "no-store"
    import pymupdf

    with pymupdf.open(stream=pdf.content, filetype="pdf") as doc:
        text = "".join(page.get_text() for page in doc)
        assert "Estimated State Payments" in text and "$100.50" in text
    saved["income"]["w2s"] = []
    response = client.put(url + "/profile", json=saved)
    assert response.json()["profile"]["payments"]["federal_withholding"] == 0
    assert client.get(url).json()["latest_estimate"] is None
    assert client.get(url + "/estimate").json() is None
    assert client.get(report).status_code == 409


def test_savings_review_preview_apply_and_resume(client):
    url = "/api/sessions/" + _create_return(client)["id"]
    client.put(url + "/profile", json=_simple_profile())
    client.post(url + "/estimate", json={})
    detail = client.get(url).json()
    assert detail["savings"]
    flagged = client.patch(
        url + "/savings/tuition", json={"answer": "follow_up", "revision": detail["revision"]}
    ).json()
    assert flagged["latest_estimate"]["id"] == detail["latest_estimate"]["id"]
    assert client.get(url).json()["profile"]["interview_state"]["savings_answers"] == {"tuition": "follow_up"}
    stale = client.put(url + "/profile", json=detail["profile"], headers={"If-Match": detail["revision"]})
    assert stale.status_code == 409
    changes = {"savings_id": "student_loan_interest", "savings_amount": 1100}
    scenario = client.post(url + "/what-if", json={"changes": changes}).json()
    assert scenario["difference"]["agi_change"] == -1100
    assert client.get(url).json()["profile"] == flagged["profile"]
    payload = {"answer": "apply", "revision": flagged["revision"], "amount": 1100}
    assert client.patch(url + "/savings/tuition", json=payload).status_code == 422
    updated = client.patch(url + "/savings/student_loan_interest", json=payload).json()
    assert updated["latest_estimate"] is None
    assert updated["profile"]["adjustments"]["student_loan_interest"] == 1100
    assert not any(q["id"] == "student_loan_interest" for q in updated["savings"])
    assert client.patch(url + "/savings/student_loan_interest", json=payload).status_code == 409


def test_readiness_blocks_incomplete_or_inconsistent_inputs(client):
    url = "/api/sessions/" + _create_return(client)["id"]
    profile = _simple_profile()
    profile["personal_info"]["age"] = 0
    profile["personal_info"]["state_of_residence"] = "TX"
    profile["income"]["dividends"] = [{"ordinary_dividends": 12, "qualified_dividends": 15}]
    result = client.put(url + "/profile", json=profile).json()
    assert len(result["readiness"]["blockers"]) == 3
    assert client.post(url + "/estimate", json={}).status_code == 409
    assert client.get(url).json()["savings"] == []


def test_pending_or_unapplied_documents_block_saved_estimate_and_cli(client):
    from ai_tax_prep.db.database import get_session_factory
    from ai_tax_prep.db.models import Document
    from ai_tax_prep.tax.engine import TaxCalculationUnavailableError, TaxEngine

    session_id = _create_return(client)["id"]
    url = "/api/sessions/" + session_id
    client.put(url + "/profile", json=_simple_profile())
    assert client.post(url + "/estimate", json={}).status_code == 200
    with get_session_factory()() as db:
        doc = Document(session_id=session_id, doc_type="w2", tax_year=2024, file_path="x", review_status="accepted")
        db.add(doc)
        db.commit()
        review = url + "/documents/" + doc.id
    assert client.get(url).json()["latest_estimate"] is None
    assert client.post(url + "/what-if", json={"changes": {"additional_income": 100}}).status_code == 409
    with pytest.raises(TaxCalculationUnavailableError, match="document"):
        TaxEngine(session_id).calculate(TaxProfile.model_validate(_simple_profile()))
    assert client.patch(review, json={"action": "accept"}).status_code == 422
    assert client.patch(review, json={"action": "reject"}).status_code == 200
    assert client.get(url).json()["latest_estimate"] is not None
