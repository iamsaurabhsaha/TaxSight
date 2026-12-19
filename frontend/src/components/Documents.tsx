import { useMemo, useRef, useState } from "react";

import { formatCurrency, formatDate } from "../lib/format";
import { DOCUMENT_TYPES, type TaxDocument } from "../types";

interface DocumentsProps {
  externalProvider?: string;
  documents: TaxDocument[];
  maxDocumentSizeMb: number;
  busy: boolean;
  onUpload: (file: File, docType: string, allowExternalProcessing: boolean) => Promise<void>;
  onReview: (
    documentId: string,
    action: "accept" | "correct" | "reject",
    data?: Record<string, string | number | boolean | null>,
  ) => Promise<void>;
}

function displayValue(value: string | number | boolean | null): string {
  if (typeof value === "number" && Number.isFinite(value)) return formatCurrency(value, 2);
  if (typeof value === "boolean") return value ? "Yes" : "No";
  return value == null || value === "" ? "Not entered" : String(value);
}

export function Documents({ externalProvider, documents, maxDocumentSizeMb, busy, onUpload, onReview }: DocumentsProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [docType, setDocType] = useState("unclassified");
  const [allowExternalProcessing, setAllowExternalProcessing] = useState(false);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [reviewData, setReviewData] = useState<Record<string, string | number | boolean | null>>({});

  const activeDocument = useMemo(
    () => documents.find((document) => document.id === activeId) ?? null,
    [activeId, documents],
  );

  const openReview = (document: TaxDocument) => {
    const seeded: Record<string, string | number | boolean | null> = { ...document.extracted_data };
    for (const field of document.field_schema) {
      if (!(field.name in seeded)) seeded[field.name] = field.kind === "money" ? 0 : field.kind === "boolean" ? false : "";
    }
    setReviewData(seeded);
    setActiveId(document.id);
  };

  const submitUpload = async () => {
    if (!selectedFile) return;
    try {
      await onUpload(selectedFile, docType, allowExternalProcessing);
    } catch {
      return;
    }
    setAllowExternalProcessing(false);
    setSelectedFile(null);
    if (inputRef.current) inputRef.current.value = "";
  };

  const submitReview = async (action: "accept" | "correct" | "reject") => {
    if (!activeDocument) return;
    if (action === "reject") {
      try {
        await onReview(activeDocument.id, "reject");
      } catch {
        return;
      }
      setActiveId(null);
      return;
    }
    const normalized = Object.fromEntries(
      Object.entries(reviewData).map(([key, value]) => {
        if (typeof value !== "string") return [key, value];
        const trimmed = value.trim();
        if (activeDocument.field_schema.find(f => f.name === key)?.kind !== "money") return [key, trimmed];
        if (trimmed !== "" && /^-?\d+(\.\d+)?$/.test(trimmed.replaceAll(",", ""))) {
          return [key, Number(trimmed.replaceAll(",", ""))];
        }
        return [key, trimmed];
      }),
    );
    const changed = JSON.stringify(normalized) !== JSON.stringify(activeDocument.extracted_data);
    try {
      await onReview(activeDocument.id, changed ? "correct" : "accept", changed ? normalized : undefined);
    } catch {
      return;
    }
    setActiveId(null);
  };

  return (
    <div className="page-stack">
      <header className="page-header">
        <div>
          <p className="eyebrow">Document inbox</p>
          <h1>Bring the paperwork together.</h1>
          <p>Original files are processed transiently and discarded after extraction. Only the review record is stored by default.</p>
        </div>
        <span className="mode-chip"><span className="status-dot" />Review data saved locally</span>
      </header>

      <section className="upload-panel" aria-labelledby="upload-title">
        <div className="upload-panel__intro">
          <span className="upload-symbol" aria-hidden="true">＋</span>
          <div>
            <h2 id="upload-title">Add a tax document</h2>
            <p>PDF, PNG, JPG, or WebP · up to {maxDocumentSizeMb} MB</p>
          </div>
        </div>
        <div className="upload-controls">
          <label>
            <span>Document type</span>
            <select value={docType} onChange={(event) => setDocType(event.target.value)}>
              {DOCUMENT_TYPES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
          <label className="file-control">
            <span className="sr-only">Choose document</span>
            <input
              ref={inputRef}
              type="file"
              accept=".pdf,.png,.jpg,.jpeg,.webp"
              disabled={busy} onChange={(event) => { setAllowExternalProcessing(false); setSelectedFile(event.target.files?.[0] ?? null); }}
            />
            <span className="button button--secondary">Choose file</span>
            <span className="file-control__name">{selectedFile?.name ?? "No file selected"}</span>
          </label>
          <button
            className="button button--primary"
            type="button"
            disabled={!selectedFile || busy || (!!externalProvider && !allowExternalProcessing)}
            onClick={submitUpload}
          >
            {busy ? "Processing…" : "Process for review"}
          </button>
        </div>
        {externalProvider && <label className="consent-row upload-consent">
          <input
            type="checkbox"
            checked={allowExternalProcessing}
            onChange={(event) => setAllowExternalProcessing(event.target.checked)}
          />
          <span>
            Allow {externalProvider} to process this document outside this device for this upload.
          </span>
        </label>}
        <p className="upload-panel__privacy">
          <strong>Staged review:</strong> TaxSight attempts extraction, stores only the review record by default, and
          requires your accept, correction, or rejection before profile values change.
        </p>
      </section>

      <section className="panel document-panel" aria-labelledby="document-list-title">
        <div className="panel-heading">
          <div>
            <p className="eyebrow">{documents.length} {documents.length === 1 ? "document" : "documents"}</p>
            <h2 id="document-list-title">Review queue</h2>
          </div>
          {documents.some((document) => document.needs_review) && (
            <span className="badge badge--attention">Review needed</span>
          )}
        </div>

        {documents.length === 0 ? (
          <div className="empty-state">
            <span aria-hidden="true">□</span>
            <h3>Your inbox is empty</h3>
            <p>Add a document above, or continue to Profile and enter figures manually.</p>
          </div>
        ) : (
          <ul className="document-list">
            {documents.map((document) => (
              <li key={document.id}>
                <div className="document-list__type" aria-hidden="true">{document.doc_type === "w2" ? "W2" : "TX"}</div>
                <div className="document-list__copy">
                  <strong>{document.filename}</strong>
                  <span>
                    {document.doc_type_label} · {document.created_at ? `Added ${formatDate(document.created_at)}` : "Stored in this return"}
                  </span>
                </div>
                <span className={`status-label ${document.needs_review ? "status-label--blocked" : "status-label--complete"}`}>
                  {document.needs_review
                    ? "Needs review"
                    : document.review_status === "rejected"
                      ? "Rejected"
                      : document.applied
                        ? "Applied"
                        : "Reviewed"}
                </span>
                <button className="button button--small button--secondary" type="button" onClick={() => openReview(document)}>
                  {document.needs_review ? "Review fields" : document.review_status === "rejected" ? "View rejection" : "View fields"}
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      {activeDocument && (
        <div className="drawer-backdrop" role="presentation" onMouseDown={(event) => {
          if (event.currentTarget === event.target) setActiveId(null);
        }}>
          <section className="review-drawer" role="dialog" aria-modal="true" aria-labelledby="review-title">
            <div className="review-drawer__header">
              <div>
                <p className="eyebrow">Manual document review</p>
                <h2 id="review-title">{activeDocument.filename}</h2>
                <p>{activeDocument.doc_type_label}</p>
              </div>
              <button className="icon-button" type="button" aria-label="Close review" onClick={() => setActiveId(null)}>×</button>
            </div>

            <div className="review-notice">
              <span aria-hidden="true">!</span>
              <p>
                Compare every field with the original document. Accepting or correcting applies the validated values
                to your profile. Reject records you already entered manually.
              </p>
            </div>

            {Object.keys(reviewData).length ? (
              <div className="review-fields">
                {Object.entries(reviewData).map(([name, value]) => {
                  const schema = activeDocument.field_schema.find((field) => field.name === name);
                  return (
                    <label key={name}>
                      <span>{schema?.label ?? name.replaceAll("_", " ")}</span>
                      {schema?.description && <small>{schema.description}</small>}
                      <input
                        value={value == null ? "" : String(value)}
                        disabled={activeDocument.applied || activeDocument.review_status === "rejected"}
                        onChange={(event) => setReviewData((current) => ({ ...current, [name]: event.target.value }))}
                      />
                      {!activeDocument.needs_review && <em>Saved value: {displayValue(value)}</em>}
                    </label>
                  );
                })}
              </div>
            ) : (
              <div className="empty-review">
                <h3>No fields have been staged</h3>
                <p>Extraction was unavailable or found no values. Enter at least one verified field, or reject this document and enter it manually in Profile.</p>
              </div>
            )}

            {activeDocument.errors.length > 0 && (
              <div className="document-errors" role="status">
                <strong>Processing notes</strong>
                <ul>{activeDocument.errors.map((error) => <li key={error}>{error}</li>)}</ul>
              </div>
            )}

            <div className="review-drawer__actions">
              {activeDocument.applied || activeDocument.review_status === "rejected" ? (
                <button className="button button--primary" type="button" onClick={() => setActiveId(null)}>Close</button>
              ) : (
                <>
                  <button className="button button--quiet" type="button" disabled={busy} onClick={() => setActiveId(null)}>Review later</button>
                  <button className="button button--danger" type="button" disabled={busy} onClick={() => submitReview("reject")}>Reject document</button>
                  <button className="button button--primary" type="button" disabled={busy} onClick={() => submitReview("correct")}>
                    Accept and apply
                  </button>
                </>
              )}
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
