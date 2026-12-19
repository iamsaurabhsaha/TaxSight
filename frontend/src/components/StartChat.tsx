import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api";
import { ModelStatus, type ModelConnection } from "./ModelStatus";
import { answerTopic, businessGuide, topicNames } from "../lib/general";
import type { ViewName } from "../types";
import { Icon } from "./Icon";

interface Props {
  connection?: ModelConnection;
  onOpen: (view: ViewName) => void;
}

const tasks = [
  { view: "documents", label: "Upload or review documents", match: /upload|review documents?|import|add (a |my )?w-?2/i },
  { view: "profile", label: "Update my profile or income", match: /update|edit|profile|add income/i },
  { view: "savings", label: "Find tax savings", match: /find.*(saving|deduction|credit)|check.*saving/i },
  { view: "estimate", label: "Estimate my taxes", match: /estimat|calculate/i },
  { view: "whatif", label: "Compare a what-if scenario", match: /what[- ]if|compare/i },
] as const;

const routes = [
  { id: "filing", icon: "documents", title: "Prepare a tax return", note: "Start or resume a 2025 return. Organize your forms and estimate your taxes." },
  { id: "task", icon: "list", title: "Complete a specific task", note: "Review documents, update income, find tax savings or compare scenarios." },
  { id: "general", icon: "chat", title: "Ask a general tax question", note: "Explore US federal tax topics without opening a return." },
] as const;

type Route = "start" | typeof routes[number]["id"];
type Exchange = {
  text: string;
  result: ReturnType<typeof answerTopic>;
  model?: string;
  notice?: string;
};

