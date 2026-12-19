import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { ReturnDetail, SavingsQuestion, TaxProfile } from "../types";
import { Profile } from "./Profile";
import { Savings } from "./Savings";
import { WhatIf } from "./WhatIf";

const question: SavingsQuestion = {
  id: "student_loan_interest", title: "Student loan interest", prompt: "Did you pay interest?",
  reason: "No interest recorded.", guidance: "Check your lender statement.",
  source: "https://www.irs.gov/pub/irs-prior/p970--2025.pdf", answer: null, maximum: null, section: "adjustments",
};

function setup(q = question) {
  const detail = { savings: [q], readiness: { ready_to_calculate: true } } as ReturnDetail;
  const onAnswer = vi.fn().mockResolvedValue(undefined);
  const baseline = { total_federal_tax: 3000, total_state_tax: 500, warnings: [], engine_used: "fallback" };
  const onPreview = vi.fn().mockResolvedValue({
    baseline, scenario: { ...baseline, total_federal_tax: 2880 }, difference: { total_tax_change: -120 },
  });
  render(<Savings detail={detail} onAnswer={onAnswer} onPreview={onPreview} busy={false}
    onProfile={vi.fn()} onDocuments={vi.fn()} onEstimate={vi.fn()} />);
  return { onAnswer, onPreview };
}

describe("Guided review", () => {
  it("requires verification and removes a previous preview when the input changes", async () => {
    const { onAnswer, onPreview } = setup();
    fireEvent.click(screen.getByText("Yes"));
    const input = screen.getByRole("spinbutton");
    fireEvent.change(input, {target: {value:"1000"}});
    fireEvent.click(screen.getByText("Preview tax impact"));
    expect(await screen.findByText("$120.00 less tax")).toBeVisible();
    expect(onPreview).toHaveBeenCalledWith({ savings_id: question.id, savings_amount: 1000 });
    expect(screen.getByText(/Save .* to profile/)).toBeDisabled();
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.change(input, {target: {value:"1200"}});
    expect(screen.queryByText("$120.00 less tax")).toBeNull();
    expect(onAnswer).not.toHaveBeenCalled();
    fireEvent.click(screen.getByText("Preview tax impact"));
    expect(await screen.findByText(/Save .* to profile/)).toBeDisabled();
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByText(/Save .* to profile/));
    expect(onAnswer).toHaveBeenCalledWith(question.id, "apply", 1200);
  });

  it("keeps unmodeled credits on the follow-up list", () => {
    const { onAnswer, onPreview } = setup({...question, id:"care", section:null});
    fireEvent.click(screen.getByText("Yes"));
    expect(screen.queryByRole("spinbutton")).toBeNull();
    fireEvent.click(screen.getByText("Add to follow-up list"));
    expect(onAnswer).toHaveBeenCalledWith("care","follow_up",undefined);
    expect(onPreview).not.toHaveBeenCalled();
  });

  it("sends an explicit zero to remove a contribution in a scenario", () => {
    const onRun = vi.fn().mockRejectedValue(new Error("offline"));
    render(<WhatIf busy={false} canCalculate onRun={onRun} />);
    fireEvent.change(screen.getByRole("spinbutton", {name:/IRA contribution/}), {target:{value:"0"}});
    fireEvent.click(screen.getByText("Compare scenario"));
    expect(onRun).toHaveBeenCalledWith({ira_contribution:0});
  });

  it("keeps all payers and exempt interest when editing an imported return", async () => {
    const profile = {
      tax_year: 2025, personal_info: {age:42, filing_status:"single", state_of_residence:"TX", dependents:[], first_name:"",last_name:""},
      adjustments: {hsa_contributions:0, ira_contributions:0, student_loan_interest:0, educator_expenses:0,
        self_employment_tax_deduction:0,self_employment_health_insurance:0,alimony_paid:0},
      itemized_deductions:{medical_expenses:0, state_local_taxes:0,mortgage_interest:0,charitable_cash:0,charitable_noncash:0,other_deductions:0},
      use_itemized:null,interview_state:{selected_income_types:[]},
      payments:{federal_withholding:0,state_withholding:0,other_federal_withholding:0,other_state_withholding:0,
        estimated_federal_payments:0,estimated_state_payments:0},
      income: {w2s:[],self_employment:[],capital_gains:[],retirement:[],rental:[],other_income:0,other_income_description:"",
        interest:[{payer_name:"Bank",amount:50,is_tax_exempt:false},{payer_name:"Bonds",amount:60,is_tax_exempt:true}],
        dividends:[{payer_name:"A",ordinary_dividends:10,qualified_dividends:2},{payer_name:"B",ordinary_dividends:21,qualified_dividends:3}]},
    } satisfies TaxProfile;
    const onSave=vi.fn();
    render(<Profile profile={profile} onSave={onSave} onDirty={vi.fn()} busy={false}/>);
    fireEvent.change(screen.getAllByLabelText("Interest amount")[0],{target:{value:"51"}});
    fireEvent.change(screen.getAllByLabelText(/Ordinary/)[0],{target:{value:"11"}});
    fireEvent.click(screen.getAllByText("Save profile")[0]);
    await waitFor(()=>expect(onSave).toHaveBeenCalledOnce());
    const next=onSave.mock.calls[0][0];
    expect(next.income.interest[1]).toEqual(profile.income.interest[1]);
    expect(next.income.dividends[1]).toEqual(profile.income.dividends[1]);
    expect(next.income.interest[0].amount).toBe(51);
    expect(next.income.dividends[0].ordinary_dividends).toBe(11);
  });
});
