import { useState } from "react";

import { formatDate } from "../lib/format";
import type { CalculationMode, PrivacyInfo, ReturnDetail } from "../types";

interface PrivacySettingsProps {
  detail: ReturnDetail;
  privacy: PrivacyInfo;
  mode: CalculationMode;
  busy: boolean;
  onModeChange: (mode: CalculationMode) => void;
  onDelete: (confirmation: string) => Promise<void>;
}

export function PrivacySettings({ detail, privacy, mode, busy, onModeChange, onDelete }: PrivacySettingsProps) {
  const [showDelete, setShowDelete] = useState(false);
  const [confirmation, setConfirmation] = useState("");
  const [externalConsent, setExternalConsent] = useState(mode === "external");

  const selectMode = (nextMode: CalculationMode) => {
    if (nextMode === "external" && !externalConsent) return;
    onModeChange(nextMode);
  };

  const exportData = () => {
    const payload = JSON.stringify(
      {
        exported_at: new Date().toISOString(),
        session: detail.session,
        profile: detail.profile,
        documents: detail.documents.map(({ extracted_data, ...document }) => ({ ...document, extracted_data })),
        latest_estimate: detail.latest_estimate,
      },
      null,
      2,
    );
    const url = URL.createObjectURL(new Blob([payload], { type: "application/json" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `${detail.session.name.toLowerCase().replace(/[^a-z0-9]+/g, "-") || "taxsight"}-export.json`;
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="page-stack">
      <header className="page-header">
        <div>
          <p className="eyebrow">Privacy & data</p>
          <h1>You should always know where your data is.</h1>
          <p>TaxSight has no account, cloud sync, remote assets, analytics, or telemetry.</p>
        </div>
        <span className="mode-chip"><span className="status-dot" />{mode === "local" ? "Device-only mode" : "External mode"}</span>
      </header>

      <section className="panel privacy-map" aria-labelledby="privacy-map-title">
        <div className="panel-heading">
          <div><p className="eyebrow">Data map</p><h2 id="privacy-map-title">What happens to your information</h2></div>
        </div>
        <div className="data-flow">
          <div><span aria-hidden="true">1</span><strong>You enter details</strong><small>Browser on this computer</small></div>
          <i aria-hidden="true">→</i>
          <div><span aria-hidden="true">2</span><strong>TaxSight saves locally</strong><small>SQLite profile and review records</small></div>
          <i aria-hidden="true">→</i>
          <div className={mode === "local" ? "data-flow__final data-flow__final--local" : "data-flow__final data-flow__final--external"}>
            <span aria-hidden="true">3</span>
            <strong>{mode === "local" ? "Calculation stays here" : "Inputs sent on request"}</strong>
            <small>{mode === "local" ? "Local engine or simplified fallback" : "Configured PolicyEngine service"}</small>
          </div>
        </div>
      </section>

      <div className="settings-grid">
        <section className="panel" aria-labelledby="mode-title">
          <div className="panel-heading">
            <div><p className="eyebrow">Calculation privacy</p><h2 id="mode-title">Choose per device</h2></div>
          </div>
          <div className="settings-choice-list">
            <label className={mode === "local" ? "settings-choice settings-choice--selected" : "settings-choice"}>
              <input
                type="radio"
                name="settings-mode"
                checked={mode === "local"}
                disabled={privacy.configured_calculation_mode === "api"}
                onChange={() => selectMode("local")}
              />
              <span><strong>Stay on this device</strong><small>No calculation inputs are sent to PolicyEngine.</small></span>
              <span className="badge badge--recommended">Recommended</span>
            </label>
            <label className={mode === "external" ? "settings-choice settings-choice--selected" : "settings-choice"}>
              <input
                type="radio"
                name="settings-mode"
                checked={mode === "external"}
                onChange={() => selectMode("external")}
                disabled={!externalConsent || !privacy.external_calculation_available}
              />
              <span><strong>External calculation</strong><small>Calculation inputs leave this device when you calculate.</small></span>
            </label>
          </div>
          <label className="consent-row consent-row--settings">
            <input
              type="checkbox"
              checked={externalConsent}
              onChange={(event) => {
                setExternalConsent(event.target.checked);
                if (!event.target.checked && mode === "external") onModeChange("local");
              }}
            />
            <span>I understand what the external mode sends.</span>
          </label>
          <p className="engine-availability">
            <strong>Engine status:</strong>{" "}
            {privacy.calculation_status === "local_engine_ready"
              ? "Local PolicyEngine is ready."
              : privacy.calculation_status === "external_enabled"
                ? "External PolicyEngine is enabled with configuration consent."
                : "Local PolicyEngine is unavailable; TaxSight can provide only a visibly limited fallback estimate for supported profiles."}
          </p>
        </section>

        <section className="panel" aria-labelledby="stored-title">
          <div className="panel-heading">
            <div><p className="eyebrow">Stored for this return</p><h2 id="stored-title">Your local record</h2></div>
          </div>
          <dl className="storage-summary">
            <div><dt>Profile</dt><dd>1 local profile</dd></div>
            <div><dt>Documents</dt><dd>{detail.documents.length} review record{detail.documents.length === 1 ? "" : "s"}</dd></div>
            <div><dt>Last estimate</dt><dd>{formatDate(detail.latest_estimate?.created_at)}</dd></div>
            <div><dt>Document extraction</dt><dd>{privacy.llm_provider} · {privacy.llm_is_local ? "Local" : "External"}</dd></div>
            <div><dt>Raw OCR text</dt><dd>{privacy.raw_document_retention ? "Retained locally" : "Discarded"}</dd></div>
            <div><dt>Telemetry</dt><dd>Off · no collection</dd></div>
          </dl>
          <button className="button button--secondary button--wide" type="button" onClick={exportData}>Export my return data</button>
          <p className="field-help">Exports profile, reviewed fields, and estimate as a local JSON file.</p>
        </section>
      </div>

      <section className="danger-zone" aria-labelledby="danger-title">
        <div>
          <p className="eyebrow">Delete this return</p>
          <h2 id="danger-title">Remove this return from TaxSight</h2>
          <p>Original source documents elsewhere on your computer are never touched. This action cannot be undone inside TaxSight.</p>
        </div>
        <button className="button button--danger" type="button" onClick={() => setShowDelete(true)}>Delete return</button>
      </section>

      {showDelete && (
        <div className="modal-backdrop" role="presentation" onMouseDown={(event) => {
          if (event.currentTarget === event.target) setShowDelete(false);
        }}>
          <section className="confirmation-modal" role="dialog" aria-modal="true" aria-labelledby="delete-title">
            <span className="confirmation-modal__symbol" aria-hidden="true">!</span>
            <h2 id="delete-title">Delete “{detail.session.name}”?</h2>
            <p>This removes its local profile, estimates, messages, and document review records from the active database.</p>
            <label className="field-label" htmlFor="delete-confirmation">
              Type <strong>{detail.session.name}</strong> to confirm
            </label>
            <input
              id="delete-confirmation"
              className="text-input"
              value={confirmation}
              onChange={(event) => setConfirmation(event.target.value)}
              autoComplete="off"
            />
            <div className="button-row button-row--end">
              <button className="button button--quiet" type="button" onClick={() => setShowDelete(false)}>Cancel</button>
              <button
                className="button button--danger"
                type="button"
                disabled={busy || confirmation !== detail.session.name}
                onClick={() => onDelete(confirmation)}
              >
                {busy ? "Deleting…" : "Delete permanently"}
              </button>
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
