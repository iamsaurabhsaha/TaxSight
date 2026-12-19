import { useCallback, useEffect, useState } from "react";

import { ApiError, api } from "./api";
import { AppShell } from "./components/AppShell";
import { Dashboard } from "./components/Dashboard";
import { Documents } from "./components/Documents";
import { Estimate } from "./components/Estimate";
import { Onboarding } from "./components/Onboarding";
import { PrivacySettings } from "./components/PrivacySettings";
import { Profile } from "./components/Profile";
import { WhatIf } from "./components/WhatIf";
import type {
  CalculationMode,
  PrivacyInfo,
  ReturnDetail,
  TaxProfile,
  TaxSession,
  ViewName,
  WhatIfResult,
} from "./types";

const PRIVACY_KEY = "taxsight.privacy-acknowledged";
const MODE_KEY = "taxsight.calculation-mode";
const SESSION_KEY = "taxsight.current-session";

function storedMode(): CalculationMode {
  return window.localStorage.getItem(MODE_KEY) === "external" ? "external" : "local";
}

function errorMessage(error: unknown): string {
  if (error instanceof ApiError || error instanceof Error) return error.message;
  return "Something unexpected happened. Your saved return was not changed.";
}

function LoadingScreen() {
  return (
    <main className="loading-screen" aria-live="polite">
      <span className="brand-mark brand-mark--large" aria-hidden="true">T</span>
      <strong>Opening your local workspace</strong>
      <span>TaxSight is reading data stored on this device.</span>
    </main>
  );
}

function ConnectionScreen({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <main className="connection-screen">
      <a className="brand-lockup" href="#connection-title">
        <span className="brand-mark" aria-hidden="true">T</span><span>TaxSight</span>
      </a>
      <section className="panel">
        <span className="connection-screen__symbol" aria-hidden="true">···</span>
        <p className="eyebrow">Local service unavailable</p>
        <h1 id="connection-title">The private TaxSight service isn’t responding.</h1>
        <p>{message}</p>
        <p>Start the local web service, then retry. No return data was sent elsewhere.</p>
        <button className="button button--primary" type="button" onClick={onRetry}>Try again</button>
      </section>
    </main>
  );
}

