"""Pydantic models representing a complete taxpayer profile."""

import hashlib
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

NonNegativeAmount = Annotated[float, Field(ge=0, allow_inf_nan=False)]
FiniteAmount = Annotated[float, Field(allow_inf_nan=False)]


class ProfileModel(BaseModel):
    """Base profile model that keeps assignments inside the validated schema."""

    model_config = ConfigDict(validate_assignment=True)


class W2Income(ProfileModel):
    employer_name: str = ""
    employer_ein: str = ""
    wages: NonNegativeAmount = 0.0
    federal_withholding: NonNegativeAmount = 0.0
    ss_wages: NonNegativeAmount = 0.0
    ss_tax: NonNegativeAmount = 0.0
    medicare_wages: NonNegativeAmount = 0.0
    medicare_tax: NonNegativeAmount = 0.0
    state: str = ""
    state_wages: NonNegativeAmount = 0.0
    state_withholding: NonNegativeAmount = 0.0


class SelfEmploymentIncome(ProfileModel):
    business_name: str = ""
    gross_income: NonNegativeAmount = 0.0
    expenses: NonNegativeAmount = 0.0

    @property
    def net_income(self) -> float:
        return self.gross_income - self.expenses


class InterestIncome(ProfileModel):
    payer_name: str = ""
    amount: NonNegativeAmount = 0.0
    is_tax_exempt: bool = False


class DividendIncome(ProfileModel):
    payer_name: str = ""
    ordinary_dividends: NonNegativeAmount = 0.0
    qualified_dividends: NonNegativeAmount = 0.0


class CapitalGain(ProfileModel):
    description: str = ""
    date_acquired: str = ""
    date_sold: str = ""
    proceeds: NonNegativeAmount = 0.0
    cost_basis: NonNegativeAmount = 0.0
    is_long_term: bool = False
    holding_period_determined: bool = False

    @property
    def gain_loss(self) -> float:
        return self.proceeds - self.cost_basis


class RetirementIncome(ProfileModel):
    source: str = ""
    gross_distribution: NonNegativeAmount = 0.0
    taxable_amount: NonNegativeAmount = 0.0


class RentalIncome(ProfileModel):
    property_description: str = ""
    gross_rent: NonNegativeAmount = 0.0
    expenses: NonNegativeAmount = 0.0

    @property
    def net_income(self) -> float:
        return self.gross_rent - self.expenses


class Income(ProfileModel):
    w2s: list[W2Income] = Field(default_factory=list)
    self_employment: list[SelfEmploymentIncome] = Field(default_factory=list)
    interest: list[InterestIncome] = Field(default_factory=list)
    dividends: list[DividendIncome] = Field(default_factory=list)
    capital_gains: list[CapitalGain] = Field(default_factory=list)
    retirement: list[RetirementIncome] = Field(default_factory=list)
    rental: list[RentalIncome] = Field(default_factory=list)
    other_income: FiniteAmount = 0.0
    other_income_description: str = ""

    def total_wages(self) -> float:
        return sum(w.wages for w in self.w2s)

    def total_self_employment(self) -> float:
        return sum(s.net_income for s in self.self_employment)

    def total_interest(self) -> float:
        return sum(i.amount for i in self.interest if not i.is_tax_exempt)

    def total_dividends(self) -> float:
        return sum(d.ordinary_dividends for d in self.dividends)

    def total_qualified_dividends(self) -> float:
        return sum(d.qualified_dividends for d in self.dividends)

    def total_capital_gains(self) -> float:
        return sum(c.gain_loss for c in self.capital_gains)

    def total_rental(self) -> float:
        return sum(r.net_income for r in self.rental)

    def total_retirement(self) -> float:
        return sum(r.taxable_amount for r in self.retirement)

    def total_federal_withholding(self) -> float:
        return sum(w.federal_withholding for w in self.w2s)

    def total_state_withholding(self) -> float:
        return sum(w.state_withholding for w in self.w2s)


class ItemizedDeductions(ProfileModel):
    medical_expenses: NonNegativeAmount = 0.0
    state_local_taxes: NonNegativeAmount = 0.0
    mortgage_interest: NonNegativeAmount = 0.0
    charitable_cash: NonNegativeAmount = 0.0
    charitable_noncash: NonNegativeAmount = 0.0
    other_deductions: NonNegativeAmount = 0.0

    def total(self) -> float:
        return (
            self.medical_expenses
            + self.state_local_taxes
            + self.mortgage_interest
            + self.charitable_cash
            + self.charitable_noncash
            + self.other_deductions
        )


