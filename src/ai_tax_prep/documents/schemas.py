"""Strict, minimal schemas for tax document extraction."""

from pydantic import BaseModel, ConfigDict, Field


class ExtractionModel(BaseModel):
    """Base model that rejects invented fields and non-finite values."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class W2Data(ExtractionModel):
    employer_name: str = Field("", max_length=200)
    wages: float = Field(0.0, ge=0, allow_inf_nan=False, description="Box 1: Wages, tips, other compensation")
    federal_withholding: float = Field(0.0, ge=0, allow_inf_nan=False, description="Box 2: Federal income tax withheld")
    ss_wages: float = Field(0.0, ge=0, allow_inf_nan=False, description="Box 3: Social security wages")
    ss_tax: float = Field(0.0, ge=0, allow_inf_nan=False, description="Box 4: Social security tax withheld")
    medicare_wages: float = Field(0.0, ge=0, allow_inf_nan=False, description="Box 5: Medicare wages and tips")
    medicare_tax: float = Field(0.0, ge=0, allow_inf_nan=False, description="Box 6: Medicare tax withheld")
    state: str = Field("", max_length=2, description="Box 15: State")
    state_wages: float = Field(0.0, ge=0, allow_inf_nan=False, description="Box 16: State wages")
    state_tax: float = Field(0.0, ge=0, allow_inf_nan=False, description="Box 17: State income tax")


class Form1099NEC(ExtractionModel):
    payer_name: str = Field("", max_length=200)
    nonemployee_compensation: float = Field(
        0.0, ge=0, allow_inf_nan=False, description="Box 1: Nonemployee compensation"
    )
    federal_withholding: float = Field(0.0, ge=0, allow_inf_nan=False, description="Box 4: Federal income tax withheld")


class Form1099INT(ExtractionModel):
    payer_name: str = Field("", max_length=200)
    interest_income: float = Field(0.0, ge=0, allow_inf_nan=False, description="Box 1: Interest income")
    early_withdrawal_penalty: float = Field(
        0.0, ge=0, allow_inf_nan=False, description="Box 2: Early withdrawal penalty"
    )
    us_savings_bond_interest: float = Field(
        0.0, ge=0, allow_inf_nan=False, description="Box 3: Interest on U.S. Savings Bonds"
    )
    federal_withholding: float = Field(0.0, ge=0, allow_inf_nan=False, description="Box 4: Federal income tax withheld")
    tax_exempt_interest: float = Field(0.0, ge=0, allow_inf_nan=False, description="Box 8: Tax-exempt interest")


class Form1099DIV(ExtractionModel):
    payer_name: str = Field("", max_length=200)
    ordinary_dividends: float = Field(0.0, ge=0, allow_inf_nan=False, description="Box 1a: Total ordinary dividends")
    qualified_dividends: float = Field(0.0, ge=0, allow_inf_nan=False, description="Box 1b: Qualified dividends")
    capital_gain_distributions: float = Field(
        0.0, ge=0, allow_inf_nan=False, description="Box 2a: Total capital gain distributions"
    )
    federal_withholding: float = Field(0.0, ge=0, allow_inf_nan=False, description="Box 4: Federal income tax withheld")


class Form1099B(ExtractionModel):
    description: str = Field("", max_length=300, description="Description of property")
    date_acquired: str = Field("", max_length=30)
    date_sold: str = Field("", max_length=30)
    proceeds: float = Field(0.0, ge=0, allow_inf_nan=False, description="Box 1d: Proceeds")
    cost_basis: float = Field(0.0, ge=0, allow_inf_nan=False, description="Box 1e: Cost or other basis")
    gain_loss: float = Field(0.0, allow_inf_nan=False, description="Calculated gain or loss")
    is_long_term: bool = Field(False, description="Held for more than one year")
    federal_withholding: float = Field(0.0, ge=0, allow_inf_nan=False, description="Box 4: Federal income tax withheld")


class Form1099R(ExtractionModel):
    payer_name: str = Field("", max_length=200)
    gross_distribution: float = Field(0.0, ge=0, allow_inf_nan=False, description="Box 1: Gross distribution")
    taxable_amount: float = Field(0.0, ge=0, allow_inf_nan=False, description="Box 2a: Taxable amount")
    federal_withholding: float = Field(0.0, ge=0, allow_inf_nan=False, description="Box 4: Federal income tax withheld")
    distribution_code: str = Field("", max_length=10, description="Box 7: Distribution code")


class Form1098E(ExtractionModel):
    lender_name: str = Field("", max_length=200)
    student_loan_interest: float = Field(
        0.0, ge=0, allow_inf_nan=False, description="Box 1: Student loan interest received by lender"
    )


class Consolidated1099Data(ExtractionModel):
    """Loss-minimizing aggregate schema for a brokerage statement."""

    payer_name: str = Field("", max_length=200)
    interest_income: float = Field(0.0, ge=0, allow_inf_nan=False)
    tax_exempt_interest: float = Field(0.0, ge=0, allow_inf_nan=False)
    ordinary_dividends: float = Field(0.0, ge=0, allow_inf_nan=False)
    qualified_dividends: float = Field(0.0, ge=0, allow_inf_nan=False)
    capital_gain_distributions: float = Field(0.0, ge=0, allow_inf_nan=False)
    short_term_proceeds: float = Field(0.0, ge=0, allow_inf_nan=False)
    short_term_cost_basis: float = Field(0.0, ge=0, allow_inf_nan=False)
    long_term_proceeds: float = Field(0.0, ge=0, allow_inf_nan=False)
    long_term_cost_basis: float = Field(0.0, ge=0, allow_inf_nan=False)
    undetermined_proceeds: float = Field(0.0, ge=0, allow_inf_nan=False)
    undetermined_cost_basis: float = Field(0.0, ge=0, allow_inf_nan=False)
    other_income: float = Field(0.0, ge=0, allow_inf_nan=False)
    federal_withholding: float = Field(0.0, ge=0, allow_inf_nan=False)


DOC_TYPE_SCHEMAS = {
    "w2": W2Data,
    "1099_nec": Form1099NEC,
    "1099_int": Form1099INT,
    "1099_div": Form1099DIV,
    "1099_b": Form1099B,
    "1099_r": Form1099R,
    "1098_e": Form1098E,
}


DOC_TYPE_NAMES = {
    "w2": "W-2 (Wage and Tax Statement)",
    "1099_nec": "1099-NEC (Nonemployee Compensation)",
    "1099_int": "1099-INT (Interest Income)",
    "1099_div": "1099-DIV (Dividends and Distributions)",
    "1099_b": "1099-B (Proceeds from Broker Transactions)",
    "1099_r": "1099-R (Retirement Distributions)",
    "1098_e": "1098-E (Student Loan Interest)",
    "consolidated_1099": "Consolidated 1099 (Multiple Forms)",
}
