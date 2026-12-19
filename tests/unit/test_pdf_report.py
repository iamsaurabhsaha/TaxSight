"""PDF export regression tests."""

from ai_tax_prep.export.pdf_report import generate_report


def test_report_handles_unicode_warnings_and_nested_output(tmp_path):
    output = tmp_path / "nested" / "estimate.pdf"
    result = {
        "tax_year": 2025,
        "filing_status": "single",
        "state": "NJ",
        "calculation_status": "limited_estimate",
        "engine_used": "test",
        "warnings": ["Here’s an unresolved item — review it ✅"],
        "federal_refund_or_owed": -100,
        "state_refund_or_owed": 25,
        "total_refund_or_owed": -75,
    }

    generated = generate_report(
        result,
        output,
        explanation="**Estimate:** Here’s the result — please review ✅",
    )

    assert generated == output
    assert output.exists()
    assert output.stat().st_size > 0
