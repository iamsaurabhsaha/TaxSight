import type { ReturnDetail, SavingsQuestion, W2Income, WhatIfResult } from "../types";
import { formatCurrency, humanize } from "./format";
import { FILING_STATUSES, STATES } from "./profile";

export const w2Fields = [
  ["wages", "What are your wages in box 1 of this W-2?"],
  ["federal_withholding", "How much federal income tax was withheld in box 2? Enter 0 if blank."],
  ["state", "Which state is in box 15? Enter the two-letter code, or choose “No state entries” if boxes 15–17 are blank."],
  ["state_wages", "What are your state wages in box 16? Enter 0 if blank."],
  ["state_withholding", "How much state income tax was withheld in box 17? Enter 0 if blank."],
] as const;

export type Draft =
  | { type: "w2"; data: W2Income; index: number }
  | { type: "saving"; id: string; step: "ask" | "yes"; preview?: WhatIfResult; amount?: number };

export interface Prompt {
  key: string;
  topic: string;
  text: string;
  choices: string[];
  hint?: string;
  question?: SavingsQuestion;
}

export function parseMoney(text: string) {
  const clean = text.trim().replace(/^\$\s*/, "");
  if (!/^(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d{1,2})?$/.test(clean)) return null;
  const value = Number(clean.replaceAll(",", ""));
  return Number.isSafeInteger(Math.round(value * 100)) ? value : null;
}

