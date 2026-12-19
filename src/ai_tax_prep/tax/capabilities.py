"""Pure supported-scope assessment for calculations and user interfaces."""

from ai_tax_prep.core.tax_profile import TaxProfile

SUPPORTED_TAX_YEARS = {2025}
SUPPORTED_FILING_STATUSES = {
    "single",
    "married_filing_jointly",
    "married_filing_separately",
    "head_of_household",
    "qualifying_surviving_spouse",
}
US_STATE_CODES = {
    "AL",
    "AK",
    "AZ",
    "AR",
    "CA",
    "CO",
    "CT",
    "DE",
    "FL",
    "GA",
    "HI",
    "ID",
    "IL",
    "IN",
    "IA",
    "KS",
    "KY",
    "LA",
    "ME",
    "MD",
    "MA",
    "MI",
    "MN",
    "MS",
    "MO",
    "MT",
    "NE",
    "NV",
    "NH",
    "NJ",
    "NM",
    "NY",
    "NC",
    "ND",
    "OH",
    "OK",
    "OR",
    "PA",
    "RI",
    "SC",
    "SD",
    "TN",
    "TX",
    "UT",
    "VT",
    "VA",
    "WA",
    "WV",
    "WI",
    "WY",
    "DC",
}
FALLBACK_STATE_CODES = {
    "AK",
    "FL",
    "NH",
    "NV",
    "SD",
    "TN",
    "TX",
    "WA",
    "WY",
    "CA",
    "NJ",
    "NY",
}


def assess_tax_profile(profile: TaxProfile, engine_mode: str | None = None) -> dict:
    """Return ``supported``, ``estimate_only``, or ``unavailable`` with reasons.

    The function has no I/O and is safe for use by CLI and UI code before a
    calculation is attempted.
    """
    blockers: list[str] = []
    warnings: list[str] = []

    if profile.tax_year not in SUPPORTED_TAX_YEARS:
        blockers.append(f"Tax year {profile.tax_year} is unsupported; TaxSight currently supports 2025 only.")

    filing_status = profile.personal_info.filing_status
    if filing_status not in SUPPORTED_FILING_STATUSES:
        blockers.append("A recognized filing status is required before calculation.")
    elif filing_status in {
        "married_filing_jointly",
        "married_filing_separately",
    }:
        warnings.append(
            "Married filing status is estimate-only because spouse identity, income, "
            "and allocation details are not yet modeled."
        )

    if profile.personal_info.age <= 0:
        blockers.append("Taxpayer age is required before calculation.")
    elif profile.personal_info.age >= 65:
        warnings.append(
            "Age-65-and-older returns are estimate-only because TaxSight does not yet "
            "collect every fact needed for the enhanced 2025 senior deduction."
        )

    state = profile.personal_info.state_of_residence.upper().strip()
    if state not in US_STATE_CODES:
        blockers.append("A recognized two-letter US state or DC code is required before calculation.")

    if engine_mode in {"disabled", "fallback"}:
        warnings.append("PolicyEngine is unavailable or disabled; only a limited fallback estimate can be produced.")
        warnings.append(
            "The limited fallback omits Schedule 1-A deductions for qualified tips, "
            "overtime, passenger-vehicle loan interest, and the enhanced senior deduction."
        )
        if state in US_STATE_CODES and state not in FALLBACK_STATE_CODES:
            blockers.append(
                f"The limited fallback does not support {state} state tax; enable the local PolicyEngine calculation."
            )

    for index, dividend in enumerate(profile.income.dividends, 1):
        if dividend.qualified_dividends > dividend.ordinary_dividends:
            blockers.append(f"Dividend {index}: qualified dividends (1b) cannot exceed ordinary dividends (1a).")
    if (
        any(
            w.state.strip() and w.state.strip().upper() != state and (w.state_withholding or w.state_wages)
            for w in profile.income.w2s
        )
        and state in US_STATE_CODES
    ):
        blockers.append("W-2 state amounts differ from your residence. Multi-state allocation is unsupported.")
    if profile.income.self_employment:
        warnings.append("Self-employment is estimate-only. Verify business expenses, payroll taxes and eligibility.")
    if profile.income.retirement:
        warnings.append("Verify retirement basis, taxable amounts and exceptions before relying on this estimate.")
    if profile.income.capital_gains:
        warnings.append(
            "Verify capital gain holding periods and basis. Loss carryovers and wash sale adjustments require review."
        )
    if profile.adjustments.ira_contributions or profile.adjustments.hsa_contributions:
        warnings.append("Verify eligibility, limits and workplace coverage. Exclude pre-tax payroll deposits.")
    if profile.income.rental:
        warnings.append(
            "Rental income is estimate-only because passive-loss, depreciation, and at-risk details are not collected."
        )

    if profile.income.other_income:
        warnings.append(
            "Miscellaneous income is estimate-only until its tax category and any "
            "special reporting rules are confirmed."
        )

    if profile.personal_info.dependents:
        warnings.append(
            "Dependent-related credits are estimate-only because TaxSight does not "
            "yet collect every support, residency, citizenship, and SSN-eligibility fact."
        )

    if profile.itemized_deductions.state_local_taxes:
        warnings.append(
            "Combined state-and-local taxes are estimate-only because income, sales, "
            "and property tax amounts are not collected separately."
        )

    if any(not gain.holding_period_determined for gain in profile.income.capital_gains):
        warnings.append(
            "At least one capital transaction has an undetermined holding period; capital-gains tax is estimate-only."
        )

    if profile.itemized_deductions.other_deductions:
        warnings.append("Unclassified itemized deductions require review and make the result estimate-only.")

    status = "unavailable" if blockers else "estimate_only" if warnings else "supported"
    return {"status": status, "blockers": blockers, "warnings": warnings}
