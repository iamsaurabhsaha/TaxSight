"""Hybrid tax calculation engine — orchestrates PolicyEngine + custom logic."""

import copy
import hashlib
import json
import math
import re
from importlib.metadata import PackageNotFoundError, version
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ai_tax_prep import __version__
from ai_tax_prep.config.settings import get_settings
from ai_tax_prep.core.tax_profile import TaxProfile
from ai_tax_prep.db.database import get_session_factory, init_db
from ai_tax_prep.db.models import CalculationResult, Document
from ai_tax_prep.llm.client import LLMClient
from ai_tax_prep.tax.capabilities import assess_tax_profile
from ai_tax_prep.tax.custom_calcs import (
    calculate_effective_rates,
    calculate_schedule_c_detail,
    calculate_se_tax_detail,
    calculate_withholding_and_refund,
)
from ai_tax_prep.tax.deductions import find_deductions_and_credits
from ai_tax_prep.tax.policyengine_adapter import calculate_local, calculate_via_api
from ai_tax_prep.tax.savings import apply_savings_amount


def financial_hash(profile: TaxProfile) -> str:
    # Checklist decisions change the review queue, never the financial inputs.
    snapshot = profile.model_copy(deep=True)
    snapshot.interview_state.savings_answers.clear()
    return hashlib.sha256(snapshot.to_json().encode("utf-8")).hexdigest()


class TaxCalculationUnavailableError(RuntimeError):
    """Raised when TaxSight cannot safely produce a calculation."""


class WhatIfChanges(BaseModel):
    """Validated, closed set of changes supported by ``TaxEngine.what_if``."""

    model_config = ConfigDict(extra="forbid")

    savings_id: str | None = None
    savings_amount: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    ira_contribution: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    hsa_contribution: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    filing_status: (
        Literal[
            "single",
            "married_filing_jointly",
            "married_filing_separately",
            "head_of_household",
            "qualifying_surviving_spouse",
        ]
        | None
    ) = None
    additional_income: float | None = Field(default=None, allow_inf_nan=False)
    charitable_donation: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    use_itemized: bool | None = None
    retirement_contribution: float | None = Field(default=None, ge=0, allow_inf_nan=False)

    @field_validator("filing_status", mode="before")
    @classmethod
    def normalize_filing_status(cls, value):
        if value is None or not isinstance(value, str):
            return value
        return re.sub(r"[^a-z]+", "_", value.strip().lower()).strip("_")


