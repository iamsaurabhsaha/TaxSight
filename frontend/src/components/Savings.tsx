import { useState } from "react";

import { formatCurrency, humanize } from "../lib/format";
import type { ReturnDetail, SavingsDecision, SavingsQuestion, WhatIfResult } from "../types";

interface Props {
  detail: ReturnDetail;
  busy: boolean;
  onAnswer: (id: string, answer: SavingsDecision, amount?: number) => Promise<void>;
  onPreview: (changes: Record<string, string | number>) => Promise<WhatIfResult>;
  onEstimate: () => void;
  onProfile: () => void;
  onDocuments: () => void;
}

const labels = { no: "No", checked: "Checked", follow_up: "Review later" };

export function Impact({ result }: { result: WhatIfResult }) {
  const change = Math.round(result.difference.total_tax_change * 100) / 100;
  const { baseline, scenario } = result;
  const total = (r: typeof baseline) => formatCurrency(r.total_federal_tax + r.total_state_tax, 2);
  return (
    <section className="impact" role="status">
      <p className="eyebrow">Estimated change · {humanize(scenario.engine_used)}</p>
      <h3>{change === 0 ? "No change in estimated tax" :
        formatCurrency(Math.abs(change), 2) + (change < 0 ? " less tax" : " more tax")}</h3>
      <p>Combined federal and state tax changes from {total(baseline)} to {total(scenario)}.</p>
      {change === 0 && <p>{!scenario.itemizes && ["mortgage_interest","charitable_cash","medical_expenses","state_local_taxes"].includes(String(result.changes_applied?.savings_id))
        ? "The estimate still uses the standard deduction. Additional eligible expenses may affect the comparison."
        : "Income limits, credits or other rules can reduce the benefit to zero."}</p>}
      <small>This comparison assumes the amount qualifies. Nothing has been saved.</small>
      <details><summary>Assumptions and limitations</summary>
        <ul>{scenario.warnings.map(w => <li key={w}>{w}</li>)}</ul>
      </details>
    </section>
  );
}

function QuestionCard({ question: q, busy, onAnswer, onPreview, onProfile }: {
  question: SavingsQuestion;
} & Pick<Props, "busy" | "onAnswer" | "onPreview" | "onProfile">) {
  const [yes, setYes] = useState(false);
  const [amount, setAmount] = useState("");
  const [preview, setPreview] = useState<WhatIfResult | null>(null);
  const [verified, setVerified] = useState(false);
  const answer = (decision: SavingsDecision) => void onAnswer(q.id, decision, decision === "apply" ? Number(amount) : undefined);
  const valid = Number(amount) > 0 && (!q.maximum || Number(amount) <= q.maximum);
  return (
    <section className="panel question-card" aria-labelledby="question-title">
      <p className="eyebrow">{q.title}</p>
      <h2 id="question-title">{q.prompt}</h2>
      <p>{q.reason}</p>
      <aside className="guidance">
        <strong>What to check</strong>
        <p>{q.guidance}</p>
        <a href={q.source} target="_blank" rel="noreferrer">2025 IRS guidance ↗</a>
      </aside>
      {!yes ? (
        <div className="button-row">
          <button className="button button--primary" disabled={busy} onClick={() => setYes(true)}>Yes</button>
          <button className="button button--secondary" disabled={busy} onClick={() => answer("no")}>No</button>
          <button className="button button--quiet" disabled={busy} onClick={() => answer("follow_up")}>Review later</button>
        </div>
      ) : q.section ? (
        <form onSubmit={async event => {
          event.preventDefault();
          if (!valid || busy || preview) return;
          try { setPreview(await onPreview({ savings_id: q.id, savings_amount: Number(amount) })); }
          catch { /* The shared alert describes the failure. */ }
        }}>
          <label className="field-label" htmlFor="annual-amount">Verified 2025 amount</label>
          <span className="money-input"><b>$</b><input id="annual-amount" type="number" step="0.01"
            autoFocus min="0.01" max={q.maximum ?? undefined} required placeholder="0.00" disabled={busy}
            value={amount} onChange={event => { setAmount(event.target.value); setPreview(null); setVerified(false); }} /></span>
          {q.maximum && <small>Maximum for this check is {formatCurrency(q.maximum)}. Your limit may be lower.</small>}
          {preview && <>
            <Impact result={preview} />
            <label className="consent-row"><input type="checkbox" checked={verified}
              onChange={event => setVerified(event.target.checked)} />
              I verified the amount and eligibility and haven’t included it elsewhere.</label>
          </>}
          <div className="button-row">
            {preview ? <button type="button" className="button button--primary" disabled={busy || !verified}
              onClick={() => answer("apply")}>Save {formatCurrency(Number(amount), 2)} to profile</button>
              : <button className="button button--primary" type="submit" disabled={!valid || busy}>{busy ? "Comparing…" : "Preview tax impact"}</button>}
            <button className="button button--secondary" type="button" disabled={busy} onClick={() => answer("follow_up")}>Review later</button>
            <button className="button button--quiet" type="button" disabled={busy} onClick={() => setYes(false)}>Back</button>
          </div>
        </form>
      ) : (
        <>
          <p>This item needs a separate eligibility check. Your answer won’t add a credit or change your tax amounts.</p>
          <div className="button-row">
            <button className="button button--primary" disabled={busy} onClick={() => answer("follow_up")}>Add to follow-up list</button>
            <button className="button button--secondary" disabled={busy} onClick={() => answer("checked")}>Already checked</button>
            {(q.id === "deduction_choice" || q.id === "business_expenses") && <button className="button button--quiet" disabled={busy} onClick={onProfile}>Edit profile</button>}
          </div>
        </>
      )}
    </section>
  );
}

