"""Interview engine — state machine orchestrator that drives the conversational flow."""

import math
import re
from pathlib import Path

from ai_tax_prep.config.settings import get_settings
from ai_tax_prep.core.interview_steps import (
    InterviewStep,
    get_next_step,
    get_progress,
    get_step,
)
from ai_tax_prep.core.tax_profile import (
    CapitalGain,
    Dependent,
    DividendIncome,
    InterestIncome,
    RentalIncome,
    RetirementIncome,
    SelfEmploymentIncome,
    TaxProfile,
    W2Income,
)
from ai_tax_prep.db.database import get_session_factory, init_db
from ai_tax_prep.db.repository import (
    ChatRepository,
    SessionRepository,
    TaxProfileRepository,
)
from ai_tax_prep.llm.client import LLMClient
from ai_tax_prep.llm.guardrails import (
    check_prompt_injection,
    flag_complex_situation,
    sanitize_llm_output,
)
from ai_tax_prep.llm.prompts import (
    EXTRACTION_PROMPT,
    build_messages,
    get_step_prompt,
)

_FILING_STATUSES = {
    "single",
    "married_filing_jointly",
    "married_filing_separately",
    "head_of_household",
    "qualifying_surviving_spouse",
}
_INCOME_TYPE_ORDER = [
    "w2",
    "self_employment",
    "interest",
    "dividends",
    "capital_gains",
    "retirement",
    "rental",
    "other",
]


def _safe_number(value: object) -> float | None:
    """Parse a finite currency-like value without treating booleans as numbers."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return number if math.isfinite(number) else None
    if not isinstance(value, str):
        return None

    normalized = value.strip()
    if not normalized:
        return None
    negative = normalized.startswith("(") and normalized.endswith(")")
    if negative:
        normalized = normalized[1:-1]
    normalized = normalized.replace("$", "").replace(",", "").strip()
    try:
        number = float(normalized)
    except ValueError:
        return None
    if not math.isfinite(number):
        return None
    return -number if negative else number


def _safe_int(value: object) -> int | None:
    number = _safe_number(value)
    if number is None or not number.is_integer():
        return None
    return int(number)


def _safe_bool(value: object) -> bool | None:
    """Parse explicit booleans and return None for ambiguous values."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"true", "yes", "y", "1"}:
            return True
        if normalized in {"false", "no", "n", "0"}:
            return False
    return None