export default function App() {
  const [sessions, setSessions] = useState<TaxSession[]>([]);
  const [privacy, setPrivacy] = useState<PrivacyInfo | null>(null);
  const [selectedSessionId, setSelectedSessionId] = useState(() => window.localStorage.getItem(SESSION_KEY) ?? "");
  const [detail, setDetail] = useState<ReturnDetail | null>(null);
  const [view, setView] = useState<ViewName>("dashboard");
  const [mode, setMode] = useState<CalculationMode>(storedMode);
  const [showOnboarding, setShowOnboarding] = useState(() => window.localStorage.getItem(PRIVACY_KEY) !== "true");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [fatalError, setFatalError] = useState("");
  const [notice, setNotice] = useState("");
  const [operationError, setOperationError] = useState("");

  const refreshDetail = useCallback(async (sessionId: string) => {
    const nextDetail = await api.getSession(sessionId);
    setDetail(nextDetail);
  }, []);

  const loadWorkspace = useCallback(async () => {
    setLoading(true);
    setFatalError("");
    try {
      const [availableSessions, privacyInfo] = await Promise.all([api.listSessions(), api.getPrivacy()]);
      setSessions(availableSessions);
      setPrivacy(privacyInfo);
      if (availableSessions.length === 0) {
        setDetail(null);
        setShowOnboarding(true);
        setSelectedSessionId("");
      } else if (!showOnboarding) {
        const preferred = availableSessions.find((session) => session.id === selectedSessionId) ?? availableSessions[0];
        setSelectedSessionId(preferred.id);
        window.localStorage.setItem(SESSION_KEY, preferred.id);
        await refreshDetail(preferred.id);
      }
    } catch (error) {
      setFatalError(errorMessage(error));
    } finally {
      setLoading(false);
    }
  }, [refreshDetail, selectedSessionId, showOnboarding]);

  useEffect(() => {
    void loadWorkspace();
    // Initial connection and session discovery should only run once.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!notice) return;
    const timeout = window.setTimeout(() => setNotice(""), 4500);
    return () => window.clearTimeout(timeout);
  }, [notice]);

  const runOperation = async <T,>(work: () => Promise<T>, success?: string): Promise<T> => {
    setBusy(true);
    setOperationError("");
    try {
      const result = await work();
      if (success) setNotice(success);
      return result;
    } catch (error) {
      setOperationError(errorMessage(error));
      throw error;
    } finally {
      setBusy(false);
    }
  };

  const createReturn = async ({
    name,
    taxYear,
    demo,
    mode: selectedMode,
  }: {
    name: string;
    taxYear: number;
    demo: boolean;
    mode: CalculationMode;
  }) => {
    try {
      const session = await runOperation(
        () => api.createSession({ name, tax_year: taxYear, demo }),
        demo ? "Synthetic demo return created." : "Your local return is ready.",
      );
      const nextSessions = await api.listSessions();
      setSessions(nextSessions);
      setMode(selectedMode);
      window.localStorage.setItem(MODE_KEY, selectedMode);
      window.localStorage.setItem(PRIVACY_KEY, "true");
      window.localStorage.setItem(SESSION_KEY, session.id);
      setSelectedSessionId(session.id);
      await refreshDetail(session.id);
      setShowOnboarding(false);
      setView("dashboard");
    } catch {
      // runOperation already exposes the actionable message.
    }
  };

  const selectSession = async (sessionId: string) => {
    setSelectedSessionId(sessionId);
    window.localStorage.setItem(SESSION_KEY, sessionId);
    setView("dashboard");
    setLoading(true);
    try {
      await refreshDetail(sessionId);
    } catch (error) {
      setOperationError(errorMessage(error));
    } finally {
      setLoading(false);
    }
  };

  const saveProfile = async (profile: TaxProfile) => {
    if (!detail) return;
    try {
      await runOperation(() => api.saveProfile(detail.session.id, profile), "Profile saved locally.");
      await refreshDetail(detail.session.id);
    } catch {
      // The form remains populated so the user can retry.
    }
  };

  const uploadDocument = async (file: File, docType: string, allowExternalProcessing: boolean) => {
    if (!detail) return;
    try {
      await runOperation(
        () => api.uploadDocument(detail.session.id, file, docType, allowExternalProcessing),
        "Document processed and staged for your review.",
      );
      await refreshDetail(detail.session.id);
    } catch (error) {
      // Keep the file selected so the user can change consent or retry.
      throw error;
    }
  };

  const reviewDocument = async (
    documentId: string,
    action: "accept" | "correct" | "reject",
    data?: Record<string, string | number | boolean | null>,
  ) => {
    if (!detail) return;
    try {
      await runOperation(
        () => api.reviewDocument(detail.session.id, documentId, action, data),
        action === "reject" ? "Document rejected and kept out of your profile." : "Reviewed values applied to your profile.",
      );
      await refreshDetail(detail.session.id);
    } catch (error) {
      // Keep the review drawer open with its current values.
      throw error;
    }
  };

  const calculate = async () => {
    if (!detail) return;
    try {
      await runOperation(() => api.calculate(detail.session.id, mode), "Estimate updated.");
      await refreshDetail(detail.session.id);
      setView("estimate");
    } catch {
      // The server message identifies any unresolved blockers.
    }
  };

  const runWhatIf = async (changes: Record<string, number>): Promise<WhatIfResult> => {
    if (!detail) throw new Error("Open a return before running a scenario.");
    return runOperation(() => api.whatIf(detail.session.id, mode, changes));
  };

  const changeMode = (nextMode: CalculationMode) => {
    setMode(nextMode);
    window.localStorage.setItem(MODE_KEY, nextMode);
    setNotice(nextMode === "local" ? "Device-only calculation selected." : "External calculation selected.");
  };

  const deleteReturn = async (confirmation: string) => {
    if (!detail) return;
    try {
      await runOperation(() => api.deleteSession(detail.session.id, confirmation));
      const remaining = (await api.listSessions()).filter((session) => session.id !== detail.session.id);
      setSessions(remaining);
      setDetail(null);
      setNotice("Return and TaxSight-managed copies deleted.");
      if (remaining.length) {
        await selectSession(remaining[0].id);
      } else {
        window.localStorage.removeItem(SESSION_KEY);
        setShowOnboarding(true);
      }
    } catch {
      // The confirmation dialog remains open after a failed request.
    }
  };

  if (loading) return <LoadingScreen />;
  if (fatalError) return <ConnectionScreen message={fatalError} onRetry={() => void loadWorkspace()} />;

  if (showOnboarding || !detail) {
    if (!privacy) return <ConnectionScreen message="Privacy configuration could not be loaded." onRetry={() => void loadWorkspace()} />;
    return (
      <>
        {operationError && <div className="global-message global-message--error" role="alert">{operationError}</div>}
        <Onboarding busy={busy} existingSessionCount={sessions.length} privacy={privacy} onBegin={createReturn} />
      </>
    );
  }

  return (
    <AppShell
      view={view}
      mode={mode}
      sessions={sessions}
      selectedSessionId={detail.session.id}
      onView={setView}
      onSelectSession={selectSession}
      onNewReturn={() => {
        setOperationError("");
        setShowOnboarding(true);
      }}
    >
      {notice && <div className="global-message global-message--success" role="status">{notice}</div>}
      {operationError && (
        <div className="global-message global-message--error" role="alert">
          <span>{operationError}</span>
          <button type="button" aria-label="Dismiss error" onClick={() => setOperationError("")}>×</button>
        </div>
      )}

      {privacy?.calculation_status === "limited_fallback_available" && (
        <div className="service-banner" role="status">
          <span aria-hidden="true">i</span>
          <p><strong>Limited local calculation:</strong> PolicyEngine is unavailable or disabled. Supported profiles can still receive a clearly labeled fallback estimate.</p>
        </div>
      )}

      {view === "dashboard" && <Dashboard detail={detail} onView={setView} onCalculate={calculate} busy={busy} />}
      {view === "documents" && (
        <Documents
          documents={detail.documents}
          maxDocumentSizeMb={privacy?.max_document_size_mb ?? 20}
          busy={busy}
          onUpload={uploadDocument}
          onReview={reviewDocument}
        />
      )}
      {view === "profile" && <Profile profile={detail.profile} busy={busy} onSave={saveProfile} />}
      {view === "estimate" && (
        <Estimate
          estimate={detail.latest_estimate}
          readiness={detail.readiness}
          scope={detail.scope}
          mode={mode}
          busy={busy}
          onCalculate={calculate}
          onGoToProfile={() => setView("profile")}
          onGoToDocuments={() => setView("documents")}
        />
      )}
      {view === "whatif" && (
        <WhatIf busy={busy} canCalculate={detail.readiness.ready_to_calculate} onRun={runWhatIf} />
      )}
      {view === "settings" && (
        <PrivacySettings
          detail={detail}
          privacy={privacy!}
          mode={mode}
          busy={busy}
          onModeChange={changeMode}
          onDelete={deleteReturn}
        />
      )}
    </AppShell>
  );
}
