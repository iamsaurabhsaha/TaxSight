import { api } from "../api";
import { Balances } from "./Balances";
import { formatCurrency, formatDate, formatPercent, humanize } from "../lib/format";
import type { CalculationMode, LatestEstimate, Readiness, ScopeInfo } from "../types";

interface EstimateProps {
  sessionId: string;
  onSavings: () => void;
  followUp: string[];
  estimate: LatestEstimate | null;
  readiness: Readiness;
  scope: ScopeInfo;
  mode: CalculationMode;
  busy: boolean;
  onCalculate: () => Promise<void>;
  onGoToProfile: () => void;
  onGoToDocuments: () => void;
}

function BreakdownRow({ label, value, emphasis = false }: { label: string; value: number; emphasis?: boolean }) {
  return (
    <div className={emphasis ? "breakdown-row breakdown-row--emphasis" : "breakdown-row"}>
      <span>{label}</span>
      <strong>{formatCurrency(value, 2)}</strong>
    </div>
  );
}

export function Estimate({
  estimate, sessionId, onSavings, followUp,
  readiness,
  scope,
  mode,
  busy,
  onCalculate,
  onGoToProfile,
  onGoToDocuments,
}: EstimateProps) {
  const result = estimate?.result;
  const amount = result?.total_refund_or_owed ?? 0;

  if (!result) {
    return (
      <div className="page-stack">
        <header className="page-header">
          <div>
            <p className="eyebrow">Tax estimate</p>
            <h1>See how the pieces add up.</h1>
            <p>TaxSight shows the path from income to tax to payments—plus every warning you should review.</p>
          </div>
        </header>
        <section className="panel estimate-empty">
          <span className="estimate-empty__symbol" aria-hidden="true">Σ</span>
          <h2>{readiness.ready_to_calculate ? "Ready when you are" : "A few details still need attention"}</h2>
          <p>
            {readiness.ready_to_calculate
              ? `This estimate will run in ${mode === "local" ? "device-only" : "external"} mode.`
              : "Complete the blockers below before TaxSight creates a number."}
          </p>
          {readiness.blockers.length > 0 && (
            <ul className="blocker-list">
              {readiness.blockers.map((blocker) => <li key={blocker}>{blocker}</li>)}
            </ul>
          )}
          <div className="button-row">
            {readiness.ready_to_calculate ? (
              <button className="button button--primary" type="button" disabled={busy} onClick={onCalculate}>
                {busy ? "Calculating…" : "Create estimate"}
              </button>
            ) : (
              <>
                <button className="button button--primary" type="button" onClick={onGoToProfile}>Review profile</button>
                {readiness.pending_document_count > 0 && (
                  <button className="button button--secondary" type="button" onClick={onGoToDocuments}>Review documents</button>
                )}
              </>
            )}
          </div>
        </section>
      </div>
    );
  }

  const payments = result.federal_withholding + result.state_withholding + result.estimated_federal_payments + result.estimated_state_payments;
  const totalTax = result.total_federal_tax + result.total_state_tax;
  const maxBar = Math.max(result.total_gross_income, payments, totalTax, 1);
  const usesLimitedFallback = result.calculation_status === "limited_estimate" || result.engine_used === "fallback";
  const estimateScopeLabel = usesLimitedFallback ? "Limited fallback estimate" : scope.label;

  return (
    <div className="page-stack">
      <header className="page-header">
        <div>
          <p className="eyebrow">{result.tax_year} tax estimate</p>
          <h1>Your estimate, with the work shown.</h1>
          <p>Calculated {formatDate(estimate.created_at)} · {humanize(result.engine_used)}</p>
        </div>
        <div className="button-row">
        <a className="button button--primary" href={api.reportUrl(sessionId, estimate.id)} download>Download PDF</a>
        <button className="button button--secondary" type="button" disabled={busy} onClick={onCalculate}>
          {busy ? "Recalculating…" : "Recalculate"}
        </button></div>
      </header>

      <section className={`estimate-hero ${amount < 0 ? "estimate-hero--owed" : ""}`}>
        <p>{amount >= 0 ? "Net positive balance" : "Net negative balance"}</p>
        <h2>{formatCurrency(Math.abs(amount), 2)}</h2>
        <div className="estimate-hero__meta">
          <span>{humanize(result.filing_status)}</span>
          <span>{result.state}</span>
          <span>{estimateScopeLabel}</span>
          <span>{result.calculation_mode === "external" ? "External calculation" : "Local calculation"}</span>
        </div>
        <strong className="estimate-watermark">ESTIMATE · NOT FOR FILING</strong>
      </section>

      <Balances result={result} />
      <section className="savings-callout">
        <div><h2>{followUp.length ? "Saved for follow-up" : "Did you miss a deduction?"}</h2>
        <p>{followUp.length ? followUp.join(" · ") : "Check for savings based on your current return."}</p></div>
        <button className="button button--secondary" onClick={onSavings}>Review savings →</button>
      </section>
      <div className="estimate-layout">
        <section className="panel breakdown-panel" aria-labelledby="breakdown-title">
          <div className="panel-heading">
            <div><p className="eyebrow">Calculation path</p><h2 id="breakdown-title">Income, tax and payments</h2></div>
          </div>
          <div className="breakdown-group">
            <h3>1. Income</h3>
            <BreakdownRow label="Gross income" value={result.total_gross_income} />
            <BreakdownRow label="Adjusted gross income" value={result.agi} emphasis />
          </div>
          <div className="breakdown-group">
            <h3>2. Deductions and taxable income</h3>
            <BreakdownRow
              label={result.itemizes ? "Itemized deductions" : "Standard deduction"}
              value={result.itemizes ? result.itemized_total : result.standard_deduction}
            />
            <BreakdownRow label="Taxable income" value={result.taxable_income} emphasis />
          </div>
          <div className="breakdown-group">
            <h3>3. Estimated taxes</h3>
            <BreakdownRow label="Federal tax" value={result.total_federal_tax} />
            <BreakdownRow label="State tax" value={result.total_state_tax} />
            <BreakdownRow label="Total estimated tax" value={totalTax} emphasis />
          </div>
          <div className="breakdown-group">
            <h3>4. Payments</h3>
            <BreakdownRow label="Federal withholding and payments" value={result.federal_withholding + result.estimated_federal_payments} />
            <BreakdownRow label="State withholding and payments" value={result.state_withholding + result.estimated_state_payments} />
            <BreakdownRow label="Total payments" value={payments} emphasis />
          </div>
          <div className="breakdown-total">
            <span>{amount >= 0 ? "Net positive balance" : "Net negative balance"}</span>
            <strong>{formatCurrency(Math.abs(amount), 2)}</strong>
          </div>
        </section>

        <div className="estimate-side-stack">
          <section className="panel rate-panel" aria-labelledby="rate-title">
            <p className="eyebrow">Effective rates</p>
            <h2 id="rate-title">How much of your income</h2>
            <div className="rate-display">
              <strong>{formatPercent(result.effective_total_rate)}</strong>
              <span>combined effective rate</span>
            </div>
            <div className="rate-bars" aria-label="Income, payments, and estimated tax comparison">
              {[
                ["Gross income", result.total_gross_income],
                ["Payments", payments],
                ["Estimated tax", totalTax],
              ].map(([label, rawValue]) => {
                const value = Number(rawValue);
                return (
                  <div key={String(label)}>
                    <span>{label}</span>
                    <div><i style={{ width: `${Math.max(3, (value / maxBar) * 100)}%` }} /></div>
                    <strong>{formatCurrency(value, 2)}</strong>
                  </div>
                );
              })}
            </div>
          </section>

          <section className={`panel scope-panel ${usesLimitedFallback || scope.level === "limited_estimate" ? "scope-panel--caution" : ""}`}>
            <p className="eyebrow">Scope check</p>
            <h2>{estimateScopeLabel}</h2>
            <p>
              {usesLimitedFallback
                ? "The full local calculation engine was unavailable, so this result uses TaxSight’s simplified fallback and needs independent review."
                : scope.message}
            </p>
            {scope.limited_items.length > 0 && <p><strong>Review:</strong> {scope.limited_items.join(", ")}</p>}
          </section>
        </div>
      </div>

      <section className="panel warning-panel" aria-labelledby="warnings-title">
        <div className="panel-heading">
          <div><p className="eyebrow">Before you rely on this</p><h2 id="warnings-title">Warnings and assumptions</h2></div>
          <span className="badge badge--attention">
            {result.warnings.length} {result.warnings.length === 1 ? "note" : "notes"}
          </span>
        </div>
        <ul>
          {result.warnings.map((warning) => <li key={warning}><span aria-hidden="true">!</span><p>{warning}</p></li>)}
        </ul>
      </section>
    </div>
  );
}