def _normalize_filing_status(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = re.sub(r"[^a-z]+", "_", value.strip().lower()).strip("_")
    aliases = {
        "mfj": "married_filing_jointly",
        "mfs": "married_filing_separately",
        "hoh": "head_of_household",
        "qualifying_widow_er": "qualifying_surviving_spouse",
        "surviving_spouse": "qualifying_surviving_spouse",
    }
    normalized = aliases.get(normalized, normalized)
    return normalized if normalized in _FILING_STATUSES else None


def _redact_tax_identifiers(text: str) -> str:
    """Redact obvious full SSNs/EINs/TINs before storage or model context."""
    # SSN-like 3-2-4 values, including spaces or no separators.
    text = re.sub(
        r"(?<!\d)\d{3}[ -]?\d{2}[ -]?\d{4}(?!\d)",
        "[REDACTED TAX ID]",
        text,
    )
    # EIN-like 2-7 values. The SSN pattern runs first to avoid partial matches.
    return re.sub(
        r"(?<!\d)\d{2}[ -]\d{7}(?!\d)",
        "[REDACTED TAX ID]",
        text,
    )


class InterviewEngine:
    """Drives the tax interview — manages state, LLM calls, and profile updates."""

    def __init__(self, session_id: str, llm_client: LLMClient | None = None):
        self.session_id = session_id
        self.llm = llm_client or LLMClient()

        init_db()
        self._db_factory = get_session_factory()

        # Load session state
        db = self._get_db()
        try:
            self._session_repo = SessionRepository(db)
            self._profile_repo = TaxProfileRepository(db)
            self._chat_repo = ChatRepository(db)

            session = self._session_repo.get(session_id)
            if not session:
                raise ValueError(f"Session {session_id} not found")

            self.tax_year = session.tax_year
            self.current_step_id = session.current_step or "welcome"

            # Load tax profile
            db_profile = self._profile_repo.get_by_session(session_id)
            if db_profile and db_profile.profile_data and db_profile.profile_data != "{}":
                try:
                    self.profile = TaxProfile.from_json(db_profile.profile_data)
                except Exception:
                    self.profile = TaxProfile(tax_year=self.tax_year)
            else:
                self.profile = TaxProfile(tax_year=self.tax_year)

            # Keep the transient set in sync with the persisted, ordered source list.
            self._pending_income_types: set[str] = set(self.profile.interview_state.selected_income_types)
        finally:
            db.close()

    def _get_db(self):
        return self._db_factory()

    def get_current_step(self) -> InterviewStep | None:
        return get_step(self.current_step_id)

    def get_progress(self) -> dict:
        return get_progress(self.current_step_id)

    def _get_chat_history(self) -> list[dict]:
        """Load recent chat history from DB."""
        db = self._get_db()
        try:
            repo = ChatRepository(db)
            messages = repo.get_messages(self.session_id)
            return [{"role": m.role, "content": _redact_tax_identifiers(m.content)} for m in messages[-20:]]
        finally:
            db.close()

    def _save_message(self, role: str, content: str, step_id: str | None = None):
        """Persist a chat message."""
        content = _redact_tax_identifiers(content)
        db = self._get_db()
        try:
            repo = ChatRepository(db)
            token_count = self.llm.count_tokens(content)
            repo.add_message(
                session_id=self.session_id,
                role=role,
                content=content,
                step_id=step_id or self.current_step_id,
                token_count=token_count,
            )
        finally:
            db.close()

    def _save_profile(self):
        """Persist the current tax profile."""
        db = self._get_db()
        try:
            repo = TaxProfileRepository(db)
            db_profile = repo.get_by_session(self.session_id)
            if db_profile:
                db_profile.profile_data = self.profile.to_json()
                db_profile.filing_status = self.profile.personal_info.filing_status
                db_profile.state_of_residence = self.profile.personal_info.state_of_residence
                db_profile.num_dependents = len(self.profile.personal_info.dependents)
                db.commit()
        finally:
            db.close()

    def _update_session_step(self, step_id: str):
        """Update the current step in the session."""
        db = self._get_db()
        try:
            repo = SessionRepository(db)
            repo.update_step(self.session_id, step_id)
        finally:
            db.close()

    def _build_prompt_kwargs(self) -> dict:
        """Build template variables for step prompts."""
        settings = get_settings()
        provider = settings.llm_provider
        if provider == "ollama":
            privacy_note = "Ollama (fully local — no data leaves your device)"
        else:
            privacy_note = f"{provider} API (document text is sent for parsing)"

        return {
            "tax_year": self.tax_year,
            "filing_status": self.profile.personal_info.filing_status or "not yet determined",
            "profile_summary": self._get_rich_profile_summary(),
            "w2_count": len(self.profile.income.w2s) + 1,
            "total_federal_withholding": f"{self.profile.income.total_federal_withholding():,.2f}",
            "total_state_withholding": f"{self.profile.income.total_state_withholding():,.2f}",
            "document_summary": self._get_document_summary(),
            "llm_provider": privacy_note,
        }

    def _get_rich_profile_summary(self) -> str:
        """Build a detailed profile summary the LLM can reference."""
        p = self.profile
        lines = []

        lines.append(f"Filing Status: {p.personal_info.filing_status}")
        lines.append(f"Age 65+: {'Yes' if p.personal_info.age >= 65 else 'No'}")
        lines.append(f"State: {p.personal_info.state_of_residence}")
        lines.append(f"Dependents: {len(p.personal_info.dependents)}")

        # Detailed income breakdown
        if p.income.w2s:
            lines.append(f"\nW-2 Income ({len(p.income.w2s)} form(s)):")
            for w in p.income.w2s:
                lines.append(
                    f"  - {w.employer_name}: wages ${w.wages:,.2f}, federal "
                    f"withheld ${w.federal_withholding:,.2f}, state ({w.state}) "
                    f"withheld ${w.state_withholding:,.2f}"
                )

        if p.income.self_employment:
            lines.append(f"\nSelf-Employment ({len(p.income.self_employment)} business(es)):")
            for s in p.income.self_employment:
                lines.append(
                    f"  - {s.business_name}: gross ${s.gross_income:,.2f}, "
                    f"expenses ${s.expenses:,.2f}, net ${s.net_income:,.2f}"
                )

        if p.income.interest:
            lines.append("\nInterest Income:")
            for i in p.income.interest:
                lines.append(f"  - {i.payer_name}: ${i.amount:,.2f}")

        if p.income.dividends:
            lines.append("\nDividend Income:")
            for d in p.income.dividends:
                lines.append(
                    f"  - {d.payer_name}: ordinary ${d.ordinary_dividends:,.2f}, "
                    f"qualified ${d.qualified_dividends:,.2f}"
                )

        if p.income.capital_gains:
            lines.append("\nCapital Gains/Losses:")
            for c in p.income.capital_gains:
                lines.append(
                    f"  - {c.description}: proceeds ${c.proceeds:,.2f}, "
                    f"basis ${c.cost_basis:,.2f}, gain/loss ${c.gain_loss:,.2f}"
                )

        if p.income.retirement:
            lines.append("\nRetirement Income:")
            for r in p.income.retirement:
                lines.append(f"  - {r.source}: gross ${r.gross_distribution:,.2f}, taxable ${r.taxable_amount:,.2f}")

        if p.income.rental:
            lines.append("\nRental Income:")
            for r in p.income.rental:
                lines.append(f"  - {r.property_description}: gross ${r.gross_rent:,.2f}, expenses ${r.expenses:,.2f}")

        # Adjustments
        adj = p.adjustments
        adj_items = []
        if adj.student_loan_interest:
            adj_items.append(f"Student loan interest: ${adj.student_loan_interest:,.2f}")
        if adj.hsa_contributions:
            adj_items.append(f"HSA: ${adj.hsa_contributions:,.2f}")
        if adj.ira_contributions:
            adj_items.append(f"IRA: ${adj.ira_contributions:,.2f}")
        if adj_items:
            lines.append(f"\nAdjustments: {', '.join(adj_items)}")

        # Totals
        lines.append("\nTOTALS:")
        lines.append(f"  Total wages: ${p.income.total_wages():,.2f}")
        lines.append(f"  Total federal withholding: ${p.income.total_federal_withholding():,.2f}")
        lines.append(f"  Total state withholding: ${p.income.total_state_withholding():,.2f}")

        return "\n".join(lines)

    def _get_document_summary(self) -> str:
        """Get a summary of uploaded documents and extracted data, excluding skipped ones."""
        try:
            from ai_tax_prep.documents.parser import DocumentParser, _safe_float

            parser = DocumentParser(self.session_id, self.llm)
            docs = parser.get_documents()
            if not docs:
                return "No documents uploaded yet."
            lines = []
            from ai_tax_prep.documents.schemas import DOC_TYPE_NAMES

            for doc in docs:
                data = doc.get("extracted_data", {})
                conf = doc.get("confidence", 0)
                doc_type = doc.get("doc_type", "unknown")

                # Skip supplemental W-2s (low wages, same employer already captured)
                if doc_type == "w2":
                    wages = _safe_float(data.get("wages", 0))
                    fed_wh = _safe_float(data.get("federal_withholding", 0))
                    if wages < 500 and fed_wh == 0:
                        # Check if another W-2 from same employer exists
                        employer = data.get("employer_name", "").upper().strip()
                        other_w2s = [
                            d
                            for d in docs
                            if d.get("doc_type") == "w2"
                            and d is not doc
                            and d.get("extracted_data", {}).get("employer_name", "").upper().strip() == employer
                            and _safe_float(d.get("extracted_data", {}).get("wages", 0)) >= 500
                        ]
                        if other_w2s:
                            continue  # Skip this supplemental W-2

                label = DOC_TYPE_NAMES.get(doc_type, doc_type)
                lines.append(f"\n{label} (confidence: {conf:.0%}):")
                for k, v in data.items():
                    if v and v != 0 and v != 0.0 and v != "":
                        if isinstance(v, float):
                            lines.append(f"  {k}: ${v:,.2f}")
                        else:
                            lines.append(f"  {k}: {v}")
            return "\n".join(lines) if lines else "No documents uploaded yet."
        except Exception:
            return "No documents uploaded yet."

    def upload_document(self, file_path: str) -> dict:
        """Parse and stage a document without mutating the taxpayer profile.

        Extracted values are untrusted until the user explicitly reviews and
        accepts them through a document review action.
        """

        from ai_tax_prep.documents.parser import DocumentParser

        path = Path(file_path).expanduser()
        if not path.exists():
            return {"success": False, "error": f"File not found: {path}"}

        try:
            parser = DocumentParser(self.session_id, self.llm)
            result = parser.parse_document(path)

            return {
                "success": True,
                "skipped": False,
                "applied": False,
                "review_required": True,
                "doc_type": result["doc_type"],
                "extracted_data": result["extracted_data"],
                "confidence": result["confidence"],
                "needs_review": True,
                "extraction_needs_review": result["needs_review"],
                "message": "Document parsed and staged. Review and accept its fields before calculation.",
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    def generate_step_message(self) -> str:
        """Generate the LLM's opening message for the current step."""
        step = self.get_current_step()
        if not step:
            return "Something went wrong — I couldn't find the current step."

        kwargs = self._build_prompt_kwargs()
        step_prompt = get_step_prompt(step.id, **kwargs)
        chat_history = self._get_chat_history()

        messages = build_messages(
            step_id=step.id,
            chat_history=chat_history,
            step_prompt=step_prompt,
        )

        response = self.llm.chat(messages)
        response = sanitize_llm_output(response)

        # Save assistant message
        self._save_message("assistant", response)

        return response

    def stream_step_message(self):
        """Stream the LLM's opening message for the current step."""
        step = self.get_current_step()
        if not step:
            yield "Something went wrong — I couldn't find the current step."
            return

        kwargs = self._build_prompt_kwargs()
        step_prompt = get_step_prompt(step.id, **kwargs)
        chat_history = self._get_chat_history()

        messages = build_messages(
            step_id=step.id,
            chat_history=chat_history,
            step_prompt=step_prompt,
        )

        full_response = ""
        for chunk in self.llm.chat_stream(messages):
            full_response += chunk
            yield chunk

        full_response = sanitize_llm_output(full_response)
        self._save_message("assistant", full_response)

    def process_user_input(self, user_input: str) -> dict:
        """Process user input, extract data, update profile, and determine next action.

        Returns:
            dict with keys:
                - "response": str — the display text for the user
                - "action": str — "continue" (stay on step), "next" (advance), "complete"
                - "next_step": str | None — the next step ID if action is "next"
                - "warnings": list[str] — any warnings to display
        """
        # Check for prompt injection
        injection_check = check_prompt_injection(user_input)
        if not injection_check.is_valid:
            return {
                "response": injection_check.message,
                "action": "continue",
                "next_step": None,
                "warnings": [],
            }

        # Save user message
        self._save_message("user", user_input)

        step = self.get_current_step()
        if not step:
            return {
                "response": "Session error. Please try again.",
                "action": "continue",
                "next_step": None,
                "warnings": [],
            }

        # Build extraction prompt
        kwargs = self._build_prompt_kwargs()
        step_prompt = get_step_prompt(step.id, **kwargs)
        chat_history = self._get_chat_history()

        extraction_context = EXTRACTION_PROMPT.format(
            step_id=step.id,
            step_title=step.title,
            required_fields=", ".join(step.required_fields) if step.required_fields else "none — just acknowledge",
        )

        messages = build_messages(
            step_id=step.id,
            chat_history=chat_history,
            step_prompt=step_prompt + "\n\n" + extraction_context,
        )

        # Get LLM response with extraction
        try:
            result = self.llm.chat_json(messages)
        except (ValueError, Exception):
            # Fallback: get a regular response
            response = self.llm.chat(messages)
            response = sanitize_llm_output(response)
            self._save_message("assistant", response)
            return {
                "response": response,
                "action": "continue",
                "next_step": None,
                "warnings": [],
            }

        if not isinstance(result, dict):
            return {
                "response": "I couldn't safely read that response. Please try again.",
                "action": "continue",
                "next_step": None,
                "warnings": ["No profile data was changed."],
            }

        display_text = sanitize_llm_output(str(result.get("display_text", "")))
        extracted_data = result.get("extracted_data") or {}
        needs_clarification = _safe_bool(result.get("needs_clarification")) is True

        # Save assistant response
        self._save_message("assistant", display_text)

        # If clarification needed, stay on this step
        if needs_clarification:
            return {
                "response": display_text,
                "action": "continue",
                "next_step": None,
                "warnings": [],
            }

        if not isinstance(extracted_data, dict):
            return {
                "response": display_text or "I couldn't safely read those details. Please try again.",
                "action": "continue",
                "next_step": None,
                "warnings": ["No profile data was changed."],
            }

        additional_income = None
        selected_income_types: list[str] | None = None
        if step.id == "income_gaps":
            additional_income = _safe_bool(extracted_data.get("has_additional_income"))
            if additional_income is None and extracted_data.get("income_types"):
                additional_income = True
            if additional_income is True:
                selected_income_types = self._process_income_types(extracted_data)
                if not selected_income_types:
                    return {
                        "response": display_text or "What type of additional income did you receive?",
                        "action": "continue",
                        "next_step": None,
                        "warnings": ["Additional income was not saved because its type was unclear."],
                    }
            elif additional_income is False:
                self._set_pending_income_types([])

        # Parse and validate the full step before persisting any profile mutation.
        if extracted_data and not self._apply_extracted_data(step.id, extracted_data):
            return {
                "response": display_text or "Some details were missing or invalid. Please try again.",
                "action": "continue",
                "next_step": None,
                "warnings": ["No incomplete record was added to your profile."],
            }

        if step.id == "income_sources":
            selected_income_types = self._process_income_types(extracted_data)

        if step.id in {"welcome", "filing_status"} and not self.profile.personal_info.filing_status:
            return {
                "response": display_text or "Please choose a valid filing status.",
                "action": "continue",
                "next_step": None,
                "warnings": ["Filing status is required before continuing."],
            }

        if extracted_data or step.id == "income_gaps":
            self._save_profile()

        # Determine next step
        next_step_id = get_next_step(step.id, self.profile)

        # Handle special routing for income sources
        if step.id == "income_sources" and extracted_data:
            next_step_id = self._route_first_income_type()

        if step.id == "income_gaps":
            if additional_income is True and selected_income_types:
                next_step_id = self._route_first_income_type()
            elif additional_income is False:
                next_step_id = "adjustments"

        # Handle W-2 "more" routing
        if step.id == "w2_more" and extracted_data:
            has_more = _safe_bool(extracted_data.get("has_more_w2"))
            if has_more is None:
                return {
                    "response": display_text or "Do you have another W-2? Please answer yes or no.",
                    "action": "continue",
                    "next_step": None,
                    "warnings": ["The additional W-2 answer was unclear."],
                }
            if has_more is True:
                next_step_id = "w2_income"
            else:
                next_step_id = self._route_next_income_after("w2")

        if next_step_id == "complete":
            self._update_session_step("complete")
            db = self._get_db()
            try:
                repo = SessionRepository(db)
                repo.update_status(self.session_id, "completed")
            finally:
                db.close()

            warnings = flag_complex_situation(self.profile.summary())
            return {
                "response": display_text,
                "action": "complete",
                "next_step": None,
                "warnings": warnings,
            }

        if next_step_id and next_step_id != self.current_step_id:
            self.current_step_id = next_step_id
            self._update_session_step(next_step_id)
            return {
                "response": display_text,
                "action": "next",
                "next_step": next_step_id,
                "warnings": [],
            }

        return {
            "response": display_text,
            "action": "continue",
            "next_step": None,
            "warnings": [],
        }

    def _apply_extracted_data(self, step_id: str, data: dict) -> bool:
        """Validate and atomically apply one step's extracted data."""
        if not data:
            return True

        if step_id in {"welcome", "filing_status"}:
            status = _normalize_filing_status(data.get("filing_status"))
            if status is None:
                return False
            self.profile.personal_info.filing_status = status

        elif step_id == "personal_info":
            state_value = data.get("state_of_residence")
            is_65 = _safe_bool(data.get("is_65_or_older"))
            if not isinstance(state_value, str) or not state_value.strip() or is_65 is None:
                return False
            self.profile.personal_info.state_of_residence = state_value.upper().strip()
            self.profile.personal_info.age = 66 if is_65 else 35

        elif step_id == "dependents":
            raw_dependents = data.get("dependents", [])
            if not isinstance(raw_dependents, list):
                return False
            parsed_dependents = []
            for dep in raw_dependents:
                if not isinstance(dep, dict):
                    return False
                age = _safe_int(dep.get("age"))
                if age is None or not 0 <= age <= 125:
                    return False
                parsed_dependents.append(
                    Dependent(
                        name=str(dep.get("name") or ""),
                        relationship=str(dep.get("relationship") or ""),
                        age=age,
                    )
                )
            self.profile.personal_info.dependents.extend(parsed_dependents)

        elif step_id == "w2_income":
            employer = data.get("employer_name")
            wages = _safe_number(data.get("wages"))
            federal_withholding = _safe_number(data.get("federal_withholding"))
            optional_amounts = {
                key: _safe_number(data.get(key, 0))
                for key in (
                    "ss_wages",
                    "ss_tax",
                    "medicare_wages",
                    "medicare_tax",
                    "state_wages",
                    "state_withholding",
                )
            }
            if (
                not isinstance(employer, str)
                or not employer.strip()
                or wages is None
                or federal_withholding is None
                or wages < 0
                or federal_withholding < 0
                or any(value is None or value < 0 for value in optional_amounts.values())
            ):
                return False
            w2 = W2Income(
                employer_name=employer.strip(),
                wages=wages,
                federal_withholding=federal_withholding,
                ss_wages=optional_amounts["ss_wages"],
                ss_tax=optional_amounts["ss_tax"],
                medicare_wages=optional_amounts["medicare_wages"],
                medicare_tax=optional_amounts["medicare_tax"],
                state=str(data.get("state") or "").upper().strip(),
                state_wages=optional_amounts["state_wages"],
                state_withholding=optional_amounts["state_withholding"],
            )
            self.profile.income.w2s.append(w2)
            self.profile.payments.federal_withholding = self.profile.income.total_federal_withholding()
            self.profile.payments.state_withholding = self.profile.income.total_state_withholding()

        elif step_id == "self_employment_income":
            business_name = data.get("business_name")
            gross_income = _safe_number(data.get("gross_income"))
            expenses = _safe_number(data.get("expenses"))
            if (
                not isinstance(business_name, str)
                or not business_name.strip()
                or gross_income is None
                or expenses is None
                or gross_income < 0
                or expenses < 0
            ):
                return False
            self.profile.income.self_employment.append(
                SelfEmploymentIncome(
                    business_name=business_name.strip(),
                    gross_income=gross_income,
                    expenses=expenses,
                )
            )

        elif step_id == "interest_income":
            payer_name = data.get("payer_name")
            amount = _safe_number(data.get("amount"))
            is_tax_exempt = _safe_bool(data.get("is_tax_exempt", False))
            if (
                not isinstance(payer_name, str)
                or not payer_name.strip()
                or amount is None
                or amount < 0
                or is_tax_exempt is None
            ):
                return False
            self.profile.income.interest.append(
                InterestIncome(
                    payer_name=payer_name.strip(),
                    amount=amount,
                    is_tax_exempt=is_tax_exempt,
                )
            )

        elif step_id == "dividend_income":
            payer_name = data.get("payer_name")
            ordinary = _safe_number(data.get("ordinary_dividends"))
            qualified = _safe_number(data.get("qualified_dividends"))
            if (
                not isinstance(payer_name, str)
                or not payer_name.strip()
                or ordinary is None
                or qualified is None
                or ordinary < 0
                or qualified < 0
                or qualified > ordinary
            ):
                return False
            self.profile.income.dividends.append(
                DividendIncome(
                    payer_name=payer_name.strip(),
                    ordinary_dividends=ordinary,
                    qualified_dividends=qualified,
                )
            )

        elif step_id == "capital_gains_income":
            description = data.get("description")
            proceeds = _safe_number(data.get("proceeds"))
            cost_basis = _safe_number(data.get("cost_basis"))
            is_long_term = _safe_bool(data.get("is_long_term"))
            if (
                not isinstance(description, str)
                or not description.strip()
                or proceeds is None
                or cost_basis is None
                or proceeds < 0
                or cost_basis < 0
                or is_long_term is None
            ):
                return False
            self.profile.income.capital_gains.append(
                CapitalGain(
                    description=description.strip(),
                    proceeds=proceeds,
                    cost_basis=cost_basis,
                    is_long_term=is_long_term,
                    holding_period_determined=True,
                )
            )

        elif step_id == "retirement_income":
            source = data.get("source")
            gross = _safe_number(data.get("gross_distribution"))
            taxable = _safe_number(data.get("taxable_amount"))
            if (
                not isinstance(source, str)
                or not source.strip()
                or gross is None
                or taxable is None
                or gross < 0
                or taxable < 0
                or taxable > gross
            ):
                return False
            self.profile.income.retirement.append(
                RetirementIncome(source=source.strip(), gross_distribution=gross, taxable_amount=taxable)
            )

        elif step_id == "rental_income":
            description = data.get("property_description")
            gross_rent = _safe_number(data.get("gross_rent"))
            expenses = _safe_number(data.get("expenses"))
            if (
                not isinstance(description, str)
                or not description.strip()
                or gross_rent is None
                or expenses is None
                or gross_rent < 0
                or expenses < 0
            ):
                return False
            self.profile.income.rental.append(
                RentalIncome(
                    property_description=description.strip(),
                    gross_rent=gross_rent,
                    expenses=expenses,
                )
            )

        elif step_id == "other_income":
            raw_amount = data.get("amount", data.get("other_income"))
            if raw_amount is None:
                return True
            amount = _safe_number(raw_amount)
            if amount is None:
                return False
            self.profile.income.other_income = amount
            self.profile.income.other_income_description = str(
                data.get("description", data.get("other_income_description", "")) or ""
            )

        elif step_id == "adjustments":
            fields = (
                "hsa_contributions",
                "ira_contributions",
                "student_loan_interest",
                "educator_expenses",
                "self_employment_health_insurance",
                "alimony_paid",
            )
            parsed = {}
            for field_name in fields:
                if field_name in data and data[field_name] is not None:
                    value = _safe_number(data[field_name])
                    if value is None or value < 0:
                        return False
                    parsed[field_name] = value
            for field_name, value in parsed.items():
                setattr(self.profile.adjustments, field_name, value)

        elif step_id == "deductions_choice":
            preference = str(data.get("deduction_preference") or "auto").strip().lower()
            if preference == "standard":
                self.profile.use_itemized = False
            elif preference == "itemized":
                self.profile.use_itemized = True
            elif preference == "auto":
                self.profile.use_itemized = None
            else:
                return False

        elif step_id == "itemized_deductions":
            fields = (
                "medical_expenses",
                "state_local_taxes",
                "mortgage_interest",
                "charitable_cash",
                "charitable_noncash",
                "other_deductions",
            )
            parsed = {}
            for field_name in fields:
                if field_name in data and data[field_name] is not None:
                    value = _safe_number(data[field_name])
                    if value is None or value < 0:
                        return False
                    parsed[field_name] = value
            for field_name, value in parsed.items():
                setattr(self.profile.itemized_deductions, field_name, value)

        elif step_id == "payments_withholding":
            fields = ("estimated_federal_payments", "estimated_state_payments")
            parsed = {}
            for field_name in fields:
                if field_name in data and data[field_name] is not None:
                    value = _safe_number(data[field_name])
                    if value is None or value < 0:
                        return False
                    parsed[field_name] = value
            for field_name, value in parsed.items():
                setattr(self.profile.payments, field_name, value)

        return True

    def _set_pending_income_types(self, income_types: list[str]) -> None:
        ordered = [income_type for income_type in _INCOME_TYPE_ORDER if income_type in income_types]
        self.profile.interview_state.selected_income_types = ordered
        self._pending_income_types = set(ordered)

    def _process_income_types(self, data: dict) -> list[str]:
        """Parse, canonicalize, deduplicate, and persist selected income types."""
        raw_income_types = data.get("income_types", []) if isinstance(data, dict) else []
        if raw_income_types is None:
            raw_income_types = []
        elif isinstance(raw_income_types, str):
            raw_income_types = [part for part in re.split(r"[,;]", raw_income_types) if part.strip()]
        elif not isinstance(raw_income_types, (list, tuple, set)):
            raw_income_types = [raw_income_types]

        patterns = {
            "self_employment": (
                "1099-nec",
                "1099 nec",
                "self-employment",
                "self employment",
                "freelance",
                "contractor",
                "side income",
            ),
            "interest": ("1099-int", "1099 int", "interest"),
            "dividends": ("1099-div", "1099 div", "dividend"),
            "capital_gains": (
                "1099-b",
                "1099 b",
                "capital gain",
                "stock sale",
                "stocks",
                "crypto",
                "investment sale",
            ),
            "retirement": ("1099-r", "1099 r", "retirement", "pension", "401k"),
            "rental": ("rental", "rent income"),
            "other": ("other", "miscellaneous"),
            "w2": ("w-2", "w2", "wages", "salary", "employment"),
        }

        selected: set[str] = set()
        for raw_value in raw_income_types:
            value = str(raw_value).strip().lower().replace("_", " ")
            if not value:
                continue
            for canonical, aliases in patterns.items():
                if any(alias in value for alias in aliases):
                    # "self employment" must never also match generic employment.
                    if canonical == "w2" and "self employment" in value:
                        continue
                    selected.add(canonical)

        ordered = [income_type for income_type in _INCOME_TYPE_ORDER if income_type in selected]
        self._set_pending_income_types(ordered)
        return ordered

    def _route_first_income_type(self) -> str:
        """Route to the first pending income type."""
        for income_type in _INCOME_TYPE_ORDER:
            if income_type in self._pending_income_types:
                return self._income_type_to_step(income_type)
        return "other_income"

    def _route_next_income_after(self, current_type: str) -> str:
        """Route to the next income type after the current one is done."""
        try:
            idx = _INCOME_TYPE_ORDER.index(current_type)
        except ValueError:
            return "other_income"

        for income_type in _INCOME_TYPE_ORDER[idx + 1 :]:
            if income_type in self._pending_income_types:
                return self._income_type_to_step(income_type)
        return "other_income"

    def _income_type_to_step(self, income_type: str) -> str:
        mapping = {
            "w2": "w2_income",
            "self_employment": "self_employment_income",
            "interest": "interest_income",
            "dividends": "dividend_income",
            "capital_gains": "capital_gains_income",
            "retirement": "retirement_income",
            "rental": "rental_income",
            "other": "other_income",
        }
        return mapping.get(income_type, "other_income")

    def go_back(self) -> str | None:
        """Go back to the previous step. Returns the previous step ID or None."""
        # Simple approach: look at chat history to find the last step transition
        step_order = [
            "welcome",
            "filing_status",
            "personal_info",
            "dependents",
            "income_sources",
            "w2_income",
            "w2_more",
            "self_employment_income",
            "interest_income",
            "dividend_income",
            "capital_gains_income",
            "retirement_income",
            "rental_income",
            "other_income",
            "adjustments",
            "deductions_choice",
            "itemized_deductions",
            "credits",
            "payments_withholding",
            "review_summary",
        ]

        try:
            current_idx = step_order.index(self.current_step_id)
            if current_idx > 0:
                prev_step = step_order[current_idx - 1]
                self.current_step_id = prev_step
                self._update_session_step(prev_step)
                return prev_step
        except ValueError:
            pass

        return None

    def get_status_display(self) -> str:
        """Get a formatted status string for display."""
        progress = self.get_progress()
        profile_summary = self.profile.summary()

        lines = [
            f"Progress: {progress['progress_pct']}% — Currently on: {progress['current_step']}",
            f"Category: {progress['current_category']}",
            "",
            "Collected so far:",
            f"  Filing status: {profile_summary['filing_status'] or 'not set'}",
            f"  State: {profile_summary['state'] or 'not set'}",
            f"  Dependents: {profile_summary['dependents']}",
        ]

        if profile_summary["total_wages"]:
            lines.append(f"  Wages: ${profile_summary['total_wages']:,.2f}")
        if profile_summary["total_self_employment"]:
            lines.append(f"  Self-employment: ${profile_summary['total_self_employment']:,.2f}")
        if profile_summary["total_interest"]:
            lines.append(f"  Interest: ${profile_summary['total_interest']:,.2f}")
        if profile_summary["total_dividends"]:
            lines.append(f"  Dividends: ${profile_summary['total_dividends']:,.2f}")
        if profile_summary["total_capital_gains"]:
            lines.append(f"  Capital gains: ${profile_summary['total_capital_gains']:,.2f}")

        return "\n".join(lines)
