"""Document parser orchestrator — combines OCR + LLM vision, cross-references, scores confidence."""

import hashlib
import json
import math
import re
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError

from ai_tax_prep.config.settings import get_settings
from ai_tax_prep.core.tax_profile import (
    CapitalGain,
    DividendIncome,
    InterestIncome,
    RetirementIncome,
    SelfEmploymentIncome,
    TaxProfile,
    W2Income,
)
from ai_tax_prep.db.database import get_session_factory, init_db
from ai_tax_prep.db.models import Document, Session
from ai_tax_prep.db.models import TaxProfile as DbTaxProfile
from ai_tax_prep.documents.ocr import extract_text, is_tesseract_available
from ai_tax_prep.documents.schemas import DOC_TYPE_SCHEMAS, Consolidated1099Data
from ai_tax_prep.documents.vision import classify_document, extract_with_vision
from ai_tax_prep.llm.client import LLMClient

SUPPORTED_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg", ".webp"}


def _safe_float(value, field_name: str = "amount") -> float:
    """Convert a document amount without silently accepting corrupt values."""
    if value is None or value == "" or value == "N/A" or value == "n/a":
        return 0.0
    try:
        # Handle strings like "$1,234.56"
        if isinstance(value, str):
            value = value.replace("$", "").replace(",", "").strip()
            if not value:
                return 0.0
        amount = float(value)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"{field_name} must be a valid number") from exc
    if not math.isfinite(amount):
        raise ValueError(f"{field_name} must be finite")
    if amount < 0:
        raise ValueError(f"{field_name} cannot be negative")
    return amount


def _safe_bool(value, field_name: str = "value") -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in {0, 1}:
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"true", "yes", "y", "1", "long", "long-term"}:
            return True
        if normalized in {"false", "no", "n", "0", "short", "short-term", ""}:
            return False
    raise ValueError(f"{field_name} must be true or false")


def _sha256(file_path: Path) -> str:
    digest = hashlib.sha256()
    with file_path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _detect_tax_year(text: str | None) -> int | None:
    if not text:
        return None
    years = [int(year) for year in re.findall(r"\b20(?:2\d|3\d)\b", text)]
    return Counter(years).most_common(1)[0][0] if years else None


