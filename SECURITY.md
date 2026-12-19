# Security policy

## Reporting a vulnerability

Please use GitHub's private security-advisory feature for this repository. Do not include real tax
documents, API keys, SSNs, or taxpayer data in a public issue. Include reproduction steps using
synthetic data wherever possible.

## Local UI boundary

The TaxSight graphical service binds only to a loopback address. Non-loopback host configuration is
rejected. The application does not intentionally expose an unauthenticated API to a LAN or the
internet. Production assets are served locally and use no third-party scripts, fonts, or analytics.

Treat changing that binding, placing TaxSight behind a public reverse proxy, or hosting it as a
multi-user service as a new security architecture—not a deployment toggle. A hosted service would
need authentication, tenant isolation, encrypted object storage, key management, rate limiting,
audit logging, backup/retention controls, incident response, and an independent security review.

## Safe development

- Use only synthetic fixtures and screenshots in the repository.
- Never commit `.env`, SQLite databases, uploaded forms, or generated `tax_report_*.pdf` files.
- Keep the Python and frontend lockfiles current and review dependency upgrades.
- Run backend, frontend, lint, packaging, and migration checks before release.
- Preserve explicit document review and external-service consent when adding new interfaces.

