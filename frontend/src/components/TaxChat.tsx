import { useEffect, useRef, useState, type ReactNode } from "react";
import { filingStatus, findQuestion, nextPrompt, parseMoney, pendingItems, stateCode, summary, w2Fields, type Draft } from "../lib/chat";
import { EMPTY_W2 } from "../lib/profile";
import { formatCurrency } from "../lib/format";
import type { CalculationMode, ReturnDetail, SavingsDecision, TaxProfile, ViewName, WhatIfResult } from "../types";
import { ChatStatus } from "./ChatStatus";
import { Icon } from "./Icon";
import { Impact } from "./Savings";

interface Props {
  detail: ReturnDetail;
  active: boolean;
  mode: CalculationMode;
  busy: boolean;
  onView: (view: ViewName) => void;
  onProfile: (profile: TaxProfile) => Promise<void>;
  onAnswer: (id: string, answer: SavingsDecision, amount?: number) => Promise<void>;
  onPreview: (changes: Record<string, string | number>) => Promise<WhatIfResult>;
  onCalculate: () => Promise<boolean>;
}

type Message = { from: "me" | "assistant"; text: string };

function Reply({ children }: { children: ReactNode }) {
  return <div className="reply">
    <span className="chat-avatar"><Icon name="savings" size={20}/></span>
    <div className="reply-content"><strong>TaxSight</strong>{children}</div>
  </div>;
}

function welcome(detail: ReturnDetail) {
  const name = detail.profile.personal_info.first_name;
  return detail.readiness.ready_to_calculate
    ? `Welcome back${name ? ", " + name : ""}. Here’s what I have on file.\n${summary(detail)}`
    : "Let’s build your estimate one question at a time. I’ll save your profile answers on this device and look for tax savings along the way.";
}

