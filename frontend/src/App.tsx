import { useModelStatus } from "./components/ModelStatus";
import { useCallback, useEffect, useState } from "react";

import { ApiError, api } from "./api";
import { AppShell } from "./components/AppShell";
import { StartChat } from "./components/StartChat";
import { TaxChat } from "./components/TaxChat";
import { Dashboard } from "./components/Dashboard";
import { Documents } from "./components/Documents";
import { Estimate } from "./components/Estimate";
import { Onboarding } from "./components/Onboarding";
import { PrivacySettings } from "./components/PrivacySettings";
import { Profile } from "./components/Profile";
import { Savings } from "./components/Savings";
import { WhatIf } from "./components/WhatIf";
import type {
  CalculationMode,
  SavingsDecision,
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

function ConnectionScreen({ message, onRetry, onStart }: { message: string; onRetry: () => void; onStart: () => void }) {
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
        <button className="button button--primary" type="button" onClick={onRetry}>Try again</button> <button className="text-button" onClick={onStart}>Start here</button>
      </section>
    </main>
  );
}

export default function App() {
  const connection = useModelStatus();
  const [sessions, setSessions] = useState<TaxSession[]>([]);
  const [privacy, setPrivacy] = useState<PrivacyInfo | null>(null);
  const [selectedSessionId, setSelectedSessionId] = useState(() => window.localStorage.getItem(SESSION_KEY) ?? "");
  const [detail, setDetail] = useState<ReturnDetail | null>(null);
  const [view, setView] = useState<ViewName>("chat");
  const [mode, setMode] = useState<CalculationMode>(storedMode);
  const [showOnboarding, setShowOnboarding] = useState(() => window.localStorage.getItem(PRIVACY_KEY) !== "true");
  const [loading, setLoading] = useState(false);
  const [destination, setDestination] = useState<ViewName | null>(null);
  const [busy, setBusy] = useState(false);
  const [fatalError, setFatalError] = useState("");
  const [notice, setNotice] = useState("");
  const [operationError, setOperationError] = useState("");

  const refreshDetail = useCallback(async (sessionId: string) => {
    const nextDetail = await api.getSession(sessionId);
    setDetail(nextDetail);
    return nextDetail;
  }, []);

  const loadWorkspace = useCallback(async (target: ViewName) => {
    setDestination(target);
    setView(target);
    setLoading(true);
    setFatalError("");
    try {
      const [availableSessions, privacyInfo] = await Promise.all([api.listSessions(), api.getPrivacy()]);
      setSessions(availableSessions);
      setPrivacy(privacyInfo);
      if (!privacyInfo.external_calculation_available) setMode("local");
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
      const { session, nextSessions } = await runOperation(async () => {
        const session = await api.createSession({ name, tax_year: taxYear, demo });
        const nextSessions = await api.listSessions();
        await refreshDetail(session.id);
        return { session, nextSessions };
      });
      setSessions(nextSessions);
      setMode(selectedMode);
      window.localStorage.setItem(MODE_KEY, selectedMode);
      window.localStorage.setItem(PRIVACY_KEY, "true");
      window.localStorage.setItem(SESSION_KEY, session.id);
      setSelectedSessionId(session.id);
      setShowOnboarding(false);
      setView(destination ?? "chat");
    } catch {
      // runOperation already exposes the actionable message.
    }
  };

  const selectSession = async (sessionId: string, target: ViewName = "chat") => {
    setLoading(true);
    try {
      await refreshDetail(sessionId);
      setSelectedSessionId(sessionId);
      window.localStorage.setItem(SESSION_KEY, sessionId);
      setView(target);
    } catch (error) {
      setOperationError(errorMessage(error));
    } finally {
      setLoading(false);
    }
  };

  const [dirty, setDirty] = useState(false);
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = true; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
  useEffect(() => { window.scrollTo({ top: 0, behavior: "instant" }); }, [view, selectedSessionId]);
  const leave = () => {
    if (busy || (dirty && !window.confirm("Discard unsaved profile changes?"))) return false;
    setDirty(false);
    setOperationError("");
    return true;
  };
  const answerSavings = async (key: string, answer: SavingsDecision, amount?: number) => {
    if (!detail) return;
    const next = await runOperation(() => api.answerSavings(detail.session.id, detail.revision, key, answer, amount),
      answer === "apply" ? "Amount saved. Recalculate to update your estimate." : undefined);
    setDetail(next);
    window.scrollTo({ top: 0, behavior: "instant" });
  };

  const updateProfile = async (profile: TaxProfile) => {
    if (!detail) throw new Error("Open a return first.");
    await runOperation(async () => {
      await api.saveProfile(detail.session.id, profile, detail.revision);
      await refreshDetail(detail.session.id);
    }, view === "chat" ? undefined : "Profile saved locally.");
  };

  const saveProfile = async (profile: TaxProfile) => {
    if (!detail) return;
    try {
      await updateProfile(profile);
      setDirty(false);
      setView("chat");
    } catch {
      // The form remains populated so the user can retry.
    }
  };

  const uploadDocument = async (file: File, docType: string, allowExternalProcessing: boolean) => {
    if (!detail) return;
    try {
      const uploaded = await runOperation(
        () => api.uploadDocument(detail.session.id, file, docType, allowExternalProcessing),
        "Document processed and staged for your review.",
      );
      if (uploaded.duplicate) setNotice("Already in your inbox. No duplicate was added.");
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
      const next = await refreshDetail(detail.session.id);
      if (next.readiness.pending_document_count === 0) setView("chat");
    } catch (error) {
      // Keep the review drawer open with its current values.
      throw error;
    }
  };

  const calculate = async () => {
    if (!detail) return false;
    try {
      if (mode === "external" && !window.confirm("Send this return’s calculation inputs to PolicyEngine for this estimate?")) return false;
      await runOperation(async () => {
        await api.calculate(detail.session.id, mode);
        await refreshDetail(detail.session.id);
      }, "Estimate updated.");
      if (view !== "chat") setView("estimate");
      return true;
    } catch {
      return false;
    }
  };

  const runWhatIf = async (changes: Record<string, number | string>): Promise<WhatIfResult> => {
    if (!detail) throw new Error("Open a return before running a scenario.");
    if (mode === "external" && !window.confirm("Send both sets of calculation inputs to PolicyEngine for this comparison?"))
      throw new Error("Comparison cancelled");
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
        setDestination("chat");
        window.localStorage.removeItem(SESSION_KEY);
        setShowOnboarding(true);
      }
    } catch {
      // The confirmation dialog remains open after a failed request.
    }
  };

  const startOver = () => {
    if (!leave()) return;
    setDestination(null);
    setNotice("");
    setFatalError("");
    setDetail(null);
    setSessions([]);
    setShowOnboarding(window.localStorage.getItem(PRIVACY_KEY) !== "true");
  };

  if (!destination) return <StartChat connection={connection} onOpen={target => void loadWorkspace(target)} />;
  if (loading) return <LoadingScreen />;
  if (fatalError) return <ConnectionScreen onStart={startOver} message={fatalError} onRetry={() => void loadWorkspace(destination)} />;

  if (showOnboarding || !detail) {
    if (!privacy) return <ConnectionScreen onStart={startOver} message="Privacy configuration could not be loaded." onRetry={() => void loadWorkspace(destination)} />;
    return (
      <>
        {operationError && <div className="global-message global-message--error" role="alert">{operationError}</div>}
        <Onboarding onStart={startOver} onResume={sessions.length ? () => {
          const existing = sessions.find(item => item.id === selectedSessionId) ?? sessions[0];
          window.localStorage.setItem(PRIVACY_KEY, "true");
          setShowOnboarding(false);
          void selectSession(existing.id, destination);
        } : undefined} busy={busy} existingSessionCount={sessions.length} privacy={privacy} onBegin={createReturn} />
      </>
    );
  }

  return (
    <AppShell
      connection={connection}
      view={view}
      mode={mode}
      sessions={sessions}
      selectedSessionId={detail.session.id}
      busy={busy}
      onView={next => { if (next !== view && leave()) setView(next); }}
      onSelectSession={id => { if (leave()) void selectSession(id); }}
      onStart={startOver}
      onNewReturn={() => {
        if (!leave()) return;
        setOperationError("");
        setDestination("chat");
        setShowOnboarding(true);
      }}
    >
      {notice && view !== "chat" && <div className="global-message global-message--success" role="status">{notice}</div>}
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

      <TaxChat key={detail.session.id} active={view === "chat"} mode={mode} detail={detail}
        busy={busy} onView={next => { if (leave()) setView(next); }} onCalculate={calculate}
        onProfile={updateProfile} onAnswer={answerSavings} onPreview={runWhatIf} />
      {view === "dashboard" && <Dashboard detail={detail} onView={setView} onCalculate={async () => { await calculate(); }} busy={busy} />}
      {view === "documents" && (
        <Documents
          documents={detail.documents}
          externalProvider={privacy?.llm_is_local ? undefined : privacy?.llm_provider}
          maxDocumentSizeMb={privacy?.max_document_size_mb ?? 20}
          busy={busy}
          onUpload={uploadDocument}
          onReview={reviewDocument}
        />
      )}
      {view === "savings" && <Savings detail={detail} busy={busy} onAnswer={answerSavings} onPreview={runWhatIf}
        onProfile={() => setView("profile")} onDocuments={() => setView("documents")} onEstimate={() => setView("estimate")} />}
      {view === "profile" && <Profile onDirty={setDirty} profile={detail.profile} busy={busy} onSave={saveProfile} />}
      {view === "estimate" && (
        <Estimate
          estimate={detail.latest_estimate}
          sessionId={detail.session.id}
          onSavings={() => setView("savings")}
          followUp={detail.savings.filter(q => q.answer === "follow_up").map(q => q.title)}
          readiness={detail.readiness}
          scope={detail.scope}
          mode={mode}
          busy={busy}
          onCalculate={async () => { await calculate(); }}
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