class TaxEngine:
    """Orchestrates tax calculations using PolicyEngine + custom logic."""

    _db_factory = None

    def __init__(self, session_id: str, llm: LLMClient | None = None):
        self.session_id = session_id
        self.settings = get_settings()
        self.llm = llm or LLMClient()
        init_db()
        self._db_factory = get_session_factory()

    def _get_db(self):
        return self._db_factory()

    def calculate(self, profile: TaxProfile, *, persist: bool = True) -> dict:
        """Run a calculation, preserving scope and engine-failure provenance."""
        mode = self.settings.pe_mode
        if self.session_id and self._db_factory is not None:
            with self._get_db() as db:
                if (
                    db.query(Document.id)
                    .filter(
                        Document.session_id == self.session_id,
                        Document.applied_at.is_(None),
                        Document.review_status != "rejected",
                    )
                    .first()
                ):
                    raise TaxCalculationUnavailableError(
                        "Review and apply or reject every document before calculating."
                    )
        scope = assess_tax_profile(profile, engine_mode=mode)
        if scope["blockers"]:
            raise TaxCalculationUnavailableError(" ".join(scope["blockers"]))

        if mode == "local":
            primary_result = calculate_local(profile)
        elif mode == "api":
            if self.settings.allow_external_services:
                primary_result = calculate_via_api(profile)
            else:
                primary_result = {
                    "engine": "policyengine_api",
                    "success": False,
                    "error": ("PolicyEngine API use requires explicit external-service consent."),
                }
        elif mode == "disabled":
            primary_result = {
                "engine": "policyengine_disabled",
                "success": False,
                "error": "PolicyEngine is disabled by configuration.",
            }
        else:
            primary_result = {
                "engine": "policyengine_unknown",
                "success": False,
                "error": f"Unsupported PolicyEngine mode: {mode}",
            }

        primary_error = None
        warnings = list(scope["warnings"])
        if primary_result.get("success"):
            required = (
                "agi",
                "taxable_income",
                "standard_deduction",
                "itemized_deduction",
                "eitc",
                "child_tax_credit",
                "federal_income_tax",
                "income_tax_before_credits",
                "self_employment_tax",
                "state_income_tax",
            )
            if type(primary_result.get("itemizes")) is not bool or any(
                type(primary_result.get(k)) not in (int, float) or not math.isfinite(primary_result[k])
                for k in required
            ):
                raise TaxCalculationUnavailableError("Calculation returned incomplete or invalid amounts.")
            pe_result = primary_result
            calculation_status = "estimate_only" if warnings else "supported"
        else:
            primary_error = str(primary_result.get("error") or "Unknown PolicyEngine failure")
            fallback_scope = assess_tax_profile(profile, engine_mode="fallback")
            if fallback_scope["blockers"]:
                reason = " ".join(fallback_scope["blockers"])
                raise TaxCalculationUnavailableError(
                    f"PolicyEngine calculation was unavailable ({primary_error}). {reason}"
                )
            warnings.extend(fallback_scope["warnings"])
            warnings.append(f"PolicyEngine calculation was unavailable: {primary_error}")
            pe_result = self._fallback_estimate(profile)
            calculation_status = "limited_estimate"

        warnings.extend(pe_result.get("warnings", []))
        warnings.extend(pe_result.get("phaseout_warnings", []))
        warnings = list(dict.fromkeys(warnings))

        se_detail = calculate_se_tax_detail(profile)
        custom_result = calculate_withholding_and_refund(profile, pe_result)
        schedule_c = calculate_schedule_c_detail(profile)
        rates = calculate_effective_rates(profile, pe_result, custom_result)
        suggestions = find_deductions_and_credits(profile, pe_result)

        result = {
            "success": True,
            "calculation_status": calculation_status,
            "is_estimate": calculation_status != "supported",
            "tax_year": profile.tax_year,
            "filing_status": profile.personal_info.filing_status,
            "state": profile.personal_info.state_of_residence,
            "total_gross_income": rates["total_gross_income"],
            "agi": pe_result["agi"],
            "taxable_income": pe_result["taxable_income"],
            "standard_deduction": pe_result["standard_deduction"],
            "itemizes": pe_result["itemizes"],
            "itemized_total": pe_result.get("itemized_deduction", profile.itemized_deductions.total()),
            "deduction_used": pe_result.get(
                "deduction_used",
                pe_result.get("itemized_deduction", 0) if pe_result["itemizes"] else pe_result["standard_deduction"],
            ),
            "federal_income_tax": pe_result["federal_income_tax"],
            "income_tax_before_credits": pe_result["income_tax_before_credits"],
            "se_tax_detail": se_detail,
            "schedule_c": schedule_c,
            "eitc": pe_result["eitc"],
            "child_tax_credit": pe_result["child_tax_credit"],
            "state_income_tax": custom_result["total_state_tax"],
            "self_employment_tax": pe_result["self_employment_tax"],
            **custom_result,
            **rates,
            "deduction_credit_suggestions": suggestions,
            "engine_used": pe_result.get("engine", "unknown"),
            "primary_engine": primary_result.get("engine", "unknown"),
            "primary_engine_error": primary_error,
            "app_version": __version__,
            "policy_version": _policy_version(pe_result.get("engine", "unknown")),
            "schema_version": "1",
            "input_hash": financial_hash(profile),
            "warnings": warnings,
        }

        if profile.use_itemized is None:
            result["deduction_recommendation"] = "itemized" if result["itemizes"] else "standard"

        if persist:
            self.save_result(profile, result)

        return result

    def what_if(self, profile: TaxProfile, changes: dict) -> dict:
        """Run a what-if scenario: apply temporary changes and compare results.

        Args:
            profile: Current tax profile
            changes: Dict of changes to apply, e.g.:
                {"ira_contribution": 5000}
                {"filing_status": "married_filing_jointly"}
                {"additional_income": 10000}

        Returns:
            Dict with "baseline", "scenario", and "difference" results.
        """
        validated = WhatIfChanges.model_validate(changes)
        fields_set = validated.model_fields_set

        # Scenario exploration must not create calculation-history records.
        modified = copy.deepcopy(profile)
        if fields_set & {"savings_id", "savings_amount"}:
            if (
                fields_set != {"savings_id", "savings_amount"}
                or not validated.savings_id
                or validated.savings_amount is None
            ):
                raise ValueError("Preview one savings question and amount at a time.")
            apply_savings_amount(modified, validated.savings_id, validated.savings_amount)

        if validated.ira_contribution is not None:
            modified.adjustments.ira_contributions = validated.ira_contribution
        if validated.hsa_contribution is not None:
            modified.adjustments.hsa_contributions = validated.hsa_contribution
        if validated.filing_status is not None:
            modified.personal_info.filing_status = validated.filing_status
        if validated.additional_income is not None:
            modified.income.other_income += validated.additional_income
        if validated.charitable_donation is not None:
            modified.itemized_deductions.charitable_cash += validated.charitable_donation
        if "use_itemized" in fields_set:
            modified.use_itemized = validated.use_itemized
        if validated.retirement_contribution is not None:
            modified.adjustments.ira_contributions += validated.retirement_contribution

        baseline = self.calculate(profile, persist=False)
        scenario = self.calculate(modified, persist=False)
        if baseline["engine_used"] != scenario["engine_used"]:
            raise TaxCalculationUnavailableError("The engine changed during comparison. Retry with the same engine.")

        # Compare
        difference = {
            "federal_tax_change": scenario["total_federal_tax"] - baseline["total_federal_tax"],
            "state_tax_change": scenario["state_income_tax"] - baseline["state_income_tax"],
            "total_tax_change": (
                (scenario["total_federal_tax"] + scenario["state_income_tax"])
                - (baseline["total_federal_tax"] + baseline["state_income_tax"])
            ),
            "refund_change": scenario["total_refund_or_owed"] - baseline["total_refund_or_owed"],
            "agi_change": scenario["agi"] - baseline["agi"],
        }

        return {
            "baseline": baseline,
            "scenario": scenario,
            "difference": {key: round(value, 2) for key, value in difference.items()},
            "changes_applied": validated.model_dump(exclude_unset=True),
        }

    def explain_results(self, result: dict) -> str:
        """Return a deterministic explanation whose signs match the calculation."""
        filing_status = str(result.get("filing_status", "")).replace("_", " ").title()
        deduction = "itemized" if result.get("itemizes") else "standard"
        total_balance = float(result.get("total_refund_or_owed", 0))
        if total_balance >= 0:
            balance_sentence = f"The estimated combined refund is ${total_balance:,.2f}."
        else:
            balance_sentence = f"The estimated combined amount owed is ${abs(total_balance):,.2f}."

        if "federal_refund_or_owed" in result and "state_refund_or_owed" in result:
            balances = []
            for jurisdiction in ("federal", "state"):
                amount = result[f"{jurisdiction}_refund_or_owed"]
                label = "refund" if amount > 0 else "amount owed" if amount < 0 else "balance"
                balances.append(f"Estimated {jurisdiction} {label} is ${abs(amount):,.2f}.")
            balance_sentence = " ".join(balances)

        status = result.get("calculation_status", "estimate_only")
        status_sentence = (
            "This is a limited fallback estimate because the full calculation engine was unavailable."
            if status == "limited_estimate"
            else "This result is marked estimate-only because one or more inputs require review."
            if status == "estimate_only"
            else "The calculation completed within TaxSight's supported scope."
        )
        return " ".join(
            [
                f"For tax year {result.get('tax_year')}, the {filing_status} return has "
                f"${float(result.get('agi', 0)):,.2f} of adjusted gross income and "
                f"${float(result.get('taxable_income', 0)):,.2f} of taxable income after the {deduction} deduction.",
                f"Estimated federal income tax is ${float(result.get('federal_income_tax', 0)):,.2f}, "
                f"and estimated state income tax is ${float(result.get('state_income_tax', 0)):,.2f}.",
                balance_sentence,
                f"The estimated effective total tax rate is {float(result.get('effective_total_rate', 0)):.1f}%.",
                status_sentence,
                "This estimate is for informational purposes and is not professional tax advice.",
            ]
        )

    def _fallback_estimate(self, profile: TaxProfile) -> dict:
        """Produce a visibly limited 2025 estimate for the supported subset."""
        from ai_tax_prep.tax.custom_calcs import apply_adjustment_phaseouts

        if profile.tax_year != 2025:
            raise TaxCalculationUnavailableError(
                f"Fallback calculation is unavailable for tax year {profile.tax_year}."
            )

        total_income = (
            profile.income.total_wages()
            + profile.income.total_self_employment()
            + profile.income.total_interest()
            + profile.income.total_dividends()
            + profile.federal_capital_income()
            + profile.income.total_rental()
            + profile.income.total_retirement()
            + profile.income.other_income
        )

        standard_deductions = {
            "single": 15_750,
            "married_filing_jointly": 31_500,
            "married_filing_separately": 15_750,
            "head_of_household": 23_625,
            "qualifying_surviving_spouse": 31_500,
        }
        filing_status = profile.personal_info.filing_status
        if filing_status not in standard_deductions:
            raise TaxCalculationUnavailableError("Fallback calculation requires a recognized filing status.")
        std_ded = standard_deductions[filing_status]

        se_detail = calculate_se_tax_detail(profile)
        stated_se_deduction = profile.adjustments.self_employment_tax_deduction
        se_tax_deduction = stated_se_deduction or se_detail["se_tax_deduction"]
        other_adjustments = (
            profile.adjustments.total() - profile.adjustments.student_loan_interest - stated_se_deduction
        )

        # Student-loan-interest MAGI adds that deduction back, while retaining
        # the other above-the-line deductions.
        student_loan_magi = total_income - other_adjustments - se_tax_deduction
        phaseout_result = apply_adjustment_phaseouts(profile, student_loan_magi)
        corrections = phaseout_result["corrections"]
        allowed_student_loan_interest = corrections.get(
            "student_loan_interest", min(profile.adjustments.student_loan_interest, 2_500)
        )
        corrected_adjustments = other_adjustments + se_tax_deduction + allowed_student_loan_interest
        agi = total_income - corrected_adjustments

        itemized = profile.itemized_deductions
        medical_deduction = max(0, itemized.medical_expenses - max(0, agi) * 0.075)
        if filing_status == "married_filing_separately":
            salt_initial_cap = 20_000
            salt_phaseout_threshold = 250_000
            salt_floor = 5_000
        else:
            salt_initial_cap = 40_000
            salt_phaseout_threshold = 500_000
            salt_floor = 10_000
        salt_cap = max(
            salt_floor,
            salt_initial_cap - max(0, agi - salt_phaseout_threshold) * 0.30,
        )
        allowed_salt = min(itemized.state_local_taxes, salt_cap)
        itemized_deduction = (
            medical_deduction
            + allowed_salt
            + itemized.mortgage_interest
            + itemized.charitable_cash
            + itemized.charitable_noncash
            + itemized.other_deductions
        )

        if profile.use_itemized is True:
            uses_itemized = True
        elif profile.use_itemized is False:
            uses_itemized = False
        else:
            uses_itemized = itemized_deduction > std_ded
        deduction_used = itemized_deduction if uses_itemized else std_ded
        taxable = max(0, agi - deduction_used)

        qualified_divs = profile.income.total_qualified_dividends()
        net_long_term_gains = sum(gain.gain_loss for gain in profile.income.capital_gains if gain.is_long_term)
        net_capital_gains = profile.income.total_capital_gains()
        preferential_capital_gains = max(0, min(net_capital_gains, net_long_term_gains))
        preferential_income = min(taxable, qualified_divs + preferential_capital_gains)
        ordinary_taxable = max(0, taxable - preferential_income)

        ordinary_tax = self._rough_federal_tax(ordinary_taxable, filing_status)
        preferential_tax = self._qualified_dividend_tax(preferential_income, ordinary_taxable, filing_status)
        income_tax_before_credits = ordinary_tax + preferential_tax

        qualifying_children = sum(
            1
            for dependent in profile.personal_info.dependents
            if dependent.age < 17 and dependent.months_lived_with_you > 6
        )
        ctc_before_phaseout = qualifying_children * 2_200
        ctc_phaseout_threshold = 400_000 if filing_status == "married_filing_jointly" else 200_000
        excess_magi = max(0, agi - ctc_phaseout_threshold)
        ctc_phaseout = math.ceil(excess_magi / 1_000) * 50 if excess_magi else 0
        available_ctc = max(0, ctc_before_phaseout - ctc_phaseout)
        applied_ctc = min(income_tax_before_credits, available_ctc)
        federal_tax = max(0, income_tax_before_credits - applied_ctc)

        state = profile.personal_info.state_of_residence
        state_tax = self._rough_state_tax(agi, state, profile.personal_info.filing_status)

        warnings = [
            "LIMITED ESTIMATE: simplified fallback rules were used; do not treat this as a filing-ready result.",
            "State tax is a simplified estimate and may omit state deductions, credits, and local taxes.",
            "Refundable credits, including EITC and the refundable child-tax-credit "
            "portion, are not calculated by the fallback.",
            "IRA, HSA, and other adjustments are used as entered; the fallback does "
            "not validate every eligibility, deductibility, or contribution limit.",
        ]
        if profile.personal_info.age >= 65:
            warnings.append("The fallback does not calculate every age-based 2025 deduction enhancement.")
        warnings.extend(phaseout_result["warnings"])

        return {
            "engine": "fallback",
            "success": True,
            "federal_income_tax": federal_tax,
            "income_tax_before_credits": income_tax_before_credits,
            "taxable_income": taxable,
            "agi": agi,
            "standard_deduction": std_ded,
            "itemizes": uses_itemized,
            "itemized_deduction": itemized_deduction,
            "deduction_used": deduction_used,
            "eitc": 0,
            "child_tax_credit": applied_ctc,
            "self_employment_tax": se_detail["total_se_tax"],
            "state_income_tax": state_tax,
            "warnings": warnings,
            "phaseout_warnings": [],
        }

    def _rough_federal_tax(self, taxable_income: float, filing_status: str) -> float:
        """Federal tax estimate using 2025 tax brackets."""
        if filing_status in {"married_filing_jointly", "qualifying_surviving_spouse"}:
            brackets = [
                (23_850, 0.10),
                (96_950, 0.12),
                (206_700, 0.22),
                (394_600, 0.24),
                (501_050, 0.32),
                (751_600, 0.35),
                (float("inf"), 0.37),
            ]
        elif filing_status == "married_filing_separately":
            brackets = [
                (11_925, 0.10),
                (48_475, 0.12),
                (103_350, 0.22),
                (197_300, 0.24),
                (250_525, 0.32),
                (375_800, 0.35),
                (float("inf"), 0.37),
            ]
        elif filing_status == "head_of_household":
            brackets = [
                (17_000, 0.10),
                (64_850, 0.12),
                (103_350, 0.22),
                (197_300, 0.24),
                (250_500, 0.32),
                (626_350, 0.35),
                (float("inf"), 0.37),
            ]
        else:
            brackets = [
                (11_925, 0.10),
                (48_475, 0.12),
                (103_350, 0.22),
                (197_300, 0.24),
                (250_525, 0.32),
                (626_350, 0.35),
                (float("inf"), 0.37),
            ]

        tax = 0
        prev = 0
        for limit, rate in brackets:
            if taxable_income <= prev:
                break
            taxable_in_bracket = min(taxable_income, limit) - prev
            tax += taxable_in_bracket * rate
            prev = limit

        return tax

    def _qualified_dividend_tax(self, qualified_divs: float, ordinary_taxable: float, filing_status: str) -> float:
        """Calculate tax on qualified dividends at preferential rates (0%/15%/20%)."""
        if qualified_divs <= 0:
            return 0

        thresholds = {
            "single": (48_350, 533_400),
            "married_filing_jointly": (96_700, 600_050),
            "married_filing_separately": (48_350, 300_000),
            "head_of_household": (64_750, 566_700),
            "qualifying_surviving_spouse": (96_700, 600_050),
        }
        zero_pct_limit, fifteen_pct_limit = thresholds[filing_status]

        # The rate depends on where the dividends fall in the tax bracket stack
        total_taxable = ordinary_taxable + qualified_divs

        if total_taxable <= zero_pct_limit:
            return 0
        elif ordinary_taxable >= fifteen_pct_limit:
            return qualified_divs * 0.20
        elif ordinary_taxable >= zero_pct_limit:
            # All qualified divs at 15% (or 20% if above threshold)
            in_15_band = min(qualified_divs, fifteen_pct_limit - ordinary_taxable)
            in_20_band = max(0, qualified_divs - in_15_band)
            return in_15_band * 0.15 + in_20_band * 0.20
        else:
            # Some at 0%, rest at 15%
            in_zero_band = min(qualified_divs, zero_pct_limit - ordinary_taxable)
            remaining = qualified_divs - in_zero_band
            in_15_band = min(remaining, fifteen_pct_limit - zero_pct_limit)
            in_20_band = max(0, remaining - in_15_band)
            return in_15_band * 0.15 + in_20_band * 0.20

    def _rough_state_tax(self, agi: float, state: str, filing_status: str) -> float:
        """Calculate rough state income tax. Uses actual brackets for common states."""
        state = state.upper().strip()
        if state in ("FL", "TX", "NV", "WA", "WY", "SD", "TN", "AK", "NH"):
            return 0  # No state income tax

        # NJ brackets (2025, single/MFJ)
        if state == "NJ":
            nj_brackets = [
                (20_000, 0.014),
                (35_000, 0.0175),
                (40_000, 0.035),
                (75_000, 0.05525),
                (500_000, 0.0637),
                (1_000_000, 0.0897),
                (float("inf"), 0.1075),
            ]
            tax = 0
            prev = 0
            for limit, rate in nj_brackets:
                if agi <= prev:
                    break
                taxable_in_bracket = min(agi, limit) - prev
                tax += taxable_in_bracket * rate
                prev = limit
            return tax

        # NY brackets (simplified, single)
        if state == "NY":
            ny_brackets = [
                (8_500, 0.04),
                (11_700, 0.045),
                (13_900, 0.0525),
                (80_650, 0.0585),
                (215_400, 0.0625),
                (1_077_550, 0.0685),
                (float("inf"), 0.0882),
            ]
            tax = 0
            prev = 0
            for limit, rate in ny_brackets:
                if agi <= prev:
                    break
                taxable_in_bracket = min(agi, limit) - prev
                tax += taxable_in_bracket * rate
                prev = limit
            return tax

        # CA brackets (simplified, single)
        if state == "CA":
            ca_brackets = [
                (10_412, 0.01),
                (24_684, 0.02),
                (38_959, 0.04),
                (54_081, 0.06),
                (68_350, 0.08),
                (349_137, 0.093),
                (418_961, 0.103),
                (698_271, 0.113),
                (float("inf"), 0.123),
            ]
            tax = 0
            prev = 0
            for limit, rate in ca_brackets:
                if agi <= prev:
                    break
                taxable_in_bracket = min(agi, limit) - prev
                tax += taxable_in_bracket * rate
                prev = limit
            return tax

        raise TaxCalculationUnavailableError(
            f"The limited fallback does not support {state or 'an unknown state'} state tax."
        )

    def save_result(self, profile: TaxProfile, result: dict):
        """Persist a result after adding web disclosures, in a single insert."""

        db = self._get_db()
        try:
            # Serialize only JSON-safe parts
            safe_result = {k: v for k, v in result.items() if k != "deduction_credit_suggestions"}
            safe_result["deduction_credit_suggestions"] = [
                {k: v for k, v in s.items()} for s in result.get("deduction_credit_suggestions", [])
            ]

            calc = CalculationResult(
                session_id=self.session_id,
                calc_type="combined",
                engine_used=result.get("engine_used", "unknown"),
                input_snapshot=profile.to_json(),
                result_data=json.dumps(safe_result, default=str),
                warnings=json.dumps(result.get("warnings", [])),
                calculation_status=result.get("calculation_status", "estimate_only"),
                app_version=result.get("app_version"),
                policy_version=result.get("policy_version"),
                schema_version=result.get("schema_version", "1"),
                input_hash=result.get("input_hash"),
            )
            db.add(calc)
            db.commit()
        finally:
            db.close()


def _policy_version(engine: str) -> str:
    """Return a reproducible local version or an explicit remote/fallback marker."""
    if engine == "policyengine_local":
        try:
            return f"policyengine-us:{version('policyengine-us')}"
        except PackageNotFoundError:
            return "policyengine-us:unknown"
    if engine == "policyengine_api":
        return "policyengine-api:remote-unversioned"
    if engine == "fallback":
        return "taxsight-fallback:2025-v1"
    return f"{engine}:unknown"
