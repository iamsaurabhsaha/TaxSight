export type CalculationMode = "local" | "external";
export type ViewName = "chat" | "dashboard" | "documents" | "profile" | "estimate" | "savings" | "whatif" | "settings";

export interface TaxSession {
  id: string;
  name: string;
  tax_year: number;
  status: string;
  current_step: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface W2Income {
  employer_name: string;
  employer_ein: string;
  wages: number;
  federal_withholding: number;
  ss_wages: number;
  ss_tax: number;
  medicare_wages: number;
  medicare_tax: number;
  state: string;
  state_wages: number;
  state_withholding: number;
}

export interface Dependent {
  name: string;
  relationship: string;
  age: number;
  ssn_last_four: string;
  months_lived_with_you: number;
}

export interface TaxProfile {
  personal_info: {
    first_name: string;
    last_name: string;
    age: number;
    filing_status: string;
    state_of_residence: string;
    dependents: Dependent[];
  };
  income: {
    w2s: W2Income[];
    self_employment: Array<{ business_name: string; gross_income: number; expenses: number }>;
    interest: Array<{ payer_name: string; amount: number; is_tax_exempt: boolean }>;
    dividends: Array<{ payer_name: string; ordinary_dividends: number; qualified_dividends: number }>;
    capital_gains: Array<Record<string, unknown>>;
    retirement: Array<Record<string, unknown>>;
    rental: Array<Record<string, unknown>>;
    other_income: number;
    other_income_description: string;
  };
  adjustments: {
    hsa_contributions: number;
    ira_contributions: number;
    student_loan_interest: number;
    educator_expenses: number;
    self_employment_tax_deduction: number;
    self_employment_health_insurance: number;
    alimony_paid: number;
  };
  itemized_deductions: {
    medical_expenses: number;
    state_local_taxes: number;
    mortgage_interest: number;
    charitable_cash: number;
    charitable_noncash: number;
    other_deductions: number;
  };
  use_itemized: boolean | null;
  payments: {
    federal_withholding: number;
    state_withholding: number;
    other_federal_withholding: number;
    other_state_withholding: number;
    estimated_federal_payments: number;
    estimated_state_payments: number;
  };
  interview_state: {
    selected_income_types: string[];
  };
  tax_year: number;
}

export interface DocumentField {
  kind: "money" | "boolean" | "text";
  name: string;
  label: string;
  description: string;
}

export interface TaxDocument {
  id: string;
  doc_type: string;
  doc_type_label: string;
  duplicate?: boolean;
  filename: string;
  original_filename: string;
  confidence: number | null;
  classification_confidence: number | null;
  needs_review: boolean;
  review_status: "pending" | "accepted" | "corrected" | "rejected";
  applied: boolean;
  errors: string[];
  tax_year: number | null;
  extracted_data: Record<string, string | number | boolean | null>;
  field_schema: DocumentField[];
  created_at: string | null;
}

export interface PrivacyInfo {
  storage: string;
  telemetry: boolean;
  llm_provider: string;
  llm_is_local: boolean;
  external_services_allowed: boolean;
  configured_calculation_mode: "local" | "api" | "disabled";
  external_calculation_available: boolean;
  calculation_status: "external_enabled" | "local_engine_ready" | "limited_fallback_available";
  max_document_size_mb: number;
  raw_document_retention: boolean;
}

export interface ChecklistItem {
  id: string;
  title: string;
  status: "complete" | "current" | "optional" | "blocked" | "ready";
  detail: string;
}

export interface ScopeInfo {
  level: "guided_estimate" | "limited_estimate";
  label: string;
  limited_items: string[];
  message: string;
}

export interface Readiness {
  ready_to_calculate: boolean;
  blockers: string[];
  pending_document_count: number;
  checklist: ChecklistItem[];
}

export interface EstimateResult {
  tax_year: number;
  filing_status: string;
  state: string;
  total_gross_income: number;
  agi: number;
  taxable_income: number;
  standard_deduction: number;
  itemizes: boolean;
  itemized_total: number;
  federal_income_tax: number;
  income_tax_before_credits: number;
  state_income_tax: number;
  federal_withholding: number;
  state_withholding: number;
  estimated_federal_payments: number;
  estimated_state_payments: number;
  total_federal_tax: number;
  total_state_tax: number;
  federal_refund_or_owed: number;
  state_refund_or_owed: number;
  total_refund_or_owed: number;
  effective_federal_rate: number;
  effective_state_rate: number;
  effective_total_rate: number;
  eitc: number;
  child_tax_credit: number;
  engine_used: string;
  calculation_status: "supported" | "estimate_only" | "limited_estimate";
  warnings: string[];
  calculation_mode?: CalculationMode;
  [key: string]: unknown;
}

export interface LatestEstimate {
  id: string;
  engine_used: string;
  created_at: string | null;
  result: EstimateResult;
}

export interface ReturnDetail {
  revision: string;
  savings: SavingsQuestion[];
  session: TaxSession;
  profile: TaxProfile;
  documents: TaxDocument[];
  latest_estimate: LatestEstimate | null;
  scope: ScopeInfo;
  readiness: Readiness;
}

export interface WhatIfResult {
  baseline: EstimateResult;
  scenario: EstimateResult;
  difference: {
    federal_tax_change: number;
    state_tax_change: number;
    total_tax_change: number;
    refund_change: number;
    agi_change: number;
  };
  changes_applied: Record<string, string | number | boolean>;
}

export const DOCUMENT_TYPES = [
  ["unclassified", "Detect automatically"],
  ["w2", "W-2 — wages"],
  ["1099_int", "1099-INT — interest"],
  ["1099_div", "1099-DIV — dividends"],
  ["1099_nec", "1099-NEC — contract work"],
  ["1099_b", "1099-B — investments"],
  ["1099_r", "1099-R — retirement"],
  ["1098_e", "1098-E — student loan interest"],
  ["consolidated_1099", "Consolidated 1099"],
] as const;

export type SavingsDecision = "no" | "follow_up" | "checked" | "apply" | "reopen";

export interface SavingsQuestion {
  id: string;
  title: string;
  prompt: string;
  reason: string;
  guidance: string;
  source: string;
  section: "adjustments" | "itemized_deductions" | null;
  maximum: number | null;
  answer: "no" | "follow_up" | "checked" | null;
}

export interface ModelInfo {
  local: boolean;
  model: string | null;
  provider: string;
  status: "ready" | "configured" | "missing_key" | "offline" | "missing";
}
export interface ChatTurn { question: string; answer: string }
export interface LocalAnswer { model: string; answer: string; business: boolean }
