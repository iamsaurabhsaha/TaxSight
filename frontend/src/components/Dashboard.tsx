import { formatCurrency, formatDate, humanize } from "../lib/format";
import type { ReturnDetail, ViewName } from "../types";

interface DashboardProps {
  detail: ReturnDetail;
  onView: (view: ViewName) => void;
  onCalculate: () => Promise<void>;
  busy: boolean;
}

const VIEW_BY_CHECKLIST: Record<string, ViewName> = {
  privacy: "settings",
  profile: "profile",
  documents: "documents",
  review: "documents",
  estimate: "estimate",
};

export function Dashboard({ detail, onView, onCalculate, busy }: DashboardProps) {
  const result = detail.latest_estimate?.result;
  const refund = result?.total_refund_or_owed ?? 0;
  const firstName = detail.profile.personal_info.first_name;
  const reviewedDocuments = detail.documents.filter((document) => !document.needs_review).length;
  const usesLimitedFallback = result?.calculation_status === "limited_estimate" || result?.engine_used === "fallback";
  const estimateScopeLabel = usesLimitedFallback ? "Limited fallback estimate" : detail.scope.label;
  const payments = result
    ? result.federal_withholding
      + result.state_withholding
      + result.estimated_federal_payments
      + result.estimated_state_payments
    : 0;

  return (
    <div className="page-stack">
      <header className="page-header page-header--dashboard">
        <div>
          <p className="eyebrow">{detail.session.tax_year} return workspace</p>
          <h1>{firstName ? `Good to see you, ${firstName}.` : "Your return, at a glance."}</h1>
          <p>Keep moving one verified step at a time. TaxSight saves your progress locally.</p>
        </div>
        <span className={`scope-badge ${usesLimitedFallback || detail.scope.level === "limited_estimate" ? "scope-badge--caution" : ""}`}>
          {estimateScopeLabel}
        </span>
      </header>

      {result ? (
        <section className="result-hero" aria-labelledby="result-hero-title">
          <div>
            <p className="result-hero__label">Current combined estimate</p>
            <h2 id="result-hero-title">
              {refund >= 0 ? "Estimated refund" : "Estimated amount owed"}
            </h2>
            <p className={refund >= 0 ? "result-hero__amount" : "result-hero__amount result-hero__amount--owed"}>
              {formatCurrency(Math.abs(refund))}
            </p>
            <p className="result-hero__timestamp">Calculated {formatDate(detail.latest_estimate?.created_at)}</p>
          </div>
          <div className="result-equation" aria-label="How this estimate is formed">
            <div><span>Payments</span><strong>{formatCurrency(payments)}</strong></div>
            <span aria-hidden="true">−</span>
            <div><span>Estimated tax</span><strong>{formatCurrency(result.total_federal_tax + result.total_state_tax)}</strong></div>
            <span aria-hidden="true">=</span>
            <div><span>{refund >= 0 ? "Refund" : "Owed"}</span><strong>{formatCurrency(Math.abs(refund))}</strong></div>
          </div>
          <button className="button button--paper" type="button" onClick={() => onView("estimate")}>
            Review the full estimate <span aria-hidden="true">→</span>
          </button>
        </section>
      ) : (
        <section className="start-card">
          <div className="start-card__number" aria-hidden="true">{detail.readiness.ready_to_calculate ? "✓" : "→"}</div>
          <div>
            <p className="eyebrow">Next best step</p>
            <h2>{detail.readiness.ready_to_calculate ? "Your profile is ready for an estimate" : "Finish the highlighted items"}</h2>
            <p>
              {detail.readiness.ready_to_calculate
                ? "TaxSight will calculate locally by default and show every major step in the result."
                : detail.readiness.blockers[0] ?? "Review your information before calculating."}
            </p>
          </div>
          {detail.readiness.ready_to_calculate ? (
            <button className="button button--primary" type="button" disabled={busy} onClick={onCalculate}>
              {busy ? "Calculating…" : "Create estimate"}
            </button>
          ) : (
            <button className="button button--secondary" type="button" onClick={() => onView("profile")}>Continue profile</button>
          )}
        </section>
      )}

      <div className="dashboard-grid">
        <section className="panel checklist-panel" aria-labelledby="checklist-title">
          <div className="panel-heading">
            <div>
              <p className="eyebrow">Return checklist</p>
              <h2 id="checklist-title">What’s done and what’s next</h2>
            </div>
            <span>{detail.readiness.checklist.filter((item) => item.status === "complete").length}/5 complete</span>
          </div>
          <ol className="checklist">
            {detail.readiness.checklist.map((item, index) => (
              <li key={item.id}>
                <button type="button" onClick={() => onView(VIEW_BY_CHECKLIST[item.id] ?? "dashboard")}>
                  <span className={`checklist__marker checklist__marker--${item.status}`} aria-hidden="true">
                    {item.status === "complete" ? "✓" : index + 1}
                  </span>
                  <span className="checklist__copy">
                    <strong>{item.title}</strong>
                    <small>{item.detail}</small>
                  </span>
                  <span className={`status-label status-label--${item.status}`}>{item.status}</span>
                </button>
              </li>
            ))}
          </ol>
        </section>

        <div className="dashboard-side-stack">
          <section className="panel snapshot-panel" aria-labelledby="snapshot-title">
            <div className="panel-heading">
              <div>
                <p className="eyebrow">Profile snapshot</p>
                <h2 id="snapshot-title">What TaxSight knows</h2>
              </div>
              <button className="text-button" type="button" onClick={() => onView("profile")}>Edit</button>
            </div>
            <dl className="snapshot-list">
              <div><dt>Filing status</dt><dd>{humanize(detail.profile.personal_info.filing_status || "not added")}</dd></div>
              <div><dt>State</dt><dd>{detail.profile.personal_info.state_of_residence || "Not added"}</dd></div>
              <div><dt>W-2 wages</dt><dd>{formatCurrency(detail.profile.income.w2s.reduce((sum, item) => sum + item.wages, 0))}</dd></div>
              <div><dt>Dependents</dt><dd>{detail.profile.personal_info.dependents.length}</dd></div>
            </dl>
          </section>

          <section className="panel local-panel">
            <span className="local-panel__seal" aria-hidden="true">T</span>
            <div>
              <p className="eyebrow">Local by default</p>
              <h2>Your data has a home. It’s here.</h2>
              <p>No account or analytics. You decide if a calculation can use an external service.</p>
              <button className="text-button" type="button" onClick={() => onView("settings")}>See data controls</button>
            </div>
          </section>
        </div>
      </div>

      <section className="document-strip" aria-label="Document status">
        <div>
          <p className="eyebrow">Document inbox</p>
          <h2>{detail.documents.length ? `${reviewedDocuments} of ${detail.documents.length} documents reviewed` : "No documents added yet"}</h2>
          <p>{detail.documents.length ? "Only confirmed values should make it into your profile." : "Documents are optional if you enter figures manually."}</p>
        </div>
        <button className="button button--secondary" type="button" onClick={() => onView("documents")}>
          {detail.documents.length ? "Open inbox" : "Add documents"}
        </button>
      </section>
    </div>
  );
}
