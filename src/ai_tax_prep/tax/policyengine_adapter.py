"""PolicyEngine adapter — translates TaxProfile to PolicyEngine API format and runs calculations."""

import httpx

from ai_tax_prep.core.tax_profile import TaxProfile

PE_API_URL = "https://household.api.policyengine.org/us/calculate"

# State name mapping for PolicyEngine
STATE_CODES_TO_NAMES = {
    "AL": "AL",
    "AK": "AK",
    "AZ": "AZ",
    "AR": "AR",
    "CA": "CA",
    "CO": "CO",
    "CT": "CT",
    "DE": "DE",
    "FL": "FL",
    "GA": "GA",
    "HI": "HI",
    "ID": "ID",
    "IL": "IL",
    "IN": "IN",
    "IA": "IA",
    "KS": "KS",
    "KY": "KY",
    "LA": "LA",
    "ME": "ME",
    "MD": "MD",
    "MA": "MA",
    "MI": "MI",
    "MN": "MN",
    "MS": "MS",
    "MO": "MO",
    "MT": "MT",
    "NE": "NE",
    "NV": "NV",
    "NH": "NH",
    "NJ": "NJ",
    "NM": "NM",
    "NY": "NY",
    "NC": "NC",
    "ND": "ND",
    "OH": "OH",
    "OK": "OK",
    "OR": "OR",
    "PA": "PA",
    "RI": "RI",
    "SC": "SC",
    "SD": "SD",
    "TN": "TN",
    "TX": "TX",
    "UT": "UT",
    "VT": "VT",
    "VA": "VA",
    "WA": "WA",
    "WV": "WV",
    "WI": "WI",
    "WY": "WY",
    "DC": "DC",
}

FILING_STATUS_MAP = {
    "single": "SINGLE",
    "married_filing_jointly": "JOINT",
    "married_filing_separately": "SEPARATE",
    "head_of_household": "HEAD_OF_HOUSEHOLD",
    "qualifying_surviving_spouse": "SURVIVING_SPOUSE",
}


def build_household(profile: TaxProfile) -> dict:
    """Convert a TaxProfile into PolicyEngine household JSON."""
    tax_year = str(profile.tax_year)
    people = {}
    members = []

    if profile.personal_info.filing_status not in FILING_STATUS_MAP:
        raise ValueError("A recognized filing status is required for PolicyEngine.")
    if profile.personal_info.age <= 0:
        raise ValueError("Taxpayer age is required for PolicyEngine.")
    state = profile.personal_info.state_of_residence.upper().strip()
    if state not in STATE_CODES_TO_NAMES:
        raise ValueError("A recognized two-letter state or DC code is required for PolicyEngine.")
    if profile.itemized_deductions.other_deductions:
        raise ValueError("Unclassified itemized deductions cannot be mapped safely to PolicyEngine.")

    # Primary filer
    people["filer"] = {
        "age": {tax_year: profile.personal_info.age},
        "employment_income": {tax_year: profile.income.total_wages()},
        "self_employment_income": {tax_year: profile.income.total_self_employment()},
        "taxable_interest_income": {tax_year: profile.income.total_interest()},
        "qualified_dividend_income": {tax_year: profile.income.total_qualified_dividends()},
        "non_qualified_dividend_income": {
            tax_year: profile.income.total_dividends() - profile.income.total_qualified_dividends()
        },
        "long_term_capital_gains": {
            tax_year: sum(c.gain_loss for c in profile.income.capital_gains if c.is_long_term and c.gain_loss > 0)
        },
        "short_term_capital_gains": {
            tax_year: sum(c.gain_loss for c in profile.income.capital_gains if not c.is_long_term and c.gain_loss > 0)
        },
        "capital_losses": {tax_year: abs(sum(c.gain_loss for c in profile.income.capital_gains if c.gain_loss < 0))},
        "rental_income": {tax_year: profile.income.total_rental()},
        "taxable_pension_income": {tax_year: profile.income.total_retirement()},
        "tax_exempt_interest_income": {tax_year: sum(i.amount for i in profile.income.interest if i.is_tax_exempt)},
        "miscellaneous_income": {tax_year: profile.income.other_income},
        "traditional_ira_contributions_desired": {tax_year: profile.adjustments.ira_contributions},
        "student_loan_interest": {tax_year: profile.adjustments.student_loan_interest},
        "educator_expense": {tax_year: profile.adjustments.educator_expenses},
        "self_employed_health_insurance_premiums": {tax_year: profile.adjustments.self_employment_health_insurance},
        "alimony_expense": {tax_year: profile.adjustments.alimony_paid},
        "other_medical_expenses": {tax_year: profile.itemized_deductions.medical_expenses},
        "home_mortgage_interest": {tax_year: profile.itemized_deductions.mortgage_interest},
        "charitable_cash_donations": {tax_year: profile.itemized_deductions.charitable_cash},
        "charitable_non_cash_donations": {tax_year: profile.itemized_deductions.charitable_noncash},
    }
    members.append("filer")

    # Dependents
    for i, dep in enumerate(profile.personal_info.dependents):
        dep_id = f"dependent_{i}"
        people[dep_id] = {
            "age": {tax_year: dep.age},
            "is_tax_unit_dependent": {tax_year: True},
        }
        members.append(dep_id)

    # Filing status
    filing_status = FILING_STATUS_MAP[profile.personal_info.filing_status]

    tax_unit = {
        "members": members,
        "filing_status": {tax_year: filing_status},
        "health_savings_account_ald": {tax_year: profile.adjustments.hsa_contributions},
        # TaxSight currently collects a combined SALT amount. Supplying it as
        # state/local income tax preserves the combined federal SALT cap.
        "state_withheld_income_tax": {tax_year: profile.itemized_deductions.state_local_taxes},
    }
    if profile.use_itemized is not None:
        tax_unit["tax_unit_itemizes"] = {tax_year: profile.use_itemized}

    household = {
        "people": people,
        "tax_units": {"tax_unit": tax_unit},
        "families": {"family": {"members": members}},
        "households": {
            "household": {
                "members": members,
                "state_code": {tax_year: state},
            }
        },
        "marital_units": {"marital_unit": {"members": ["filer"]}},
        "spm_units": {"spm_unit": {"members": members}},
    }

    return household


