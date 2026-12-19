"""Deterministic 2025 interview prompts. No model calls or inferred eligibility."""

import math
from dataclasses import dataclass
from typing import Literal

from ai_tax_prep.core.tax_profile import TaxProfile

Answer = Literal["no", "follow_up", "checked"]


@dataclass(frozen=True)
class Question:
    id: str
    title: str
    prompt: str
    reason: str
    guidance: str
    source: str
    answer: Answer | None
    section: Literal["adjustments", "itemized_deductions"] | None = None
    maximum: int | None = None


def savings_questions(profile: TaxProfile, agi: float | None = None) -> list[Question]:
    """Offer only missing inputs or unresolved checks. Never treat gross wages as MAGI."""
    person, income = profile.personal_info, profile.income
    if profile.tax_year != 2025 or not person.filing_status or not person.age:
        return []
    joint = person.filing_status == "married_filing_jointly"
    separate = person.filing_status == "married_filing_separately"
    working = income.total_wages() > 0 or income.total_self_employment() > 0
    children = [d for d in person.dependents if d.age < 17]
    questions = []

    def ask(key, title, prompt, reason, guidance, source, section=None, maximum=None):
        if section and getattr(getattr(profile, section), key) != 0:
            return  # The verified amount is already on the return.
        questions.append(
            Question(
                key,
                title,
                prompt,
                reason,
                guidance,
                f"https://www.irs.gov/pub/irs-prior/{source}--2025.pdf",
                profile.interview_state.savings_answers.get(key),
                section,
                maximum,
            )
        )

    if working and any(d.age <= 13 for d in person.dependents):
        ask(
            "care",
            "Dependent care",
            "Did you pay for care so you could work or look for work?",
            "You entered earned income and a dependent who may have been under 13 during 2025.",
            "Check care dates, provider records, both spouses’ earnings where relevant, and W-2 box 10 benefits. "
            "Only count care before age 13 unless another qualifying rule applies. Review Form 2441.",
            "i2441",
        )
    if children:
        ask(
            "child_credit",
            "Child tax credit",
            "Do you need to verify a child’s eligibility for the child tax credit?",
            f"You listed {len(children)} dependent(s) under 17. Age alone cannot establish eligibility.",
            "Check residency, support, relationship and identification requirements on Schedule 8812. "
            "An estimate may already include this credit. Do not add it a second time or enter SSNs here.",
            "i1040s8",
        )
    if income.total_self_employment() > 0:
        ask(
            "business_expenses",
            "Business expenses",
            "Are there business costs missing from your expense totals?",
            f"You reported a profit and ${sum(s.expenses for s in income.self_employment):,.2f} in expenses.",
            "Review receipts for ordinary and necessary business costs, including supplies and any business share "
            "of mixed-use expenses. Check Schedule C before updating your business records.",
            "i1040sc",
        )
        ask(
            "self_employment_health_insurance",
            "Self-employed health insurance",
            "Did you pay health premiums under a plan established for your business?",
            "You reported a net profit and no self-employed health insurance deduction.",
            "Use the deductible amount from Form 7206 or its worksheet. Check profit limits and exclude months "
            "you were eligible for a subsidized employer plan, including a spouse’s plan.",
            "i7206",
            "adjustments",
        )
    if person.age >= 65 and not separate:
        ask(
            "senior",
            "Senior deduction",
            "Do you still need to check the senior deduction on Schedule 1-A?",
            "Your age makes this 2025 deduction worth reviewing even if you take the standard deduction.",
            "Verify age, income, filing status and identification requirements. Check each spouse separately. "
            "Confirm whether your estimate already includes this deduction.",
            "f1040s1a",
        )
    if working:
        ask(
            "hsa_contributions",
            "Health savings account",
            "Did you contribute to an HSA outside pre-tax payroll for 2025?",
            "You reported earnings and no personal HSA deduction.",
            "Check eligible coverage months and Form 8889. Enter only the deductible personal amount. "
            "Exclude employer and pre-tax payroll contributions, including amounts in W-2 box 12 code W.",
            "i8889",
            "adjustments",
            10550 if joint else 9550 if person.age >= 55 else 8550,
        )
        ask(
            "ira_contributions",
            "Traditional IRA",
            "Did you make a traditional IRA contribution designated for 2025?",
            "You reported earnings and no traditional IRA contribution.",
            "Check Form 5498 and the IRA deduction worksheet. Check workplace coverage for both spouses, "
            "income limits and compensation. Preview only a verified deductible contribution. Exclude Roth IRA "
            "and 401(k) deposits.",
            "p590a",
            "adjustments",
            16000 if joint else 8000 if person.age >= 50 else 7000,
        )
    saver_limit = 79000 if joint else 59250 if person.filing_status == "head_of_household" else 39500
    if (
        person.age >= 18
        and (income.w2s or profile.adjustments.ira_contributions)
        and (agi is None or agi <= saver_limit)
    ):
        ask(
            "saver",
            "Saver’s credit",
            "Did you contribute to a retirement plan or IRA in 2025?",
            f"Your filing status has a 2025 income ceiling of ${saver_limit:,} for this credit."
            + (" Your estimated AGI is within that ceiling." if agi is not None else " Check AGI after calculating."),
            "Review W-2 box 12, IRA records and recent distributions on Form 8880. Check student and dependent "
            "status. Payroll contributions do not belong in the IRA deduction field.",
            "f8880",
        )
    if not separate and (agi is None or agi < (200000 if joint else 100000)):
        ask(
            "student_loan_interest",
            "Student loan interest",
            "Did you pay interest on a qualified student loan you were legally required to repay?",
            "No student loan interest is recorded. This deduction can apply without itemizing.",
            "Check Form 1098-E and lender statements. Enter qualifying interest paid, excluding principal. "
            "The deduction is capped at $2,500 and phases out with modified AGI. Check dependent status.",
            "p970",
            "adjustments",
        )
    if not separate and (agi is None or agi < (180000 if joint else 90000)):
        ask(
            "tuition",
            "Education credits",
            "Did you pay eligible tuition or fees for yourself, a spouse or a dependent?",
            "Your filing status allows an education credit review, including courses taken as an adult.",
            "Check Form 1098-T, scholarships, tax-free plan distributions and prior credits. Use Form 8863 "
            "to compare the American opportunity and lifetime learning credits for each student.",
            "i8863",
        )
    if working and not separate:
        ask(
            "pay",
            "Tips and overtime",
            "Did you receive tips or overtime that may qualify for a 2025 deduction?",
            "Your earnings could include amounts that are hard to identify from a single wage total.",
            "Check pay records and Schedule 1-A. Verify occupation and tip rules or the qualifying overtime "
            "premium. Do not subtract these payments from W-2 wages.",
            "f1040s1a",
        )
    if income.w2s:
        ask(
            "educator_expenses",
            "Educator expenses",
            "Did you pay for unreimbursed classroom supplies as an eligible K–12 educator?",
            "You entered W-2 income and no educator deduction.",
            "Check the 900-hour rule, receipts and reimbursements. Enter up to $300 per eligible educator. "
            "For a joint return, check each spouse’s costs separately.",
            "i1040gi",
            "adjustments",
            600 if joint else 300,
        )

    ask(
        "vehicle_interest",
        "Vehicle loan interest",
        "Did you finance a new personal vehicle in 2025 and pay interest that year?",
        "Schedule 1-A can apply even with the standard deduction.",
        "Verify the purchase date, loan, personal use, final assembly in the United States and income limits. "
        "Review the lender’s interest statement. Do not enter a VIN here.",
        "i1040gi",
    )
    if profile.use_itemized is False:
        ask(
            "deduction_choice",
            "Deduction method",
            "Do you have mortgage interest, property tax, gifts or medical costs to compare?",
            "Your profile is set to use the standard deduction even if itemizing would reduce tax.",
            "Select automatic comparison in Profile to review Schedule A amounts. Verify that you can choose "
            "your method, especially if married filing separately.",
            "i1040sca",
        )
    else:
        reason = (
            "You chose to itemize."
            if profile.use_itemized
            else "TaxSight can compare itemizing with the standard deduction using your verified expenses."
        )
        ask(
            "mortgage_interest",
            "Mortgage interest",
            "Did you pay eligible interest on a home mortgage?",
            reason,
            "Check Form 1098 and Schedule A loan limits. Enter only deductible interest, excluding principal, "
            "insurance and escrow deposits.",
            "i1040sca",
            "itemized_deductions",
        )
        tax_choice = (
            "general sales tax"
            if person.state_of_residence.upper() in {"TX", "FL", "WA", "NV", "AK", "SD", "WY", "TN", "NH"}
            else "income tax"
        )
        ask(
            "state_local_taxes",
            "State and local taxes",
            f"Did you pay property tax or {tax_choice} that you could itemize?",
            f"Your return lists {person.state_of_residence.upper()} and no Schedule A tax amount."
            + (
                " You reported mortgage interest, so check property taxes paid from escrow."
                if profile.itemized_deductions.mortgage_interest
                else ""
            )
            + (
                f" Your W-2s show ${income.total_state_withholding():,.2f} in state withholding."
                if income.total_state_withholding()
                else ""
            ),
            "Combine eligible property taxes with either state and local income taxes or general sales taxes. "
            "Count each payment once. Check W-2 box 17 and escrow disbursements. The combined field is approximate.",
            "i1040sca",
            "itemized_deductions",
        )
        ask(
            "charitable_cash",
            "Charitable gifts",
            "Did you make cash, card or check donations to qualifying charities?",
            reason,
            "Check receipts and acknowledgments. Enter eligible cash gifts only, less the value of any goods "
            "or services received. Verify contribution limits.",
            "i1040sca",
            "itemized_deductions",
        )
        ask(
            "medical_expenses",
            "Medical expenses",
            "Did you pay substantial unreimbursed medical or dental costs?",
            reason,
            "Enter eligible out-of-pocket costs before the 7.5% AGI threshold. Exclude reimbursed costs, "
            "tax-free HSA or FSA payments and premiums already deducted elsewhere.",
            "i1040sca",
            "itemized_deductions",
        )
    if profile.itemized_deductions.mortgage_interest:
        questions.sort(key=lambda q: q.id != "state_local_taxes")
    # Keep explicit follow-ups visible even after a first estimate narrows the income screen.
    if agi is not None and "follow_up" in profile.interview_state.savings_answers.values():
        offered = {q.id for q in questions}
        questions.extend(q for q in savings_questions(profile) if q.id not in offered and q.answer == "follow_up")
    return questions


def apply_savings_amount(profile: TaxProfile, key: str, amount: float) -> None:
    """Set one missing annual total, never increment an existing amount."""

    check = next((item for item in savings_questions(profile) if item.id == key), None)
    if not check or not check.section:
        raise ValueError("This item needs review or already has a saved amount.")
    if not math.isfinite(amount) or amount <= 0 or round(amount, 2) != amount:
        raise ValueError("Enter a positive annual amount with at most two decimal places.")
    if check.maximum and amount > check.maximum:
        raise ValueError(f"Check the maximum amount of ${check.maximum:,} for this question.")
    setattr(getattr(profile, check.section), key, amount)
    profile.interview_state.savings_answers.pop(key, None)