class DocumentParser:
    """Orchestrates document parsing: OCR + vision → validate → store → apply to profile."""

    def __init__(self, session_id: str, llm: LLMClient | None = None):
        self.session_id = session_id
        self.llm = llm or LLMClient()
        self.settings = get_settings()
        init_db()
        self._db_factory = get_session_factory()

    def _get_db(self):
        return self._db_factory()

    def parse_document(
        self,
        file_path: str | Path,
        doc_type: str | None = None,
    ) -> dict:
        """Parse a tax document using OCR and/or LLM vision.

        Args:
            file_path: Path to the document image/PDF
            doc_type: Document type (w2, 1099_nec, etc.) or None to auto-detect

        Returns:
            dict with: doc_type, extracted_data, confidence, needs_review, ocr_text
        """
        file_path = Path(file_path)
        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")
        if not file_path.is_file():
            raise ValueError("Document path must reference a regular file")
        if file_path.suffix.lower() not in SUPPORTED_SUFFIXES:
            raise ValueError("Unsupported document type. Use PDF, PNG, JPG, JPEG, or WEBP.")
        max_bytes = self.settings.max_document_size_mb * 1024 * 1024
        if file_path.stat().st_size > max_bytes:
            raise ValueError(f"Document exceeds the {self.settings.max_document_size_mb} MB limit")

        file_hash = _sha256(file_path)
        duplicate = self._find_duplicate(file_hash)
        if duplicate:
            duplicate["duplicate"] = True
            return duplicate

        result = {
            "doc_type": doc_type,
            "extracted_data": {},
            "confidence": 0.0,
            "needs_review": True,
            "ocr_text": None,
            "classification_confidence": 1.0 if doc_type else 0.0,
            "review_status": "pending",
            "errors": [],
            "file_hash": file_hash,
            "duplicate": False,
        }

        # Step 1: OCR (if available)
        if is_tesseract_available():
            try:
                result["ocr_text"] = extract_text(file_path)
            except Exception as exc:
                result["errors"].append(f"OCR failed: {type(exc).__name__}")

        # Step 2: Auto-classify if doc_type not provided
        if not doc_type:
            classification = classify_document(
                file_path,
                self.llm,
                fallback_text=result["ocr_text"],
            )
            result["doc_type"] = classification["doc_type"]
            doc_type = classification["doc_type"]
            result["classification_confidence"] = classification.get("confidence", 0.0)
            if classification.get("error"):
                result["errors"].append(classification["error"])

        # Step 3: LLM vision extraction
        vision_result = extract_with_vision(
            file_path,
            doc_type,
            self.llm,
            fallback_text=result["ocr_text"],
        )
        result["extracted_data"] = vision_result["extracted_data"]
        result["confidence"] = min(
            vision_result["confidence"],
            result["classification_confidence"],
        )
        if vision_result.get("error"):
            result["errors"].append(vision_result["error"])

        # Step 4: Cross-reference OCR with vision if both available
        if result["ocr_text"] and result["extracted_data"]:
            result["confidence"] = self._cross_reference(
                result["ocr_text"], result["extracted_data"], result["confidence"]
            )

        # Step 5: detect a likely wrong-year form. New extractions are always
        # staged until a person explicitly accepts or corrects them.
        result["tax_year"] = _detect_tax_year(result["ocr_text"])
        expected_year = self._session_tax_year()
        if result["tax_year"] and result["tax_year"] != expected_year:
            result["errors"].append(f"Document appears to be for {result['tax_year']}; this return is {expected_year}.")
            result["confidence"] = min(result["confidence"], 0.4)
        result["needs_review"] = True

        # Step 6: Save to database
        self._save_document(file_path, result)

        return result

    def _session_tax_year(self) -> int:
        db = self._get_db()
        try:
            session = db.query(Session).filter(Session.id == self.session_id).first()
            if not session:
                raise ValueError("Tax session not found")
            return int(session.tax_year)
        finally:
            db.close()

    def _find_duplicate(self, file_hash: str) -> dict | None:
        db = self._get_db()
        try:
            doc = (
                db.query(Document)
                .filter(
                    Document.session_id == self.session_id,
                    Document.file_hash == file_hash,
                )
                .first()
            )
            return self._document_to_dict(doc) if doc else None
        finally:
            db.close()

    def _cross_reference(self, ocr_text: str, extracted_data: dict, base_confidence: float) -> float:
        """Cross-reference OCR text with vision extraction to adjust confidence."""
        matches = 0
        checks = 0

        for key, value in extracted_data.items():
            if isinstance(value, (int, float)) and value > 0:
                # Check if the number appears in OCR text
                formatted = f"{value:,.2f}"
                formatted_no_comma = f"{value:.2f}"
                formatted_int = str(int(value))

                checks += 1
                if formatted in ocr_text or formatted_no_comma in ocr_text or formatted_int in ocr_text:
                    matches += 1
            elif isinstance(value, str) and len(value) > 2:
                checks += 1
                if value.lower() in ocr_text.lower():
                    matches += 1

        if checks == 0:
            return base_confidence

        match_ratio = matches / checks
        # Boost confidence if OCR confirms vision, reduce if not
        if match_ratio > 0.7:
            return min(0.95, base_confidence + 0.05)
        elif match_ratio < 0.3:
            return max(0.3, base_confidence - 0.15)
        return base_confidence

    def _save_document(self, file_path: Path, result: dict):
        """Save parsed document to database."""
        db = self._get_db()
        try:
            stored_path = str(file_path) if self.settings.store_document_paths else file_path.name
            doc = Document(
                session_id=self.session_id,
                doc_type=result["doc_type"],
                file_path=stored_path,
                original_filename=file_path.name,
                file_hash=result["file_hash"],
                tax_year=result.get("tax_year"),
                ocr_text=(result.get("ocr_text") if self.settings.store_raw_ocr_text else None),
                extracted_data=json.dumps(result["extracted_data"]),
                confidence_score=result["confidence"],
                classification_confidence=result["classification_confidence"],
                needs_review=result["needs_review"],
                review_status="pending",
                extraction_error="\n".join(result.get("errors", [])) or None,
            )
            db.add(doc)
            db.commit()
            db.refresh(doc)
            result["document_id"] = doc.id
        finally:
            db.close()

    def apply_to_profile(self, extracted_data: dict, doc_type: str, profile: TaxProfile) -> TaxProfile:
        """Apply extracted document data to a tax profile."""
        if doc_type == "w2":
            wages = _safe_float(extracted_data.get("wages", 0), "W-2 wages")
            fed_withholding = _safe_float(
                extracted_data.get("federal_withholding", 0),
                "W-2 federal withholding",
            )
            # Skip supplemental W-2s:
            # - Near-zero wages (< $1)
            # - Very small wages (< $500) with $0 federal withholding from same employer
            #   (likely NJ UI/WF/SWF payroll tax W-2)
            if wages < 1.0:
                return profile
            if wages < 500 and fed_withholding == 0:
                # Check if we already have a W-2 from the same employer
                employer = extracted_data.get("employer_name", "").upper().strip()
                existing_employers = [w.employer_name.upper().strip() for w in profile.income.w2s]
                if employer and employer in existing_employers:
                    return profile  # Skip — supplemental W-2 from same employer
            w2 = W2Income(
                employer_name=extracted_data.get("employer_name", ""),
                wages=wages,
                federal_withholding=fed_withholding,
                ss_wages=_safe_float(extracted_data.get("ss_wages", 0), "W-2 Social Security wages"),
                ss_tax=_safe_float(extracted_data.get("ss_tax", 0), "W-2 Social Security tax"),
                medicare_wages=_safe_float(extracted_data.get("medicare_wages", 0), "W-2 Medicare wages"),
                medicare_tax=_safe_float(extracted_data.get("medicare_tax", 0), "W-2 Medicare tax"),
                state=extracted_data.get("state", ""),
                state_wages=_safe_float(extracted_data.get("state_wages", 0), "W-2 state wages"),
                state_withholding=_safe_float(
                    extracted_data.get("state_tax", extracted_data.get("state_withholding", 0)),
                    "W-2 state withholding",
                ),
            )
            profile.income.w2s.append(w2)
            profile.payments.federal_withholding = profile.income.total_federal_withholding()
            profile.payments.state_withholding = profile.income.total_state_withholding()

        elif doc_type == "1099_nec":
            se = SelfEmploymentIncome(
                business_name=extracted_data.get("payer_name", ""),
                gross_income=_safe_float(
                    extracted_data.get("nonemployee_compensation", 0),
                    "1099-NEC compensation",
                ),
            )
            profile.income.self_employment.append(se)
            self._add_other_federal_withholding(profile, extracted_data)

        elif doc_type == "1099_int":
            payer = extracted_data.get("payer_name", "")
            taxable_interest = _safe_float(extracted_data.get("interest_income", 0), "1099-INT taxable interest")
            tax_exempt_interest = _safe_float(
                extracted_data.get("tax_exempt_interest", 0),
                "1099-INT tax-exempt interest",
            )
            if taxable_interest:
                profile.income.interest.append(
                    InterestIncome(
                        payer_name=payer,
                        amount=taxable_interest,
                        is_tax_exempt=False,
                    )
                )
            if tax_exempt_interest:
                profile.income.interest.append(
                    InterestIncome(
                        payer_name=payer,
                        amount=tax_exempt_interest,
                        is_tax_exempt=True,
                    )
                )
            self._add_other_federal_withholding(profile, extracted_data)

        elif doc_type == "1099_div":
            div = DividendIncome(
                payer_name=extracted_data.get("payer_name", ""),
                ordinary_dividends=_safe_float(
                    extracted_data.get("ordinary_dividends", 0),
                    "1099-DIV ordinary dividends",
                ),
                qualified_dividends=_safe_float(
                    extracted_data.get("qualified_dividends", 0),
                    "1099-DIV qualified dividends",
                ),
            )
            profile.income.dividends.append(div)
            capital_gain_distribution = _safe_float(
                extracted_data.get("capital_gain_distributions", 0),
                "1099-DIV capital gain distributions",
            )
            if capital_gain_distribution:
                profile.income.capital_gains.append(
                    CapitalGain(
                        description=f"Capital gain distribution - {div.payer_name}",
                        proceeds=capital_gain_distribution,
                        cost_basis=0,
                        is_long_term=True,
                        holding_period_determined=True,
                    )
                )
            self._add_other_federal_withholding(profile, extracted_data)

        elif doc_type == "1099_b":
            cg = CapitalGain(
                description=extracted_data.get("description", ""),
                date_acquired=extracted_data.get("date_acquired", ""),
                date_sold=extracted_data.get("date_sold", ""),
                proceeds=_safe_float(extracted_data.get("proceeds", 0), "1099-B proceeds"),
                cost_basis=_safe_float(extracted_data.get("cost_basis", 0), "1099-B cost basis"),
                is_long_term=_safe_bool(extracted_data.get("is_long_term", False), "1099-B holding period"),
                holding_period_determined=True,
            )
            profile.income.capital_gains.append(cg)
            self._add_other_federal_withholding(profile, extracted_data)

        elif doc_type == "1099_r":
            dist_code = str(extracted_data.get("distribution_code", "")).upper().strip()

            # Code P = prior year distribution, skip for current tax year
            if "P" in dist_code:
                return profile

            ret = RetirementIncome(
                source=extracted_data.get("payer_name", ""),
                gross_distribution=_safe_float(
                    extracted_data.get("gross_distribution", 0),
                    "1099-R gross distribution",
                ),
                taxable_amount=_safe_float(
                    extracted_data.get("taxable_amount", 0),
                    "1099-R taxable amount",
                ),
            )
            profile.income.retirement.append(ret)
            self._add_other_federal_withholding(profile, extracted_data)

        elif doc_type == "1098_e":
            interest_amount = _safe_float(
                extracted_data.get("student_loan_interest", extracted_data.get("student_loan_interest_received", 0)),
                "1098-E student loan interest",
            )
            if interest_amount > 0:
                profile.adjustments.student_loan_interest = interest_amount

        elif doc_type == "consolidated_1099":
            payer = extracted_data.get("payer_name", "Brokerage")

            # 1099-INT section
            interest = _safe_float(
                extracted_data.get("interest_income", 0),
                "consolidated 1099 taxable interest",
            )
            if interest > 0:
                profile.income.interest.append(
                    InterestIncome(
                        payer_name=payer,
                        amount=interest,
                        is_tax_exempt=False,
                    )
                )
            tax_exempt = _safe_float(
                extracted_data.get("tax_exempt_interest", 0),
                "consolidated 1099 tax-exempt interest",
            )
            if tax_exempt > 0:
                profile.income.interest.append(
                    InterestIncome(
                        payer_name=payer,
                        amount=tax_exempt,
                        is_tax_exempt=True,
                    )
                )

            # 1099-DIV section
            ord_div = _safe_float(
                extracted_data.get("ordinary_dividends", 0),
                "consolidated 1099 ordinary dividends",
            )
            if ord_div > 0:
                profile.income.dividends.append(
                    DividendIncome(
                        payer_name=payer,
                        ordinary_dividends=ord_div,
                        qualified_dividends=_safe_float(
                            extracted_data.get("qualified_dividends", 0),
                            "consolidated 1099 qualified dividends",
                        ),
                    )
                )

            capital_gain_distribution = _safe_float(
                extracted_data.get("capital_gain_distributions", 0),
                "consolidated 1099 capital gain distributions",
            )
            if capital_gain_distribution:
                profile.income.capital_gains.append(
                    CapitalGain(
                        description=f"Capital gain distribution - {payer}",
                        proceeds=capital_gain_distribution,
                        is_long_term=True,
                        holding_period_determined=True,
                    )
                )

            self._append_consolidated_gain(profile, extracted_data, payer, "short_term", False)
            self._append_consolidated_gain(profile, extracted_data, payer, "long_term", True)

            undetermined = _safe_float(
                extracted_data.get("undetermined_proceeds", 0),
                "undetermined-term proceeds",
            ) + _safe_float(
                extracted_data.get("undetermined_cost_basis", 0),
                "undetermined-term cost basis",
            )
            if undetermined:
                raise ValueError(
                    "Consolidated 1099 contains transactions with an undetermined holding "
                    "period. Correct the reviewed totals into short-term or long-term before applying."
                )

            profile.income.other_income += _safe_float(
                extracted_data.get("other_income", 0),
                "consolidated 1099 other income",
            )
            self._add_other_federal_withholding(profile, extracted_data)

        return profile

    @staticmethod
    def _add_other_federal_withholding(profile: TaxProfile, extracted_data: dict) -> None:
        amount = _safe_float(
            extracted_data.get("federal_withholding", 0),
            "1099 federal withholding",
        )
        if hasattr(profile.payments, "other_federal_withholding"):
            profile.payments.other_federal_withholding += amount
        else:
            # Compatibility for profiles created before the payment ledger upgrade.
            profile.payments.federal_withholding += amount

    @staticmethod
    def _append_consolidated_gain(
        profile: TaxProfile,
        extracted_data: dict,
        payer: str,
        prefix: str,
        is_long_term: bool,
    ) -> None:
        proceeds = _safe_float(
            extracted_data.get(f"{prefix}_proceeds", 0),
            f"{prefix.replace('_', ' ')} proceeds",
        )
        cost_basis = _safe_float(
            extracted_data.get(f"{prefix}_cost_basis", 0),
            f"{prefix.replace('_', ' ')} cost basis",
        )
        if proceeds or cost_basis:
            profile.income.capital_gains.append(
                CapitalGain(
                    description=f"Consolidated 1099 {prefix.replace('_', ' ')} - {payer}",
                    proceeds=proceeds,
                    cost_basis=cost_basis,
                    is_long_term=is_long_term,
                    holding_period_determined=True,
                )
            )

    def get_documents(self) -> list[dict]:
        """Get all documents for this session."""
        db = self._get_db()
        try:
            docs = db.query(Document).filter(Document.session_id == self.session_id).all()
            return [self._document_to_dict(doc) for doc in docs]
        finally:
            db.close()

    @staticmethod
    def _document_to_dict(doc: Document) -> dict:
        return {
            "id": doc.id,
            "document_id": doc.id,
            "doc_type": doc.doc_type,
            "file_path": doc.file_path,
            "original_filename": doc.original_filename or Path(doc.file_path).name,
            "file_hash": doc.file_hash,
            "tax_year": doc.tax_year,
            "confidence": doc.confidence_score or 0.0,
            "classification_confidence": doc.classification_confidence or 0.0,
            "needs_review": bool(doc.needs_review),
            "review_status": doc.review_status or "pending",
            "applied": doc.applied_at is not None,
            "extracted_data": json.loads(doc.extracted_data) if doc.extracted_data else {},
            "errors": [doc.extraction_error] if doc.extraction_error else [],
        }

    def review_document(
        self,
        document_id: str,
        action: str,
        corrected_data: dict | None = None,
    ) -> dict:
        """Accept, correct, or reject a staged extraction.

        This method changes only the review record. Call ``apply_reviewed_document``
        with the returned data to mutate a profile, then save that profile.
        """
        action = action.strip().lower()
        if action not in {"accept", "correct", "reject"}:
            raise ValueError("Review action must be accept, correct, or reject")

        db = self._get_db()
        try:
            doc = (
                db.query(Document)
                .filter(
                    Document.id == document_id,
                    Document.session_id == self.session_id,
                )
                .first()
            )
            if not doc:
                raise ValueError("Document not found in this tax session")
            if doc.applied_at is not None:
                raise ValueError("This document has already been applied to the profile")

            if action == "reject":
                doc.review_status = "rejected"
                doc.needs_review = False
                doc.reviewed_at = datetime.now(UTC)
                db.commit()
                return self._document_to_dict(doc)

            data = corrected_data if action == "correct" else json.loads(doc.extracted_data or "{}")
            validated = self._validate_review_data(doc.doc_type, data)
            doc.extracted_data = json.dumps(validated)
            doc.review_status = "corrected" if action == "correct" else "accepted"
            doc.needs_review = False
            doc.reviewed_at = datetime.now(UTC)
            doc.extraction_error = None
            db.commit()
            db.refresh(doc)
            return self._document_to_dict(doc)
        finally:
            db.close()

    def _validate_review_data(self, doc_type: str, data: dict) -> dict:
        schema = Consolidated1099Data if doc_type == "consolidated_1099" else DOC_TYPE_SCHEMAS.get(doc_type)
        if schema is None:
            if not isinstance(data, dict) or not data:
                raise ValueError("Reviewed document data cannot be empty")
            return data
        try:
            validated = schema.model_validate(data).model_dump()
        except ValidationError as exc:
            raise ValueError(f"Reviewed values are invalid: {exc}") from exc
        if not any(
            (isinstance(value, str) and value.strip())
            or (isinstance(value, bool) and value)
            or (isinstance(value, (int, float)) and value != 0)
            for value in validated.values()
        ):
            raise ValueError("Reviewed document data cannot be empty")
        return validated

    def apply_reviewed_document(self, document_id: str, profile: TaxProfile) -> TaxProfile:
        """Apply exactly one explicitly reviewed document to a profile."""
        db = self._get_db()
        try:
            doc = (
                db.query(Document)
                .filter(
                    Document.id == document_id,
                    Document.session_id == self.session_id,
                )
                .first()
            )
            if not doc:
                raise ValueError("Document not found in this tax session")
            if doc.review_status not in {"accepted", "corrected"}:
                raise ValueError("Review and accept this document before applying it")
            if doc.applied_at is not None:
                raise ValueError("This document has already been applied to the profile")
            data = json.loads(doc.extracted_data or "{}")
            updated = self.apply_to_profile(data, doc.doc_type, profile)
            db_profile = db.query(DbTaxProfile).filter(DbTaxProfile.session_id == self.session_id).first()
            if not db_profile:
                raise ValueError("Tax profile not found for this session")
            db_profile.profile_data = updated.to_json()
            db_profile.filing_status = updated.personal_info.filing_status
            db_profile.state_of_residence = updated.personal_info.state_of_residence
            db_profile.num_dependents = len(updated.personal_info.dependents)
            doc.applied_at = datetime.now(UTC)
            db.commit()
            return updated
        finally:
            db.close()

    def cross_reference_documents(self, profile: TaxProfile) -> list[str]:
        """Cross-reference all documents and flag inconsistencies."""
        warnings = []
        docs = self.get_documents()

        # Check for common missing documents
        has_w2 = any(d["doc_type"] == "w2" for d in docs)
        has_income = profile.income.total_wages() > 0

        if has_income and not has_w2:
            warnings.append(
                "You reported wage income but haven't uploaded a W-2. "
                "Consider uploading it for more accurate withholding data."
            )

        # Check W-2 consistency
        w2_docs = [d for d in docs if d["doc_type"] == "w2"]
        if len(w2_docs) != len(profile.income.w2s) and len(w2_docs) > 0:
            warnings.append(
                f"You have {len(w2_docs)} W-2 document(s) uploaded but "
                f"{len(profile.income.w2s)} W-2 entries in your profile. "
                "Please verify all W-2s are accounted for."
            )

        # Check for documents needing review
        needs_review = [d for d in docs if d["needs_review"]]
        if needs_review:
            warnings.append(
                f"{len(needs_review)} document(s) have low extraction confidence "
                "and need manual review. Run `taxsight docs review` to verify."
            )

        # Check withholding consistency across docs
        total_doc_withholding = sum(
            d["extracted_data"].get("federal_withholding", 0) for d in docs if d["extracted_data"]
        )
        profile_withholding = profile.payments.federal_withholding
        if total_doc_withholding > 0 and profile_withholding > 0:
            diff = abs(total_doc_withholding - profile_withholding)
            if diff > 100:
                warnings.append(
                    f"Federal withholding from documents (${total_doc_withholding:,.2f}) "
                    f"doesn't match profile (${profile_withholding:,.2f}). "
                    "Please verify your withholding amounts."
                )

        return warnings
