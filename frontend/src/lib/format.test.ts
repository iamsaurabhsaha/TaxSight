import { describe, expect, it } from "vitest";

import { formatCurrency, formatSignedCurrency, humanize } from "./format";

describe("format helpers", () => {
  it("formats money without implying cents by default", () => {
    expect(formatCurrency(1234.56)).toBe("$1,235");
  });

  it("makes scenario changes visually explicit", () => {
    expect(formatSignedCurrency(250)).toBe("+$250");
    expect(formatSignedCurrency(-250)).toBe("−$250");
  });

  it("turns engine labels into readable text", () => {
    expect(humanize("married_filing_jointly")).toBe("Married Filing Jointly");
    expect(humanize("policyengine_local")).toBe("PolicyEngine Local");
    expect(humanize("policyengine_api")).toBe("PolicyEngine API");
  });
});
