"""Deduction and credit finder — surfaces applicable deductions/credits using rules + LLM."""

from ai_tax_prep.core.tax_profile import TaxProfile
from ai_tax_prep.llm.client import LLMClient
from ai_tax_prep.tax.savings import savings_questions


def find_deductions_and_credits(profile: TaxProfile, pe_result: dict) -> list[dict]:
    """Report unresolved checks separately from amounts already in the calculation."""
    suggestions = [
        {
            "name": name,
            "type": "credit",
            "estimated_value": pe_result[key],
            "applies": True,
            "explanation": "Already included in this estimate. Verify eligibility before filing.",
        }
        for name, key in [("Child tax credit", "child_tax_credit"), ("Earned income tax credit", "eitc")]
        if pe_result.get(key, 0) > 0
    ]
    for check in savings_questions(profile, pe_result.get("agi")):
        if check.answer in {"no", "checked"}:
            continue
        suggestions.append(
            {
                "name": check.title,
                "type": "review",
                "follow_up": check.answer == "follow_up",
                "prompt": check.prompt,
                "source": check.source,
                "estimated_value": None,
                "applies": None,
                "explanation": f"{check.prompt} {check.guidance}",
            }
        )
    return suggestions


def explain_deductions_with_llm(
    suggestions: list[dict],
    profile: TaxProfile,
    llm: LLMClient | None = None,
) -> str:
    """Use LLM to generate a plain-English summary of deduction/credit findings."""
    if not llm:
        llm = LLMClient()

    applicable = [s for s in suggestions if s.get("applies") is True]
    possible = [s for s in suggestions if s.get("applies") is None]

    prompt = f"""Based on this taxpayer's profile, provide a brief, friendly summary of their
tax deduction and credit situation.

Filing status: {profile.personal_info.filing_status}
AGI estimate: approximate based on income provided

Already included in the estimate, eligibility unverified:
{chr(10).join(f"- {s['name']}: {s['explanation']}" for s in applicable) or "None identified yet"}

Worth investigating:
{chr(10).join(f"- {s['name']}: {s['explanation']}" for s in possible) or "None"}

Keep it concise (3-5 sentences). Focus on the biggest potential savings.
Remind them this is an estimate and to consult a tax professional for complex situations."""

    messages = [
        {"role": "system", "content": "You are a helpful tax assistant providing plain-English explanations."},
        {"role": "user", "content": prompt},
    ]

    return llm.chat(messages)
