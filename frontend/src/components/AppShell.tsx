import { ModelStatus, type ModelConnection } from "./ModelStatus";
import { Icon } from "./Icon";
import type { ReactNode } from "react";

import type { CalculationMode, TaxSession, ViewName } from "../types";

interface AppShellProps {
  connection?: ModelConnection;
  children: ReactNode;
  busy?: boolean;
  view: ViewName;
  mode: CalculationMode;
  sessions: TaxSession[];
  selectedSessionId: string;
  onView: (view: ViewName) => void;
  onSelectSession: (sessionId: string) => void;
  onStart?: () => void;
  onNewReturn: () => void;
}

const NAVIGATION: Array<{ id: ViewName; label: string; mobileLabel: string }> = [
  { id: "chat", label: "Tax chat", mobileLabel: "Chat" },
  { id: "dashboard", label: "Overview", mobileLabel: "Home" },
  { id: "documents", label: "Documents", mobileLabel: "Docs" },
  { id: "profile", label: "Profile", mobileLabel: "Profile" },
  { id: "savings", label: "Find tax savings", mobileLabel: "Savings" },
  { id: "estimate", label: "Estimate", mobileLabel: "Estimate" },
  { id: "whatif", label: "What-if", mobileLabel: "What-if" },
];

export function AppShell({
  children, busy, connection,
  view,
  mode,
  sessions,
  selectedSessionId,
  onView,
  onSelectSession,
  onStart,
  onNewReturn,
}: AppShellProps) {
  return (
    <div className={view === "chat" ? "app-shell chat-active" : "app-shell"}>
      <a className="skip-link" href="#main-content">Skip to main content</a>
      <aside className="sidebar">
        <div>
          <button className="brand-lockup brand-button" type="button" onClick={() => onView("chat")}>
            <span className="brand-mark" aria-hidden="true">T</span>
            <span>TaxSight</span>
          </button>

          {onStart && <button className="start-link" onClick={onStart}>← Change topic</button>}
          <label className="session-picker-label" htmlFor="session-picker">Current return</label>
          <select
            disabled={busy}
            id="session-picker"
            className="session-picker"
            value={selectedSessionId}
            onChange={(event) => onSelectSession(event.target.value)}
          >
            {sessions.map((session) => (
              <option key={session.id} value={session.id}>{session.name} · {session.tax_year}</option>
            ))}
          </select>

          <nav className="primary-nav" aria-label="Return sections">
            {NAVIGATION.map((item) => (
              <button
                key={item.id}
                type="button"
                className={view === item.id ? "nav-item nav-item--active" : "nav-item"}
                aria-current={view === item.id ? "page" : undefined}
                onClick={() => onView(item.id)}
              >
                <span className="nav-item__symbol" aria-hidden="true"><Icon name={item.id} /></span>
                <span>{item.label}</span>
              </button>
            ))}
          </nav>
        </div>

        <div className="sidebar-footer">
          <ModelStatus connection={connection} />
          <div className="local-status">
            <span className="status-dot" aria-hidden="true" />
            <span>
              <strong>{mode === "local" ? "Device-only mode" : "External mode"}</strong>
              <small>{mode === "local" ? "No calculation data sent" : "Consent required per estimate"}</small>
            </span>
          </div>
          <button className="nav-item nav-item--settings" aria-current={view === "settings" ? "page" : undefined} type="button" onClick={() => onView("settings")}>
            <span className="nav-item__symbol" aria-hidden="true"><Icon name="settings" /></span>
            <span>Privacy & data</span>
          </button>
          <button disabled={busy} className="new-return-button" type="button" onClick={onNewReturn}>+ New return</button>
        </div>
      </aside>

      <div className="workspace">
        <header className="mobile-header">
          <button className="brand-lockup brand-button" type="button" onClick={() => onView("chat")}>
            <span className="brand-mark" aria-hidden="true">T</span>
            <span>TaxSight</span>
          </button>
          <select aria-label="Switch return" disabled={busy} value={selectedSessionId}
            onChange={event => onSelectSession(event.target.value)}>
            {sessions.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
          {onStart && <button className="text-button" disabled={busy} onClick={onStart}>Topics</button>}
          <button className="text-button" disabled={busy} onClick={onNewReturn}>+ New</button>
        </header>
        <ModelStatus connection={connection} compact />
        <main id="main-content" className="main-content" tabIndex={-1}>{children}</main>
      </div>

      <nav className="mobile-nav" aria-label="Return sections">
        {NAVIGATION.filter(item => item.id !== "dashboard").map((item) => (
          <button
            key={item.id}
            type="button"
            className={view === item.id ? "mobile-nav__item mobile-nav__item--active" : "mobile-nav__item"}
            onClick={() => onView(item.id)}
          >
            <span aria-hidden="true"><Icon name={item.id} /></span>
            {item.mobileLabel}
          </button>
        ))}
        <button
          type="button"
          className={view === "settings" ? "mobile-nav__item mobile-nav__item--active" : "mobile-nav__item"}
          onClick={() => onView("settings")}
        >
          <span aria-hidden="true"><Icon name="settings" /></span>
          Data
        </button>
      </nav>
    </div>
  );
}