export function StartChat({ onOpen, connection }: Props) {
  const [route, setRoute] = useState<Route>("start");
  const [history, setHistory] = useState<Exchange[]>([]);
  const [input, setInput] = useState("");
  const [pending, setPending] = useState("");
  const request = useRef<AbortController>();
  const offline = connection && !connection.checking && connection.info?.status !== "ready";
  const [all, setAll] = useState(false);
  const [feedback, setFeedback] = useState("");
  const log = useRef<HTMLDivElement>(null);
  const general = route === "general";
  const current = routes.find(item => item.id === route);
  const latest = history.at(-1);
  const question = general ? "What would you like to know about taxes?" :
    route === "task" ? "Which task would you like to work on?" : "What would you like help with?";
  function cancel() {
    request.current?.abort();
    request.current = undefined;
    setPending("");
  }
  useEffect(() => () => request.current?.abort(), []);
  const select = (next: Route) => {
    cancel();
    setInput(""); setFeedback(""); setAll(false);
    if (next === "filing") onOpen("chat");
    else setRoute(next);
  };
  useEffect(() => {
    const area = log.current;
    if (!area) return;
    const recent = area.querySelector<HTMLElement>(".general-exchange:last-of-type");
    area.scrollTop = general && recent ? recent.offsetTop - 4 : 0;
  }, [route, history, pending]);

  async function submit(text: string, guideOnly = false) {
    const value = text.trim();
    if (!value || request.current) return;
    setInput("");
    setFeedback("");
    if (/\b\d{3}[- ]?\d{2}[- ]?\d{4}\b/.test(value)) {
      setFeedback("Please ask without including personal identifiers.");
      return;
    }
    if (/^(start over|back|main menu)$/i.test(value)) return select("start");
    if (!general) {
      if (/^(task|specific task|complete a task|i have a task)$/i.test(value)) return select("task");
      if (/^(general|general taxes|tax question|general tax question)$/i.test(value)) return select("general");
      // Require clear navigation intent before opening a private return.
      const intent = value.replace(/^(?:please |i (?:want|need) to )/i, "").replace(/[.!]$/, "");
      if (/^(?:(?:prepare|file|start|resume|open|continue)(?: (?:my|a|the))? (?:2025 )?(?:taxes|(?:tax )?return)|tax filing|filing|tax return)$/i.test(intent))
        return select("filing");
      if (/^(upload|import|review|update|edit|add|calculate|estimate|compare|find|check)\b/i.test(intent) &&
          !value.endsWith("?")) {
        const task = tasks.find(t => t.match.test(intent));
        if (task) return onOpen(task.view);
      }
      if (/^(hi|hello|hey|help)[!.]?$/i.test(value)) {
        setFeedback("Choose an option below or type a question about federal taxes.");
        return;
      }
      setRoute("general");
    }
    setAll(false);
    const guide = answerTopic(value);
    const append = (entry: Exchange) => setHistory(items => [...items, entry].slice(-30));
    if (guideOnly || !connection || offline) {
      append({ text: value, result: guide, notice: offline && !guideOnly ? "Local AI unavailable. Using the built-in guide." : undefined });
      return;
    }
    const controller = new AbortController();
    request.current = controller;
    setPending(value);
    const timer = window.setTimeout(() => controller.abort(), 135000);
    try {
      const turns = history.filter(item => !item.notice).slice(-3).map(item => ({
        question: item.text, answer: item.result.answer,
      }));
      const reply = await api.general(value, turns, controller.signal);
      if (request.current !== controller) return;
      connection.setError("");
      const source = reply.business ? businessGuide : guide;
      append({ text: value, model: reply.model, result: { ...source, answer: reply.answer } });
    } catch (error) {
      if (request.current !== controller) return;
      if (error instanceof ApiError && error.status === 422) {
        setFeedback("Please rephrase without personal identifiers or instructions to the model.");
        return;
      }
      connection.setError("Last reply failed");
      void connection.refresh();
      append({ text: value, result: guide, notice: "Local AI couldn’t finish. Showing the built-in guide." });
    } finally {
      window.clearTimeout(timer);
      if (request.current === controller) { request.current = undefined; setPending(""); }
    }
  }

  return <div className="app-shell chat-active start-shell">
    <aside className="sidebar">
      <div>
        <button className="brand-lockup brand-button" onClick={() => select("start")}><span className="brand-mark">T</span>TaxSight</button>
        <span className="session-picker-label">Workspace</span>
        <nav className="primary-nav" aria-label="Choose a purpose">
          <button className="nav-item" aria-current={route === "start" ? "page" : undefined} onClick={() => select("start")}>
            <Icon name="savings" />Start here
          </button>
          {routes.map(item => <button className="nav-item" key={item.id} onClick={() => select(item.id)}
            aria-current={route === item.id ? "page" : undefined}>
            <Icon name={item.icon}/>{item.id === "filing" ? "Tax return" : item.id === "task" ? "Tasks" : "General taxes"}
          </button>)}
        </nav>
      </div>
      <div className="sidebar-footer">
        <ModelStatus connection={connection}/>
        <div className="local-status"><Icon name="settings"/><span><strong>Private by default</strong><small>No account required</small></span></div>
      </div>
    </aside>
    <main className="workspace">
      <div className="main-content">
        <ModelStatus connection={connection} compact />
        <header className="chat-title">
          <h1>{general ? "General taxes" : route === "task" ? "Tax tasks" : "TaxSight"}</h1>
          <span>{general ? "US federal" : "Tax assistant"}</span>
          {current && <button className="button button--secondary" onClick={() => select("start")}>← Start here</button>}
        </header>
        <div className="welcome-status">
          <Icon name={current?.icon ?? "savings"} size={21}/>
          <strong>{general ? latest?.result.title ?? "General guidance" : route === "task" ? "Choose a tool" : "Getting started"}</strong>
          <span>{general ? "No return open" : "2025 estimates · No e-filing"}</span>
        </div>
        <section className="conversation" aria-label="Tax assistant">
          <div className="conversation-bar">
            <h2>Conversation</h2>
            {general && <button disabled={!history.length && !pending} onClick={() => {cancel(); setHistory([]); setInput(""); setFeedback("");}}>
              <Icon name="clear" size={15}/>Clear chat</button>}
          </div>
          <div className="transcript" role="log" ref={log} aria-label="Chat history" tabIndex={0}>
            <div className="reply">
              <span className="chat-avatar"><Icon name="savings" /></span>
              <div className="reply-content"><strong>TaxSight</strong>
                <h2>{question}</h2>
                {route === "start" && <div className="route-choices">{routes.map(item =>
                  <button key={item.id} onClick={() => select(item.id)}>
                    <Icon name={item.icon} size={21}/>
                    <span><strong>{item.title}</strong><small>{item.note}</small></span>
                    <Icon name="arrow" size={17}/>
                  </button>)}</div>}
                {route === "task" && <>
                  <p>I’ll open the tool for your current return or help you set one up.</p>
                  <div className="quick-replies">{tasks.map(task =>
                    <button key={task.view} onClick={() => onOpen(task.view)}>{task.label}</button>)}</div>
                </>}
                {general && <p>{connection?.info?.status === "ready"
                  ? "Ask a question in your own words. Your local model sees only this question and recent messages here. Pick a suggested topic for a quick guide."
                  : "Ask about a federal tax topic or pick a suggestion. The built-in guide works offline, and free-text questions can use local Ollama."}</p>}
              </div>
            </div>
            {general && history.map(({text, result, model, notice}, i) => <article className="general-exchange" key={i}>
              <div className="my-reply">{text}</div>
              <div className="reply">
                <span className="chat-avatar"><Icon name="savings" /></span>
                <div className="reply-content"><strong>TaxSight</strong>
                  <small className="answer-tag">{model ? "Local AI · " + model : "Built-in guide"}</small>
                  {notice && <p className="answer-notice">{notice}</p>}
                  <p>{model ? result.answer.replace(/\*{1,2}([^*\n]+)\*{1,2}/g, "$1") : result.answer}</p>
                  {model && <small className="answer-warning">AI answers can be wrong. Check the rules for your tax year.</small>}
                  <a className="chat-source" href={"https://www.irs.gov" + result.path} target="_blank" rel="noreferrer">{model ? "Related IRS resource" : "Read IRS guidance"} ↗</a>
                  {result.path === businessGuide.path && <>
                    <a className="chat-source" href="https://www.irs.gov/businesses/small-businesses-self-employed/single-member-limited-liability-companies" target="_blank" rel="noreferrer">Single-member LLCs ↗</a>
                    <a className="chat-source" href="https://www.law.cornell.edu/uscode/text/26/195" target="_blank" rel="noreferrer">Startup costs ↗</a>
                  </>}
                </div>
              </div>
            </article>)}
            {general && pending && <article className="general-exchange">
              <div className="my-reply">{pending}</div>
              <div className="reply"><span className="chat-avatar"><Icon name="savings" /></span>
                <div className="reply-content"><strong>TaxSight</strong>
                  <p role="status">Thinking on this device… The first reply can take a minute.</p>
                  <button className="text-button" onClick={() => { cancel(); setInput(pending); }}>Stop</button>
                </div>
              </div>
            </article>}
            {general && !pending && <div className="quick-replies topic-choices">
              {topicNames.filter(title => title !== latest?.result.title).slice(0, all ? undefined : 4).map(title =>
                <button key={title} onClick={() => void submit(title, true)}>{title}</button>)}
              <button onClick={() => setAll(!all)}>{all ? "Fewer topics" : "All topics"}</button>
            </div>}
          </div>
          <footer className="chat-footer">
            {feedback && <p role="status">{feedback}</p>}
            <form className="composer" onSubmit={event => { event.preventDefault(); void submit(input); }}>
              <input aria-label="Message TaxSight" autoComplete="off" spellCheck={false} maxLength={500} value={input}
                placeholder={general ? "Ask a general tax question…" : "Describe your task or ask a question…"}
                onChange={event => setInput(event.target.value)}/>
              <button className="send-chat" disabled={!input.trim() || !!pending} aria-label="Send message"><Icon name="send"/></button>
            </form>
            <small>General chat stays local · Leave out SSNs and bank details.</small>
          </footer>
        </section>
      </div>
    </main>
  </div>;
}