export function TaxChat({ detail, active, mode, busy, onView, onProfile, onPreview, onAnswer, onCalculate }: Props) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [note, setNote] = useState("");
  const [verified, setVerified] = useState(false);
  const [draft, setDraft] = useState<Draft>();
  const [working, setWorking] = useState("");
  const transcript = useRef<HTMLDivElement>(null);
  const composer = useRef<HTMLInputElement>(null);
  const { profile, savings, readiness } = detail;
  const prompt = nextPrompt(detail, draft);
  const { key, question: q } = prompt;
  const preview = draft?.type === "saving" ? draft.preview : undefined;
  const locked = busy || !!working;
  const opening = messages.length ? "" : welcome(detail);
  const liveText = [opening, note, prompt.text].filter(Boolean).join("\n\n");

  // Keep chat in memory across tool visits. Never reuse a draft after another
  // editor, estimate or calculation mode changes the basis of a comparison.
  useEffect(() => {
    setDraft(undefined);
    setVerified(false);
    setInput("");
    if (!active && messages.length) setNote("I’ve updated the questions using your current return.");
  }, [detail, mode]);

  useEffect(() => {
    const log = transcript.current;
    if (!active || !log) return;
    // Keep a long reply readable from its first line, especially on phones.
    const latest = log.lastElementChild as HTMLElement | null;
    log.scrollTop = latest ? Math.min(log.scrollHeight - log.clientHeight, latest.offsetTop - 8) : 0;
  }, [active, messages, working, detail, draft]);

  function record(reply: string, response = "", next?: Draft) {
    setMessages(previous => [...previous,
      { from: "assistant" as const, text: liveText },
      { from: "me" as const, text: reply },
    ].slice(-100));
    setNote(response);
    setInput("");
    setVerified(false);
    setDraft(next);
    if (composer.current && !window.matchMedia?.("(pointer: coarse)").matches) composer.current.focus({ preventScroll: true });
  }

  function chooseTopic(id: string) {
    const item = savings.find(question => question.id === id);
    if (item) record(item.title, item.reason, { type: "saving", id, step: "ask" });
  }

  function clear() {
    if (!window.confirm("Clear this chat and any unsaved drafts? Saved return details will stay in place.")) return;
    setMessages([]); setInput(""); setDraft(undefined); setNote(""); setVerified(false);
  }

  async function respond(text: string, confirmAmount = false) {
    const reply = text.trim();
    if (!reply || locked) return;
    const lower = reply.toLowerCase().replace(/[.!?]+$/, "");
    const explain = (answer: string) => record(reply, answer, draft);
    const view = (target: ViewName) => { setInput(""); onView(target); };
    const person = profile.personal_info;
    const savePersonal = async (update: Partial<typeof person>, value: string) => {
      setWorking("Saving your answer…");
      await onProfile({ ...profile, personal_info: { ...person, ...update } });
      record(reply, `Saved · ${value}`);
    };
    try {
      if (/\b\d{3}[- ]?\d{2}[- ]?\d{4}\b/.test(reply)) {
        setInput("");
        record("[Number omitted]", "Please leave out Social Security numbers. Use the profile form for large amounts.", draft);
        return;
      }
      if (/\bpending\b|what.*(left|next|missing|status)|^status$/.test(lower)) {
        const pending = pendingItems(detail);
        return explain(pending.length ? pending.join("\n") : "All current steps are complete.");
      }
      if (/^(help|hello|hi|hey)$|what can you do/.test(lower)) {
        return explain("I’m a guided assistant. Answer the current question, or try “What’s pending?”, “Show my profile”, “Upload documents” or “Estimate my tax”. I can’t answer general tax law questions.");
      }
      if (/^(show my profile|summary|what do you know|my profile)$/.test(lower)) return explain(summary(detail));
      if (/^(edit profile|profile|add dependents|other income|change filing status)$/.test(lower)) return view("profile");
      if (/^(upload|add|review|open|show|attach|import) (my |a )?(documents?|files?|w-?2)$|^documents$/.test(lower)) return view("documents");
      if (/what[- ]if|compare scenario/.test(lower)) return view("whatif");
      if (lower === "view estimate") return view("estimate");
      if (lower === "cancel" || lower === "back") {
        const back = lower === "back" && q ? { type: "saving" as const, id: q.id, step: "ask" as const } : undefined;
        return record(reply, "Draft discarded. Your saved figures are unchanged.", back);
      }
      if (lower === "i moved states" || /multiple states|part.year|moved (to|from)/.test(lower)) {
        return explain("TaxSight can’t allocate part-year or multiple-state income. Don’t select a full-year state to work around this. You can still organize documents here.");
      }
      if (/\b(estimate|calculate|refund|owe)\b/.test(lower) && key !== "confirm") {
        if (draft?.type === "w2") return explain("Finish or cancel the W-2 first.");
        if (!readiness.ready_to_calculate) return explain(readiness.blockers.join("\n"));
        if (detail.latest_estimate) return view("estimate");
        if (!/^(create estimate|calculate|estimate|calculate now|estimate my tax)$/.test(lower))
          return explain("Your return is ready. Choose Create estimate above to calculate federal and state balances.");
        setWorking("Calculating your estimate…");
        if (await onCalculate()) record(reply, "Your updated federal and state balances are above. Open View estimate for the breakdown and any limitations.");
        return;
      }
      if (key === "filing") {
        const status = filingStatus(reply);
        if (status) return await savePersonal({ filing_status: status[0] }, status[1]);
      }
      if (key === "age") {
        const age = Number(/^(?:i am |i'm |i’m )?(\d{1,3})(?: years old)?$/.exec(lower)?.[1]);
        if (age > 0 && age <= 125) return await savePersonal({ age }, `Age ${age}`);
      }
      if (key === "residence") {
        const state = stateCode(reply);
        if (state) return await savePersonal({ state_of_residence: state }, state);
      }
      if ((key === "income" && /^(enter a w-2|w-?2|add w-?2)$/.test(lower)) ||
          (key === "saveW2" && lower === "start over")) {
        return record(reply, "Use one form at a time. I’ll ask you to confirm the figures together.", { type: "w2", data: EMPTY_W2, index: 0 });
      }
      if (draft?.type === "w2") {
        if (key === "saveW2") {
          if (lower !== "save w-2") return explain("Choose Save W-2, Start over or Cancel.");
          setWorking("Saving W-2…");
          await onProfile({ ...profile, income: { ...profile.income, w2s: [...profile.income.w2s, draft.data] } });
          return record(reply, "W-2 saved. Add other income and dependents in Profile if needed.");
        }
        if (key === "state") {
          if (lower === "no state entries") return record(reply, "", { ...draft, index: w2Fields.length });
          const state = stateCode(reply);
          if (!state) return explain("Use the code shown on your form.");
          if (state !== person.state_of_residence)
            return explain("This differs from your home state. Multiple-state returns aren’t supported. Check your form or cancel this draft.");
          return record(reply, "", { ...draft, index: draft.index + 1, data: { ...draft.data, state } });
        }
        const amount = parseMoney(reply);
        if (amount === null || (key === "wages" && amount === 0)) return explain("Enter a dollar amount with up to two decimal places. Use Profile for a zero-wage form.");
        return record(reply, "", { ...draft, index: draft.index + 1, data: { ...draft.data, [key]: amount } });
      }
      if (/^(find tax savings|savings|deductions|how can i save.*|tax savings)$/.test(lower))
        return readiness.ready_to_calculate ? view("savings") : explain("Savings questions appear as soon as your profile and income are ready.");
      if (q && (lower === "why this question" || lower === "why" || lower === "explain")) return explain(q.reason + " " + q.guidance);
      const requested = lower === "continue review" ? savings.find(item => item.answer === "follow_up") : findQuestion(reply, savings);
      if (requested && !confirmAmount && key !== "confirm") {
        return record(reply, requested.reason, { type: "saving", id: requested.id, step: "ask" });
      }
      if (q) {
        if (key === "ask" && /^(yes|y|yeah|yes i did)$/.test(lower))
          return record(reply, "", {type: "saving", id: q.id, step: "yes"});
        if ((key === "amount" || key === "confirm") && !confirmAmount && /^(\$|\d)/.test(reply)) {
          const amount = parseMoney(reply);
          if (!amount || (q.maximum && amount > q.maximum))
            return record(reply, "Enter a positive amount within the limit, with up to two decimal places.", { type: "saving", id: q.id, step: "yes" });
          setWorking("Comparing both estimates…");
          const result = await onPreview({ savings_id: q.id, savings_amount: amount });
          return record(reply, "", {type: "saving", id: q.id, step: "yes", amount, preview: result});
        }
        let answer: SavingsDecision | undefined;
        if (key === "ask" && /^(no|n|nope)$/.test(lower)) answer = "no";
        if (/^(skip|later|review later|not sure|i don’t know|i don't know)$/.test(lower)) answer = "follow_up";
        if (key === "check" && lower === "already checked") answer = "checked";
        if (key === "confirm" && confirmAmount && preview && verified && !input.trim()) answer = "apply";
        if (answer) {
          const amount = answer === "apply" && draft?.type === "saving" ? draft.amount : undefined;
          setWorking("Saving your answer…");
          await onAnswer(q.id, answer, amount);
          return record(reply, answer === "apply" ? `Saved ${formatCurrency(amount, 2)}. Recalculate to update the estimate.` :
            answer === "follow_up" ? `I’ve set aside “${q.title}” for later.` : "Got it.");
        }
      }
      explain("I couldn’t match that to the current step. Try one of the choices below or type “help”.");
    } catch {
      // App reports API errors. Retain the current question and draft for a retry.
      setNote("I couldn’t finish that step. Check the details and try again.");
    } finally { setWorking(""); }
  }

  return <div className="tax-chat" hidden={!active}>
    <ChatStatus detail={detail} topic={prompt.topic} busy={locked} onView={onView}
      onCalculate={() => void respond("Create estimate")} onTopic={chooseTopic}
      hasDraft={draft?.type === "w2" || !!preview || !!input.trim()} />
    <section className="conversation" aria-label="Guided conversation">
      <div className="conversation-bar">
        <h2>Conversation</h2>
        <button disabled={locked || (!messages.length && !input)} onClick={clear}><Icon name="clear" size={15}/>Clear chat</button>
      </div>
      <div className="transcript" role="log" aria-label="Chat history" tabIndex={0} ref={transcript}>
        {messages.map((message, i) => message.from === "me"
          ? <div key={i} className="my-reply"><span className="sr-only">You </span>{message.text}</div>
          : <Reply key={i}><p>{message.text}</p></Reply>)}
        <Reply>
          {opening && <p>{opening}</p>}
          {note && <p>{note}</p>}
          <p className="current-question">{prompt.text}</p>
          {q && <a className="chat-source" href={q.source} target="_blank" rel="noreferrer">IRS guidance ↗</a>}
          {preview && <>
            <Impact result={preview}/>
            <label className="consent-row"><input type="checkbox" checked={verified} disabled={locked || !!input.trim()}
              onChange={e => setVerified(e.target.checked)} />
              I verified the amount and eligibility and haven’t included it elsewhere.</label>
            <button className="button button--primary" disabled={!verified || locked || !!input.trim()}
              onClick={() => void respond(`Save ${formatCurrency(draft?.type === "saving" ? draft.amount : 0, 2)} to profile`, true)}>Save to profile</button>
          </>}
          <div className="quick-replies">
            {prompt.choices.map(choice => <button key={choice} disabled={locked} onClick={() => void respond(choice)}>{choice}</button>)}
          </div>
          {locked && <p role="status">{working || "Working…"}</p>}
        </Reply>
      </div>
      <footer className="chat-footer">
        <form className="composer" onSubmit={e => { e.preventDefault(); void respond(input); }}>
          <button type="button" disabled={locked} title="Open document upload" aria-label="Open document upload" onClick={() => onView("documents")}><Icon name="clip" /></button>
          <input aria-label="Message TaxSight" ref={composer} value={input} readOnly={locked} autoComplete="off" spellCheck={false}
            maxLength={500} onChange={e => {setInput(e.target.value); setVerified(false);}}
            placeholder={prompt.hint ?? "Reply or ask what’s pending…"} />
          <button className="send-chat" type="submit" disabled={locked || !input.trim()} aria-label="Send message"><Icon name="send" /></button>
        </form>
        <small>Guided chat · {mode === "local" ? "Local calculations" : "External calculations by consent"} · Leave out SSNs and bank details.</small>
      </footer>
    </section>
  </div>;
}
