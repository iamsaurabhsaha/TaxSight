import { useState } from "react";
import { pendingItems, summary } from "../lib/chat";
import { formatCurrency } from "../lib/format";
import type { ReturnDetail, ViewName } from "../types";
import { Icon } from "./Icon";

interface Props {
  detail: ReturnDetail;
  topic: string;
  busy: boolean;
  onView: (view: ViewName) => void;
  onCalculate: () => void;
  hasDraft: boolean;
  onTopic: (id: string) => void;
}

function balance(label: string, amount: number) {
  return `${label} ${amount < 0 ? "owed" : amount > 0 ? "refund" : "balance"} ${formatCurrency(Math.abs(amount), 2)}`;
}

export function ChatStatus({ detail, topic, busy, onView, onCalculate, hasDraft, onTopic }: Props) {
  const [expanded, setExpanded] = useState(false);
  const { readiness, profile, savings, latest_estimate } = detail;
  const person = profile.personal_info;
  const result = latest_estimate?.result;
  const pending = pendingItems(detail);
  const ready = readiness.ready_to_calculate;
  const review = readiness.pending_document_count;
  const open = savings.filter(item => !item.answer).length;
  const saved = savings.filter(item => item.answer === "follow_up").length;
  const steps = [
    { label: "Household", done: !!(person.age && person.filing_status && person.state_of_residence), view: "profile" },
    { label: "Income", done: readiness.checklist.some(item => item.id === "profile" && item.status === "complete"), view: "profile" },
    ...(review ? [{ label: "Documents", done: false, view: "documents" }] : []),
    { label: "Savings", done: ready && !open && !saved, view: "savings" },
    { label: "Estimate", done: !!result, view: "estimate" },
  ] as const;
  const current = review ? 2 : steps.findIndex(step => !step.done);
  const count = steps.filter(step => step.done).length;
  return <header className="chat-status">
    <div className="chat-title">
      <h1>Tax chat</h1><span>{profile.tax_year} return</span>
      <button className="button button--primary" disabled={busy || hasDraft}
        onClick={result ? () => onView("estimate") : ready ? onCalculate : () => onView("documents")}>
        {result ? "View estimate" : ready ? "Create estimate" : review ? "Review documents" : "Add documents"}
        <Icon name="arrow" size={16} />
      </button>
    </div>
    <section className="progress-panel" aria-label="Return progress">
      <div className="progress-track" aria-label={`${count} of ${steps.length} steps complete`}>
        {steps.map(({ label, done, view }, i) =>
          <button key={label} data-done={done} aria-current={i === current ? "step" : undefined}
            aria-label={label + (done ? ", complete" : ", pending")} disabled={busy}
            onClick={() => onView(view as ViewName)}>
            <span>{done ? <Icon name="check" size={14} /> : i + 1}</span>{label}
          </button>)}
      </div>
      <div className="status-row">
        <div><small>Now discussing</small><strong>{topic}</strong></div>
        <button className="show-tasks" aria-expanded={expanded} aria-controls="chat-tasks" onClick={() => setExpanded(!expanded)}>
          <span><small>Pending</small><strong>
            {review ? `${review} to review` : !ready ? `${readiness.blockers.length} required` :
              open ? `${open} question${open === 1 ? "" : "s"}${saved ? " · " + saved + " later" : ""}` :
              saved ? `${saved} for later` : !result ? "Estimate" : "All clear"}
          </strong></span>
          <Icon name="down" size={17} />
        </button>
      </div>
      {result && <button className="live-estimate" onClick={() => onView("estimate")}>
        <b>{result.calculation_status === "limited_estimate" || result.engine_used === "fallback" ? "Limited estimate" : "Estimate"}</b>
        <span>{balance("Federal", result.federal_refund_or_owed)}</span>
        <span>{balance(result.state, result.state_refund_or_owed)}</span>
      </button>}
      <div id="chat-tasks" className="chat-tasks" hidden={!expanded}>
        <strong>{summary(detail)}</strong>
        {pending.length > 0 ? <ul>{pending.map(item => <li key={item}>{item}</li>)}</ul> : <p>No outstanding items.</p>}
        {ready && (open + saved > 0) && <div className="topic-list">
          {savings.filter(q => !q.answer || q.answer === "follow_up").map(q =>
            <button key={q.id} disabled={busy || hasDraft} onClick={() => { setExpanded(false); onTopic(q.id); }}>
              {q.title}{q.answer ? " · later" : ""}
            </button>)}
        </div>}
        <button className="text-button" onClick={() => onView("dashboard")}>Open full overview →</button>
      </div>
    </section>
  </header>;
}
