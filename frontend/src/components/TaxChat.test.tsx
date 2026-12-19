import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ReturnDetail, SavingsQuestion } from "../types";
import { TaxChat } from "./TaxChat";

const loan: SavingsQuestion = {
  id: "student_loan_interest", title: "Student loan interest", prompt: "Did you pay student loan interest?",
  section: "adjustments", answer: null, reason: "No interest recorded.", guidance: "Check Form 1098-E.",
  source: "https://www.irs.gov/", maximum: null,
};
const care: SavingsQuestion = { ...loan, id: "care", title: "Dependent care", prompt: "Did you pay for care?", section: null };
function example(ready = true) {
  return {
    profile: {
      tax_year: 2025, personal_info: { age: 34, state_of_residence: "TX", filing_status: "single", dependents: [] },
      income: { w2s: [] },
    },
    savings: ready ? [care, loan] : [],
    readiness: { ready_to_calculate: ready, blockers: ready ? [] : ["Add at least one source of income."],
      pending_document_count: 0, checklist: [] },
  } as unknown as ReturnDetail;
}
function setup(detail = example()) {
  const onPreview = vi.fn().mockResolvedValue({
    baseline: { total_federal_tax: 500, total_state_tax: 0 },
    scenario: { total_federal_tax: 400, total_state_tax: 0, engine_used: "local", warnings: [] },
    difference: { total_tax_change: -100 },
  });
  const props = { detail, active: true, busy: false, mode: "local" as const, onAnswer: vi.fn(),
    onProfile: vi.fn(), onView: vi.fn(), onCalculate: vi.fn().mockResolvedValue(true), onPreview };
  const { rerender } = render(<TaxChat {...props} />);
  return { ...props, update: (next: ReturnDetail) => rerender(<TaxChat {...props} detail={next} />) };
}
const button = (name: string) => screen.getByRole("button", { name });
const click = (name: string) => fireEvent.click(button(name));
function type(text: string) {
  fireEvent.change(screen.getByRole("textbox"), { target: { value: text } });
}
function send(text: string) { type(text); click("Send message"); }

describe("Tax chat", () => {
  it("saves only a recognized filing status and advances with the refreshed return", async () => {
    const initial = example(false);
    initial.profile.personal_info.filing_status = "";
    const { onProfile, update } = setup(initial);
    send("maybe");
    expect(onProfile).not.toHaveBeenCalled();
    send("I'm single");
    await waitFor(() => expect(onProfile).toHaveBeenCalledWith(example(false).profile));
    update(example(false));
    expect(button("Enter a W-2")).toBeVisible();
  });

  it("stages a whole W-2, including explicit zeros, until confirmed", async () => {
    const { onProfile } = setup(example(false));
    click("Enter a W-2");
    send("8,00");
    expect(screen.getByText(/Enter a dollar amount/)).toBeVisible();
    send("$82,000.01");
    send("8900");
    send("tx");
    send("0");
    send("0");
    expect(onProfile).not.toHaveBeenCalled();
    click("Save W-2");
    await screen.findByText(/W-2 saved/);
    expect(onProfile.mock.calls[0][0].income.w2s).toMatchObject([
      { wages: 82000.01, federal_withholding: 8900, state: "TX", state_wages: 0, state_withholding: 0 },
    ]);
  });

  it("can cancel a draft without changing the return", () => {
    const { onProfile } = setup(example(false));
    click("Enter a W-2");
    send("72000");
    send("6500");
    click("No state entries");
    click("Cancel");
    expect(onProfile).not.toHaveBeenCalled();
    expect(button("Enter a W-2")).toBeVisible();
  });

  it("shows pending tasks, switches topic and requires verification before saving", async () => {
    const { onAnswer, onPreview } = setup();
    click("Pending 2 questions");
    click("Student loan interest");
    send("yes");
    send("$1,000");
    await screen.findByText("$100.00 less tax");
    expect(onPreview).toHaveBeenCalledWith({ savings_id: loan.id, savings_amount: 1000 });
    expect(button("Save to profile")).toBeDisabled();
    fireEvent.click(screen.getByRole("checkbox"));
    type("200");
    expect(button("Save to profile")).toBeDisabled();
    click("Send message");
    await waitFor(() => expect(onPreview).toHaveBeenCalledTimes(2));
    expect(onAnswer).not.toHaveBeenCalled();
    expect(button("Save to profile")).toBeDisabled();
    fireEvent.click(screen.getByRole("checkbox"));
    click("Save to profile");
    await waitFor(() => expect(onAnswer).toHaveBeenCalledWith(loan.id, "apply", 200));
  });

  it("invalidates a comparison when another editor updates the return", async () => {
    const { update } = setup();
    send("student loan");
    click("Yes");
    send("1000");
    await screen.findByText("$100.00 less tax");
    update(example(false));
    expect(screen.queryByRole("checkbox")).toBeNull();
    expect(button("Enter a W-2")).toBeVisible();
  });

  it("keeps review-only questions out of the calculation", async () => {
    const { onAnswer, onPreview } = setup();
    click("Yes");
    send("1000");
    expect(onPreview).not.toHaveBeenCalled();
    click("Review later");
    await waitFor(() => expect(onAnswer).toHaveBeenCalledWith(care.id, "follow_up", undefined));
  });

  it("keeps sensitive identifiers out of the transcript and answers status questions locally", () => {
    const { onAnswer, onProfile, onPreview, onCalculate } = setup();
    send("000-00-0000");
    send("what's pending?");
    const log = within(screen.getByRole("log"));
    expect(log.queryByText(/000-00-0000/)).toBeNull();
    expect(log.getByText(/2 optional savings questions/)).toBeVisible();
    for (const fn of [onAnswer, onProfile, onPreview, onCalculate]) expect(fn).not.toHaveBeenCalled();
  });

  it("prioritizes document review and opens the original review tools", () => {
    const item = example(false);
    item.readiness.pending_document_count = 1;
    const { onView } = setup(item);
    const log = within(screen.getByRole("log"));
    fireEvent.click(log.getByRole("button", { name: "Review documents" }));
    expect(onView).toHaveBeenCalledWith("documents");
  });
});
