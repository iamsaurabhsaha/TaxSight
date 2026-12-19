# Supported-return scope

TaxSight produces informational estimates. It does not prepare, sign, transmit, or e-file a return.
Version 0.2 supports tax year **2025 only**.

## Guided estimate scope

The strongest supported path is a US resident return with:

- a recognized filing status and state of residence;
- taxpayer age and dependent ages;
- W-2 wages and withholding;
- ordinary interest and dividends;
- estimated payments;
- common above-the-line adjustments collected by the application; and
- standard or common itemized deductions.

PolicyEngine local mode is the preferred calculation engine. Version 0.2 pins the exact
`policyengine-us` release used by the project. Results record the engine, policy version, application
version, input hash, tax year, status, and warnings.

## Estimate-only situations

TaxSight identifies these situations but does not represent every filing rule they require:

- married returns where spouse-specific ownership or allocation affects a rule;
- self-employment and combined W-2/self-employment Medicare tax;
- capital gains without a confirmed holding period or transaction-level details;
- retirement distributions requiring basis, Form 8606, or exception analysis;
- rental income, depreciation, passive-activity limits, and at-risk rules;
- miscellaneous income and unclassified itemized deductions;
- age, blindness, dependent-taxpayer, or spouse-itemization adjustments to the standard deduction;
- refundable-credit eligibility details; and
- the 2025 Schedule 1-A deductions for qualified tips, overtime, car-loan interest, and the enhanced
  senior deduction unless all required inputs are available to the selected PolicyEngine model.

The interface labels these results “estimate only” and carries unresolved warnings into the PDF.

## Unavailable or unsupported

TaxSight must not produce a precise refund/amount-owed result when:

- the tax year, filing status, state, or required age is missing or invalid;
- a staged document has not been explicitly reviewed;
- the calculation response is incomplete or malformed;
- the limited fallback does not support the selected state; or
- required details cannot be mapped safely to the calculation engine.

Foreign income, nonresident returns, multi-state allocation, alternative minimum tax details,
household-employment tax, agricultural income, cryptocurrency lot imports, estate/trust returns,
partnership or S-corporation K-1s, and direct e-filing are outside the current scope.

Every newly supported situation should include an authoritative fixture, boundary tests, source
citation, UI review state, and a documented policy-version upgrade.