class Adjustments(ProfileModel):
    hsa_contributions: NonNegativeAmount = 0.0
    ira_contributions: NonNegativeAmount = 0.0
    student_loan_interest: NonNegativeAmount = 0.0
    educator_expenses: NonNegativeAmount = 0.0
    self_employment_tax_deduction: NonNegativeAmount = 0.0
    self_employment_health_insurance: NonNegativeAmount = 0.0
    alimony_paid: NonNegativeAmount = 0.0

    def total(self) -> float:
        return (
            self.hsa_contributions
            + self.ira_contributions
            + self.student_loan_interest
            + self.educator_expenses
            + self.self_employment_tax_deduction
            + self.self_employment_health_insurance
            + self.alimony_paid
        )


class Dependent(ProfileModel):
    name: str = ""
    relationship: str = ""
    age: int = Field(default=0, ge=0, le=125)
    ssn_last_four: str = ""
    months_lived_with_you: int = Field(default=12, ge=0, le=12)


class PersonalInfo(ProfileModel):
    first_name: str = ""
    last_name: str = ""
    age: int = Field(default=0, ge=0, le=125)
    filing_status: str = ""
    state_of_residence: str = ""
    dependents: list[Dependent] = Field(default_factory=list)


class Payments(ProfileModel):
    """Tax payments, separated by source to avoid double counting.

    ``federal_withholding`` and ``state_withholding`` remain the aggregate W-2
    amounts for backwards compatibility. Withholding reported on non-W-2 forms
    belongs in the corresponding ``other_*`` field.
    """

    federal_withholding: NonNegativeAmount = 0.0
    state_withholding: NonNegativeAmount = 0.0
    other_federal_withholding: NonNegativeAmount = 0.0
    other_state_withholding: NonNegativeAmount = 0.0
    estimated_federal_payments: NonNegativeAmount = 0.0
    estimated_state_payments: NonNegativeAmount = 0.0

    def total_federal_withholding(self) -> float:
        return self.federal_withholding + self.other_federal_withholding

    def total_state_withholding(self) -> float:
        return self.state_withholding + self.other_state_withholding


class InterviewState(ProfileModel):
    """Persisted interview-only routing state stored in the profile JSON."""

    savings_answers: dict[str, Literal["no", "follow_up", "checked"]] = Field(default_factory=dict)
    selected_income_types: list[str] = Field(default_factory=list)


class TaxProfile(ProfileModel):
    personal_info: PersonalInfo = Field(default_factory=PersonalInfo)
    income: Income = Field(default_factory=Income)
    adjustments: Adjustments = Field(default_factory=Adjustments)
    itemized_deductions: ItemizedDeductions = Field(default_factory=ItemizedDeductions)
    use_itemized: bool | None = None  # None = auto-optimize
    payments: Payments = Field(default_factory=Payments)
    interview_state: InterviewState = Field(default_factory=InterviewState)
    tax_year: int = Field(default=2025, ge=2000, le=2100)

    def reconcile_w2(self, *, clear: bool = False) -> None:
        """Use form totals when available, keeping legacy aggregate-only profiles readable."""
        if self.income.w2s or clear:
            self.payments.federal_withholding = round(self.income.total_federal_withholding(), 2)
            self.payments.state_withholding = round(self.income.total_state_withholding(), 2)

    def federal_capital_income(self) -> float:
        """Schedule D line 21. Carryovers are outside the current model."""
        limit = 1500 if self.personal_info.filing_status == "married_filing_separately" else 3000
        return max(-limit, self.income.total_capital_gains())

    def revision(self) -> str:
        return hashlib.sha256(self.to_json().encode()).hexdigest()

    def to_json(self) -> str:
        return self.model_dump_json(indent=2)

    @classmethod
    def from_json(cls, data: str) -> "TaxProfile":
        return cls.model_validate_json(data)

    def summary(self) -> dict:
        return {
            "filing_status": self.personal_info.filing_status,
            "state": self.personal_info.state_of_residence,
            "total_wages": self.income.total_wages(),
            "total_self_employment": self.income.total_self_employment(),
            "total_interest": self.income.total_interest(),
            "total_dividends": self.income.total_dividends(),
            "total_capital_gains": self.income.total_capital_gains(),
            "total_rental": self.income.total_rental(),
            "total_retirement": self.income.total_retirement(),
            "dependents": len(self.personal_info.dependents),
            "adjustments": self.adjustments.total(),
            "itemized_deductions": self.itemized_deductions.total(),
        }
