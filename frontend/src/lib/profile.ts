import type { W2Income } from "../types";

export const FILING_STATUSES = [
  ["", "Choose a filing status"],
  ["single", "Single"],
  ["married_filing_jointly", "Married filing jointly"],
  ["married_filing_separately", "Married filing separately"],
  ["head_of_household", "Head of household"],
  ["qualifying_surviving_spouse", "Qualifying surviving spouse"],
];

export const STATES = [
  "", "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA", "HI", "ID", "IL", "IN",
  "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ",
  "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA",
  "WA", "WV", "WI", "WY",
];

export const EMPTY_W2: W2Income = {
  employer_name: "",
  employer_ein: "",
  wages: 0,
  federal_withholding: 0,
  ss_wages: 0,
  ss_tax: 0,
  medicare_wages: 0,
  medicare_tax: 0,
  state: "",
  state_wages: 0,
  state_withholding: 0,
};
