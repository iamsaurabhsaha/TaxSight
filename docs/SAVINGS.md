# Tax savings review for 2025

The web and terminal interviews share the rules in `src/ai_tax_prep/tax/savings.py`.
A question is a prompt to check records. The software cannot establish eligibility from the
profile alone. Verify the applicable rules before relying on a result.

## How an answer affects a return

1. The review skips amount fields with a recorded nonzero value. Correct existing values in Profile.
2. No, checked and follow-up answers live in the local profile. They do not change tax amounts.
   Revisit answers after a household or coverage change. JSON exports include these answers.
3. A preview calculates two temporary profiles with the same engine. It adds no history rows.
   A comparison using different engines is rejected. External mode sends both sets of inputs
   to PolicyEngine after confirmation. Only local mode keeps all calculations on the device.
4. Confirmed amounts populate a missing field once. Recalculate after an edit. Individual savings
   estimates are not additive because deductions, taxable income and credits interact.
5. A current estimate can refine income screens. Modified AGI, student status, plan coverage,
   spouse-specific limits and employer contributions can change the answer. Missing a prompt
   does not rule out a tax benefit. A follow-up is not a credit on the return.

## IRS sources and scope

| Profile signal | Check | Handling |
| --- | --- | --- |
| Wages or business profit | [HSA](https://www.irs.gov/pub/irs-prior/i8889--2025.pdf) and [traditional IRA](https://www.irs.gov/pub/irs-prior/p590a--2025.pdf) | Preview verified deductible amounts only. Broad upper bounds cannot establish individual limits. |
| Wages | [Educator costs](https://www.irs.gov/pub/irs-prior/i1040gi--2025.pdf) | Preview verified costs, applying each educator’s limit separately. |
| Positive business profit | [Expenses](https://www.irs.gov/pub/irs-prior/i1040sc--2025.pdf) and [health premiums](https://www.irs.gov/pub/irs-prior/i7206--2025.pdf) | Check costs in Profile. Preview verified deductible premiums. |
| Education expenses | [Loan interest](https://www.irs.gov/pub/irs-prior/p970--2025.pdf) and [tuition credits](https://www.irs.gov/pub/irs-prior/i8863--2025.pdf) | Preview interest paid. Check credits separately. |
| Itemizing or automatic comparison | [Schedule A](https://www.irs.gov/pub/irs-prior/i1040sca--2025.pdf) | Preview mortgage interest, combined state and local taxes, medical expenses and cash gifts. State allocation is approximate. |
| Household and earnings | [Dependent care](https://www.irs.gov/pub/irs-prior/i2441--2025.pdf), [child tax credit](https://www.irs.gov/pub/irs-prior/i1040s8--2025.pdf), [retirement savings](https://www.irs.gov/pub/irs-prior/f8880--2025.pdf) | Review only. Check amounts the engine may have included already. |
| Age, earnings or a vehicle purchase | [Schedule 1-A](https://www.irs.gov/pub/irs-prior/f1040s1a--2025.pdf) | Check senior, tips, overtime and vehicle interest eligibility separately. |

The limited fallback uses the ordinary nonfarm method in [Schedule SE](https://www.irs.gov/pub/irs-prior/f1040sse--2025.pdf)
and the current-year federal loss limit in [Schedule D](https://www.irs.gov/pub/irs-prior/i1040sd--2025.pdf).
It does not model carryovers, special self-employment methods or state-specific loss rules.
See [supported scope](SUPPORTED_SCOPE.md) for other limitations.

## General questions about businesses

The general chat uses a short local reference for LLC questions. Sources include
[IRS Publication 334](https://www.irs.gov/publications/p334),
[IRS guidance on single-member LLCs](https://www.irs.gov/businesses/small-businesses-self-employed/single-member-limited-liability-companies),
[Schedule C loss limits](https://www.irs.gov/instructions/i1040sc) and
[26 USC § 195 on start-up expenditures](https://www.law.cornell.edu/uscode/text/26/195).
General answers cannot edit a return or apply an expense.
