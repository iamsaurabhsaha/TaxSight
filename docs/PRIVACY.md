# TaxSight privacy model

TaxSight is local-first, but “local-first” does not mean that every configuration is offline.
This document states the actual data boundary for version 0.2.

## Local storage

TaxSight stores the following in the configured SQLite database:

- return/session metadata;
- the tax profile and monetary values;
- interview messages;
- staged document fields and review decisions; and
- calculation inputs, results, warnings, and engine provenance.

The default database is `~/.taxsight/tax_prep.db`. On POSIX systems TaxSight creates its
directory with mode `0700` and the database with mode `0600`. Database values are not currently
encrypted by TaxSight itself, so device-level full-disk encryption remains important.

Raw OCR text and full source-document paths are not stored by default. They can be enabled with
`TAX_PREP_STORE_RAW_OCR_TEXT=true` and `TAX_PREP_STORE_DOCUMENT_PATHS=true`. The local UI uses
temporary document files for extraction and removes them after processing.

Deleting a return deletes its profile, documents, messages, and saved calculations from the active
database. SQLite and operating-system backups may retain older copies; TaxSight cannot erase an
external backup.

## External services

External data sharing is disabled by default. TaxSight refuses a cloud LLM, a remote Ollama URL,
or PolicyEngine API mode unless:

```text
TAX_PREP_ALLOW_EXTERNAL_SERVICES=true
```

When a cloud LLM is enabled, interview context, profile fields, or document content needed for the
requested extraction can be sent to that provider. API keys are passed with individual requests and
are not copied into process-global environment variables by TaxSight.

When PolicyEngine API mode is enabled, household structure, ages, filing status, state, dependents,
income, adjustments, and deduction inputs needed for calculation are sent to PolicyEngine.
PolicyEngine local mode keeps calculation inputs on the device.

TaxSight includes no analytics, advertising SDK, remote fonts, or telemetry. A future hosted edition
would require a separate privacy and security design; this document covers the local application.

## Data minimization

TaxSight does not need a Social Security number, taxpayer identification number, street address, or
date of birth to create an estimate. Document schemas intentionally omit taxpayer names and tax IDs.
Obvious SSN-like values are redacted from interview text before model context and persistence.

Do not use TaxSight as the only copy of source tax documents, and do not enter sensitive identifiers
into free-text fields.