export function Savings({ detail, busy, onAnswer, onPreview, onEstimate, onProfile, onDocuments }: Props) {
  const [selected, setSelected] = useState("");
  const questions = detail.savings;
  const pending = questions.filter(q => !q.answer);
  const flagged = questions.filter(q => q.answer === "follow_up");
  const current = questions.find(q => q.id === selected) ?? pending[0];
  const ready = detail.readiness.ready_to_calculate;
  const select = (id: string) => {
    setSelected(id);
    window.scrollTo({top:0,behavior:"instant"});
  };
  const save: Props["onAnswer"] = async (...args) => {
    try { await onAnswer(...args); setSelected(""); }
    catch { /* Keep the draft visible for retry. */ }
  };
  return (
    <div className="page-stack">
      <header className="page-header">
        <div><p className="eyebrow">2025 · Savings review</p>
          <h1>Find tax savings</h1>
          <p>Based on your return, these questions cover deductions and credits you may have missed.</p>
        </div>
        {ready && <button className="button button--secondary" disabled={busy} onClick={onEstimate}>Go to estimate →</button>}
      </header>
      {!ready ? <section className="panel question-card">
        <h2>Complete your return details first</h2>
        <ul>{detail.readiness.blockers.map(b => <li key={b}>{b}</li>)}</ul>
        <button className="button button--primary" onClick={detail.readiness.pending_document_count ? onDocuments : onProfile}>
          {detail.readiness.pending_document_count ? "Review documents" : "Edit profile"}</button>
      </section> :
      <div className="savings-layout">
        <div>
          {current ? <QuestionCard key={current.id + (current.answer ?? "")} question={current} busy={busy}
            onAnswer={save} onPreview={onPreview} onProfile={onProfile} /> :
            <section className="panel question-card">
              <p className="eyebrow">Review summary</p>
              <h2>{flagged.length ? "Your follow-up list" : "You’ve reviewed the current questions."}</h2>
              <p>Only amounts you explicitly saved are in your profile. Revisit answers if your circumstances change.</p>
              {flagged.map(q => <button key={q.id} className="review-link" onClick={() => select(q.id)}>{q.title} <span>Review →</span></button>)}
              <button className="button button--primary" disabled={busy} onClick={onEstimate}>Continue to estimate →</button>
            </section>}
        </div>
        <aside className="panel savings-list" aria-label="Savings questions">
          <p className="eyebrow">Personal checklist</p>
          <h2>{pending.length} left to answer</h2>
          <p>{flagged.length} saved for later · Amounts already entered are skipped.</p>
          {questions.map(q => <button className="review-link" key={q.id} disabled={busy}
            aria-current={current?.id === q.id ? "step" : undefined}
            onClick={() => select(q.id)}>
            {q.title}<span>{q.answer ? labels[q.answer] : current?.id === q.id ? "Now" : "→"}</span>
          </button>)}
        </aside>
      </div>}
    </div>
  );
}
