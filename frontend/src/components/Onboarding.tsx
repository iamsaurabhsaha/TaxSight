import { useState } from "react";

import { Icon } from "./Icon";
import type { CalculationMode, PrivacyInfo } from "../types";

interface OnboardingProps {
  busy: boolean;
  onStart?: () => void;
  onResume?: () => void;
  existingSessionCount: number;
  privacy: PrivacyInfo;
  onBegin: (options: {
    name: string;
    taxYear: number;
    demo: boolean;
    mode: CalculationMode;
  }) => Promise<void>;
}

export function Onboarding({ onStart, onResume, busy, existingSessionCount, privacy, onBegin }: OnboardingProps) {
  const [name, setName] = useState("My 2025 return");
  const [mode, setMode] = useState<CalculationMode>(
    privacy.configured_calculation_mode === "api" ? "external" : "local",
  );
  const [externalConsent, setExternalConsent] = useState(false);

  const canContinue = name.trim().length > 0 && (mode === "local" || externalConsent);

  return (
    <main className="onboarding-shell">
      <section className="onboarding-story" aria-labelledby="welcome-title">
        <a className="brand-lockup brand-lockup--light" href="#welcome-title" aria-label="TaxSight home">
          <span className="brand-mark" aria-hidden="true">T</span>
          <span>TaxSight</span>
        </a>
        <div className="onboarding-story__content">
          <p className="eyebrow eyebrow--light">Federal and state · Tax year 2025</p>
          <h1 id="welcome-title">Let’s talk through your taxes.</h1>
          <p>
            Answer one question at a time in Tax chat. You’ll see which details are missing, check for savings and preview your estimate.
          </p>
          <div className="privacy-promise">
            <span className="privacy-promise__symbol" aria-hidden="true">●</span>
            <div>
              <strong>No account. No telemetry.</strong>
              <span>Calculations and document processing stay local unless you authorize external services.</span>
            </div>
          </div>
        </div>
        <p className="onboarding-story__note">TaxSight estimates taxes for planning. It doesn’t file returns.</p>
      </section>

      <section className="onboarding-form" aria-label="Set up TaxSight">
        <div className="onboarding-form__inner">
          {onStart && <button className="text-button" type="button" onClick={onStart} disabled={busy}>← Change topic</button>}
          {onResume && <button className="text-button" type="button" onClick={onResume} disabled={busy}>← Open an existing return</button>}
          <div className="setup-intro"><span className="chat-avatar"><Icon name="savings" /></span>
            <h2>Start a 2025 tax chat</h2></div>
          <p className="section-intro">
            Choose where to calculate. You can change this later in Privacy &amp; data.
          </p>

          <fieldset className="choice-grid">
            <legend className="sr-only">Calculation privacy</legend>
            <label className={`choice-card ${mode === "local" ? "choice-card--selected" : ""}`}>
              <input
                type="radio"
                name="calculation-mode"
                value="local"
                checked={mode === "local"}
                disabled={privacy.configured_calculation_mode === "api"}
                onChange={() => setMode("local")}
              />
              <span className="choice-card__topline">
                <strong>Stay on this device</strong>
                <span className="badge badge--recommended">Recommended</span>
              </span>
              <span>Use the local calculation engine when available. Nothing is sent to PolicyEngine.</span>
              {privacy.calculation_status === "limited_fallback_available" && (
                <span className="choice-card__availability">Local PolicyEngine unavailable · limited fallback available</span>
              )}
            </label>

            <label className={`choice-card ${mode === "external" ? "choice-card--selected" : ""}`}>
              <input
                type="radio"
                name="calculation-mode"
                value="external"
                checked={mode === "external"}
                disabled={!privacy.external_calculation_available}
                onChange={() => setMode("external")}
              />
              <span className="choice-card__topline"><strong>Use external calculation</strong></span>
              <span>Send calculation inputs to the configured PolicyEngine service when you request an estimate.</span>
              {!privacy.external_calculation_available && (
                <span className="choice-card__availability">Not enabled in this installation</span>
              )}
            </label>
          </fieldset>

          {mode === "external" && (
            <label className="consent-row">
              <input
                type="checkbox"
                checked={externalConsent}
                onChange={(event) => setExternalConsent(event.target.checked)}
              />
              <span>I understand that tax calculation inputs will leave this device.</span>
            </label>
          )}

          <div className="scope-note">
            <span className="scope-note__icon" aria-hidden="true">i</span>
            <div>
              <strong>Current scope</strong>
              <p>
                Best for a guided estimate using W-2 wages, interest, dividends, household details, and common
                deductions. Complex income receives a visible limited-estimate warning.
              </p>
            </div>
          </div>

          <label className="field-label" htmlFor="return-name">Return name</label>
          <input
            id="return-name"
            className="text-input"
            value={name}
            maxLength={80}
            onChange={(event) => setName(event.target.value)}
            autoComplete="off"
          />
          <p className="field-help">Use a label you’ll recognize. Avoid SSNs or other sensitive identifiers.</p>

          <div className="onboarding-actions">
            <button
              className="button button--primary button--wide"
              type="button"
              disabled={!canContinue || busy}
              onClick={() => onBegin({ name: name.trim(), taxYear: 2025, demo: false, mode })}
            >
              {busy ? "Creating your workspace…" : "Create return and start chat"}
            </button>
            <button
              className="button button--quiet button--wide"
              type="button"
              disabled={!canContinue || busy}
              onClick={() => onBegin({
                name: `TaxSight demo${existingSessionCount ? ` ${existingSessionCount + 1}` : ""}`,
                taxYear: 2025,
                demo: true,
                mode,
              })}
            >
              Explore with synthetic demo data
            </button>
          </div>
          <p className="onboarding-assurance">The demo uses fictional figures. Estimates are for planning only.</p>
        </div>
      </section>
    </main>
  );
}