def calculate_via_api(profile: TaxProfile) -> dict:
    """Run tax calculation via PolicyEngine's free API.

    Returns dict with federal_tax, state_tax, credits, deductions, etc.
    """
    tax_year = str(profile.tax_year)

    try:
        household = build_household(profile)

        # Add output variables without overwriting explicit input choices such
        # as a forced itemization election.
        tax_unit = household["tax_units"]["tax_unit"]
        for variable in (
            "income_tax",
            "income_tax_before_credits",
            "taxable_income",
            "adjusted_gross_income",
            "standard_deduction",
            "tax_unit_itemizes",
            "itemized_taxable_income_deductions",
            "eitc",
            "ctc",
            "self_employment_tax",
        ):
            tax_unit.setdefault(variable, {tax_year: None})
        household["households"]["household"]["state_income_tax"] = {tax_year: None}

        response = httpx.post(
            PE_API_URL,
            json={"household": household},
            timeout=30.0,
        )
        response.raise_for_status()
        result = response.json()

        tu = result.get("tax_units", {}).get("tax_unit", {})
        hh = result.get("households", {}).get("household", {})

        return {
            "engine": "policyengine_api",
            "federal_income_tax": _extract_value(tu, "income_tax", tax_year),
            "income_tax_before_credits": _extract_value(tu, "income_tax_before_credits", tax_year),
            "taxable_income": _extract_value(tu, "taxable_income", tax_year),
            "agi": _extract_value(tu, "adjusted_gross_income", tax_year),
            "standard_deduction": _extract_value(tu, "standard_deduction", tax_year),
            "itemizes": _extract_value(tu, "tax_unit_itemizes", tax_year),
            "itemized_deduction": _extract_value(tu, "itemized_taxable_income_deductions", tax_year),
            "eitc": _extract_value(tu, "eitc", tax_year),
            "child_tax_credit": _extract_value(tu, "ctc", tax_year),
            "self_employment_tax": _extract_value(tu, "self_employment_tax", tax_year),
            "state_income_tax": _extract_value(hh, "state_income_tax", tax_year),
            "success": True,
        }

    except Exception as e:
        return {
            "engine": "policyengine_api",
            "success": False,
            "error": str(e),
        }


def calculate_local(profile: TaxProfile) -> dict:
    """Run tax calculation using locally installed policyengine-us."""
    try:
        from policyengine_us import Simulation

        household = build_household(profile)
        tax_year = profile.tax_year

        sim = Simulation(situation=household)

        return {
            "engine": "policyengine_local",
            "federal_income_tax": float(sim.calculate("income_tax", tax_year)[0]),
            "income_tax_before_credits": float(sim.calculate("income_tax_before_credits", tax_year)[0]),
            "taxable_income": float(sim.calculate("taxable_income", tax_year)[0]),
            "agi": float(sim.calculate("adjusted_gross_income", tax_year)[0]),
            "standard_deduction": float(sim.calculate("standard_deduction", tax_year)[0]),
            "itemizes": bool(sim.calculate("tax_unit_itemizes", tax_year)[0]),
            "itemized_deduction": float(sim.calculate("itemized_taxable_income_deductions", tax_year)[0]),
            "eitc": float(sim.calculate("eitc", tax_year)[0]),
            "child_tax_credit": float(sim.calculate("ctc", tax_year)[0]),
            "self_employment_tax": float(sim.calculate("self_employment_tax", tax_year)[0]),
            "state_income_tax": float(sim.calculate("state_income_tax", tax_year)[0]),
            "success": True,
        }
    except ImportError:
        return {
            "engine": "policyengine_local",
            "success": False,
            "error": "policyengine-us not installed. Install with: pip install policyengine-us",
        }
    except Exception as e:
        return {
            "engine": "policyengine_local",
            "success": False,
            "error": str(e),
        }


def _extract_value(data: dict, key: str, year: str):
    """Extract a required value from PolicyEngine's nested response format."""
    if key not in data:
        raise ValueError(f"PolicyEngine response is missing required field: {key}")
    val = data[key]
    if isinstance(val, dict):
        if year not in val or val[year] is None:
            raise ValueError(f"PolicyEngine response is missing {key} for tax year {year}")
        return val[year]
    if val is None:
        raise ValueError(f"PolicyEngine response returned null for required field: {key}")
    return val
