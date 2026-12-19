import { useState } from "react";

import { formatCurrency, formatSignedCurrency } from "../lib/format";
import type { WhatIfResult } from "../types";

interface WhatIfProps {
  busy: boolean;
  canCalculate: boolean;
  onRun: (changes: Record<string, number>) => Promise<WhatIfResult>;
}

export function WhatIf({ busy, canCalculate, onRun }: WhatIfProps) {
  const [ira, setIra] = useState(0);
  const [hsa, setHsa] = useState(0);
  const [income, setIncome] = useState(0);
  const [donation, setDonation] = useState(0);
  const [comparison, setComparison] = useState<WhatIfResult | null>(null);

  const runScenario = async () => {
    const changes = Object.fromEntries(
      Object.entries({
        ira_contribution: ira,
        hsa_contribution: hsa,
        additional_income: income,
        charitable_donation: donation,
      }).filter(([, value]) => value !== 0),
    );
    if (Object.keys(changes).length === 0) return;
    try {
      setComparison(await onRun(changes));
    } catch {
      // The app-level alert already contains the actionable server message.
    }
  };

  return (
    <div className="page-stack">
      <header className="page-header">
        <div>
          <p className="eyebrow">What-if lab</p>
          <h1>Explore a change without changing your return.</h1>
          <p>Scenarios use a temporary copy of your profile. Your saved figures stay untouched.</p>
        </div>
        <span className="badge badge--neutral">Planning only</span>
      </header>

      <div className="whatif-layout">
        <section className="panel scenario-builder" aria-labelledby="scenario-title">
          <div className="panel-heading">
            <div><p className="eyebrow">Scenario inputs</p><h2 id="scenario-title">What would you like to test?</h2></div>
          </div>
          <div className="scenario-fields">
            <label>
              <span>IRA contribution</span>
              <small>Replace the saved IRA contribution</small>
              <span className="money-input"><b>$</b><input type="number" min="0" step="100" value={ira} onChange={(event) => setIra(Number(event.target.value))} /></span>
            </label>
            <label>
              <span>HSA contribution</span>
              <small>Replace the saved HSA contribution</small>
              <span className="money-input"><b>$</b><input type="number" min="0" step="100" value={hsa} onChange={(event) => setHsa(Number(event.target.value))} /></span>
            </label>
            <label>
              <span>Additional income</span>
              <small>Add temporary income</small>
              <span className="money-input"><b>$</b><input type="number" step="100" value={income} onChange={(event) => setIncome(Number(event.target.value))} /></span>
            </label>
            <label>
              <span>Charitable donation</span>
              <small>Add to cash donations</small>
              <span className="money-input"><b>$</b><input type="number" min="0" step="100" value={donation} onChange={(event) => setDonation(Number(event.target.value))} /></span>
            </label>
          </div>
          {!canCalculate && <p className="inline-alert">Complete the return blockers before running a scenario.</p>}
          <button
            className="button button--primary button--wide"
            type="button"
            disabled={!canCalculate || busy || [ira, hsa, income, donation].every((value) => value === 0)}
            onClick={runScenario}
          >
            {busy ? "Comparing…" : "Compare scenario"}
          </button>
        </section>

        <section className="panel scenario-result" aria-live="polite" aria-labelledby="scenario-result-title">
          <div className="panel-heading">
            <div><p className="eyebrow">Impact preview</p><h2 id="scenario-result-title">Baseline vs. scenario</h2></div>
          </div>
          {comparison ? (
            <>
              <div className="comparison-hero">
                <span>Estimated refund / owed change</span>
                <strong className={comparison.difference.refund_change >= 0 ? "positive" : "negative"}>
                  {formatSignedCurrency(comparison.difference.refund_change)}
                </strong>
                <small>Positive means a larger refund or less owed.</small>
              </div>
              <div className="comparison-table" role="table" aria-label="Scenario comparison">
                <div role="row"><span role="columnheader">Measure</span><span role="columnheader">Current</span><span role="columnheader">Scenario</span></div>
                <div role="row"><span role="rowheader">AGI</span><span>{formatCurrency(comparison.baseline.agi)}</span><span>{formatCurrency(comparison.scenario.agi)}</span></div>
                <div role="row"><span role="rowheader">Federal tax</span><span>{formatCurrency(comparison.baseline.total_federal_tax)}</span><span>{formatCurrency(comparison.scenario.total_federal_tax)}</span></div>
                <div role="row"><span role="rowheader">Refund / owed</span><span>{formatCurrency(comparison.baseline.total_refund_or_owed)}</span><span>{formatCurrency(comparison.scenario.total_refund_or_owed)}</span></div>
              </div>
              <div className="scenario-disclaimer">
                <strong>Keep this in context.</strong>
                <p>This is an estimate of a hypothetical change—not a recommendation or an eligibility, deductibility, or contribution-limit check.</p>
              </div>
            </>
          ) : (
            <div className="empty-state empty-state--compact">
              <span aria-hidden="true">↔</span>
              <h3>Your comparison will appear here</h3>
              <p>Choose one or more changes and TaxSight will show only the estimated difference.</p>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