export function filingStatus(text: string) {
  const clean = text.toLowerCase().replace(/^(?:i am |i'm |i’m |i file |filing as )/, "").replace(/[.!]$/, "");
  return FILING_STATUSES.slice(1).find(([id, label]) => label.toLowerCase() === clean || id === clean);
}

export function stateCode(text: string) {
  const code = text.toUpperCase().replace(/^I LIVE IN /, "").replace(/[.!]$/, "");
  return code && STATES.includes(code) ? code : "";
}

export function pendingItems(detail: ReturnDetail) {
  const { readiness, savings, latest_estimate } = detail;
  const open = savings.filter(q => !q.answer).length;
  const later = savings.filter(q => q.answer === "follow_up");
  const items = [...readiness.blockers];
  if (open) items.push(`${open} optional savings question${open === 1 ? "" : "s"}`);
  if (later.length) items.push(`Saved for later · ${later.map(q => q.title).join(", ")}`);
  if (!latest_estimate) items.push("Create your estimate");
  return items;
}

export function summary(detail: ReturnDetail) {
  const person = detail.profile.personal_info;
  const facts = [
    person.filing_status && humanize(person.filing_status),
    person.age && `age ${person.age}`,
    person.state_of_residence,
    person.dependents.length ? `${person.dependents.length} dependent(s)` : "",
  ].filter(Boolean);
  const forms = detail.profile.income.w2s;
  if (forms.length) facts.push(`${formatCurrency(forms.reduce((sum, w) => sum + w.wages, 0), 2)} in W-2 wages`);
  return facts.join(" · ") || "No household details saved yet";
}

function w2Prompt(draft: Extract<Draft, {type: "w2"}>): Prompt {
  const { data, index } = draft;
  const field = w2Fields[index];
  const topic = "W-2 income";
  if (field) return {
    key: field[0], topic, text: field[1],
    choices: field[0] === "state" ? ["No state entries", "Cancel"] : ["Cancel"],
    hint: field[0] === "state" ? "Two-letter state code" : "Enter the amount in dollars",
  };
  const state = data.state
    ? `${data.state} wages ${formatCurrency(data.state_wages, 2)} · State withholding ${formatCurrency(data.state_withholding, 2)}`
    : "No state entries";
  return {
    key: "saveW2", topic,
    text: `Check this W-2 before saving.\nWages ${formatCurrency(data.wages, 2)} · Federal withholding ${formatCurrency(data.federal_withholding, 2)}\n${state}\nOnly save it if this form hasn’t already been included.`,
    choices: ["Save W-2", "Start over", "Cancel"],
  };
}

export function nextPrompt(detail: ReturnDetail, draft?: Draft): Prompt {
  const { profile, readiness, savings, latest_estimate } = detail;
  const person = profile.personal_info;
  if (draft?.type === "w2") return w2Prompt(draft);
  if (readiness.pending_document_count) return {
    key: "review", topic: "Document review", text: "I need you to verify the highlighted fields before using these documents. Ready to review them?",
    choices: ["Review documents", "What's pending?"],
  };
  if (!person.filing_status) return {
    key: "filing", topic: "Filing status",
    text: `Which filing status will you use for ${profile.tax_year}?`,
    choices: FILING_STATUSES.slice(1).map(([, label]) => label),
  };
  if (!person.age) return {
    key: "age", topic: "Your household",
    text: `How old were you at the end of ${profile.tax_year}? I only need your age in years.`,
    choices: ["Edit profile"], hint: "Enter your age in years",
  };
  if (!person.state_of_residence) return {
    key: "residence", topic: "State of residence",
    text: `Which state did you live in for all of ${profile.tax_year}? Enter its two-letter code, such as TX or NJ.`,
    choices: ["I moved states"], hint: "Two-letter state code",
  };
  if (!readiness.ready_to_calculate) {
    const income = readiness.blockers.includes("Add at least one source of income.");
    return income ? {
      key: "income", topic: "Income",
      text: "How would you like to add income? I can walk you through a W-2, or you can upload documents or enter other income in Profile.",
      choices: ["Enter a W-2", "Upload documents", "Other income", "Add dependents"],
    } : { key: "blocked", topic: "Profile review", text: readiness.blockers.join("\n"), choices: ["Edit profile", "Review documents"] };
  }
  const active = draft?.type === "saving" ? draft : undefined;
  const q = savings.find(item => item.id === active?.id) ?? savings.find(item => !item.answer);
  if (q) {
    const base = { topic: q.title, question: q };
    if (active?.id === q.id && active.step === "yes") {
      if (!q.section) return { ...base, key: "check",
        text: `${q.guidance}\nThis needs a separate check. I won’t add a credit or deduction from this answer.`,
        choices: ["Review later", "Already checked", "Edit profile", "Back"] };
      if (active.preview) return { ...base, key: "confirm",
        text: `Here’s the comparison for ${formatCurrency(active.amount, 2)} in ${q.title.toLowerCase()}. Confirm below to save it, or type a different amount.`,
        choices: ["Review later", "Back"] };
      return { ...base, key: "amount",
        text: `${q.guidance}\nWhat verified annual amount should I preview?${q.maximum ? " The maximum for this check is " + formatCurrency(q.maximum) + ". Your limit may be lower." : ""}`,
        choices: ["Review later", "Back"], hint: "Enter an amount to preview" };
    }
    return { ...base, key: "ask", text: q.prompt, choices: ["Yes", "No", "Review later", "Why this question?"] };
  }
  const later = savings.filter(item => item.answer === "follow_up");
  return {
    key: "done", topic: later.length ? "Follow-up" : "Tax estimate",
    text: [
      later.length ? `You saved these items for later — ${later.map(item => item.title).join(", ")}.` : "You’ve reviewed the current savings questions.",
      latest_estimate ? "You can review your estimate or compare a scenario." : "Ready to calculate your estimate?",
    ].join(" "),
    choices: [latest_estimate ? "View estimate" : "Create estimate", ...(later.length ? ["Continue review"] : []), "What-if"],
  };
}

// Only select questions the service offers for this particular profile.
const aliases: Record<string, RegExp> = {
  hsa_contributions: /\bhsa\b/i, ira_contributions: /\bira\b/i, student_loan_interest: /student loan/i,
  mortgage_interest: /mortgage/i, state_local_taxes: /property tax|escrow|\bsalt\b/i,
  care: /childcare|child care|daycare/i, tuition: /tuition/i, charitable_cash: /donat|charit/i,
  vehicle_interest: /car loan|vehicle loan/i, pay: /overtime|\btips\b/i,
};
export function findQuestion(text: string, questions: SavingsQuestion[]) {
  return questions.find(q => text.toLowerCase().includes(q.title.toLowerCase()) || aliases[q.id]?.test(text));
}
