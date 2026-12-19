# Changelog

## Unreleased

### Added

- Start screen that asks what you need first: prepare a return, complete a specific task, or ask a
  general tax question without opening a return
- General tax questions answered by a verified local Ollama model, with a built-in guide fallback and
  a sidebar showing the provider, model and connection status
- Returns open in a guided tax chat with live progress, pending questions and separate federal/state balances
- Personalized "Find tax savings" review with tax-impact previews, shared by the web UI and CLI
- `taxsight ui` stops with a clear message when its port is already taken (for example by an older copy)
  and warns at start-up when the data folder can't be opened
- Step-by-step install, launch, update and troubleshooting guide in the README

### Fixed

- "Prepare a tax return" and "Complete a specific task" failed with a bare 500 ("service isn't
  responding") when TaxSight was launched from an environment that allows reading and writing
  `~/.taxsight` but refuses `chmod`, such as sandboxed AI coding tools. Permission tightening is now
  best-effort.
- Storage problems now return an actionable message (HTTP 503), and the error screen distinguishes
  "service not running" from "service running but your data couldn't be opened"
- `pip install -e ".[policyengine]"` pulled newer `policyengine-core` and `spm-calculator` releases that
  can't load policyengine-us 1.786.5, so pip installs silently used the limited fallback. Both are now
  pinned to the tested versions, and CI checks the pip path.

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
