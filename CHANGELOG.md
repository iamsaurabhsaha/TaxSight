# Changelog

## 0.2.0

### Added

- Local responsive web interface and `taxsight ui` launcher
- Staged document accept/correct/reject workflow and duplicate detection
- Exact local PolicyEngine dependency pin and calculation provenance
- Supported-scope assessment and fail-closed limited fallback
- Alembic database migrations, Python/frontend lockfiles, and CI release checks
- Local privacy controls, host/origin protections, and security documentation

### Corrected

- Filing status and multi-income interview persistence
- PolicyEngine mapping for other income, adjustments, deductions, itemization, and credits
- 2025 standard deductions, filing-status tax thresholds, SALT limits, self-employment tax, and
  student-loan-interest phaseouts in the limited fallback
- W-2 and non-W-2 withholding reconciliation
- Document confidence, scanned-PDF OCR handoff, taxable/tax-exempt interest, and consolidated 1099 mapping
- What-if history pollution, PDF refund/owed wording, Unicode rendering, and nested output paths

### Security and privacy

- External services require explicit consent and are disabled by default
- Raw OCR text, source paths, and browser-uploaded file bytes are not retained by default
- Interview PII patterns are redacted before persistence/model context
- API keys are scoped to individual LLM requests
- Generated tax PDFs are ignored; the previously tracked synthetic report was removed
