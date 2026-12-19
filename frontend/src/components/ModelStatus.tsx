import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, api } from "../api";
import type { ModelInfo } from "../types";
import { Icon } from "./Icon";

export function useModelStatus() {
  const [info, setInfo] = useState<ModelInfo>();
  const [checking, setChecking] = useState(true);
  const [error, setError] = useState("");
  const [test, setTest] = useState("");
  const sequence = useRef(0);
  const refresh = useCallback(async (manual = false) => {
    const id = ++sequence.current;
    if (manual) { setChecking(true); setTest(""); setError(""); }
    try {
      const next = await api.model();
      if (sequence.current !== id) return;
      setInfo(next);
      setError(previous => next.status === "ready" && previous === "Last reply failed" ? previous : "");
    } catch (e) {
      if (sequence.current !== id) return;
      setInfo(undefined);
      setError(e instanceof ApiError && [404,405].includes(e.status) ? "Restart TaxSight to enable AI" : "Service unavailable");
    } finally {
      if (sequence.current === id) setChecking(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
    const check = () => { if (!document.hidden) void refresh(); };
    const timer = window.setInterval(check, 30000);
    document.addEventListener("visibilitychange", check);
    return () => {
      sequence.current++;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", check);
    };
  }, [refresh]);

  async function checkProvider() {
    if (!info || info.status !== "configured") return refresh(true);
    if (!window.confirm("Send a short test prompt to the configured external provider? No chat or return details will be sent. The provider may charge for this check.")) return;
    setChecking(true);
    try { setTest((await api.testModel()).connected ? "Test passed" : "Test failed"); }
    catch { setTest("Test failed"); }
    finally { setChecking(false); }
  }
  return { info, checking, error, test, checkProvider, setError, refresh };
}
export type ModelConnection = ReturnType<typeof useModelStatus>;

const statusLabels = {
  ready: "Connected", offline: "Offline", missing: "Model missing",
  missing_key: "API key missing", configured: "Not tested",
};
export function ModelStatus({ connection, compact = false }: { connection?: ModelConnection; compact?: boolean }) {
  if (!connection) return null;
  const { info, checking, error, test, checkProvider } = connection;
  const remote = info?.status === "configured";
  const label = checking ? "Checking…" : error || (remote && test) || (info ? statusLabels[info.status] : "Unavailable");
  const good = !checking && !error && (info?.status === "ready" || (remote && test === "Test passed"));
  const provider = info?.provider === "ollama" ? "Ollama" : info?.provider === "openai" ? "OpenAI" : info?.provider;
  const kind = info ? (info.local ? "Local" : info.provider === "ollama" ? "Remote" : "Cloud") : "AI model";
  const title = remote ? "Test external connection" : "Refresh model status";
  return <div className={"model-state" + (compact ? " model-state--mobile" : "")} data-good={good}>
    <div role="status">
      <strong><i/>{kind}{provider && " · " + provider}</strong>
      {info?.model && <span>{info.model}</span>}
      <small>{label}</small>
    </div>
    <button type="button" title={title} aria-label={title} disabled={checking} onClick={() => void checkProvider()}>
      <Icon name="clear" size={15}/>
    </button>
  </div>;
}
