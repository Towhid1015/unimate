import { useEffect, useRef, useState } from "react";
import * as api from "../api";
import type { Pending } from "../api";
import ApprovalCard from "../components/ApprovalCard";
import Message, { type Msg } from "../components/Message";
import MicButton from "../components/MicButton";

const STARTERS = [
  "Can I take Computer Algorithms (CSE-2421) next semester?",
  "How many credit hours can I register next semester?",
  "Make me a plan to graduate, starting next semester.",
  "If I got a C in a course, can I retake it to improve the grade?",
  "I got A- in CSE-2321 and my last semester GPA was 3.4",
  "I have CT 2 of Data Structures next Monday at 10am",
];

// The conversation id lives in the browser; the conversation itself lives on the server.
const savedThread = () => { try { return localStorage.getItem("thread"); } catch { return null; } };
const saveThread = (id: string | null) => {
  try { id ? localStorage.setItem("thread", id) : localStorage.removeItem("thread"); } catch { /* no storage */ }
};

export default function Chat({ userId, onDeadlinesChanged }: { userId: string; onDeadlinesChanged: () => void }) {
  const [threadId, setThreadId] = useState<string | null>(savedThread());
  const [messages, setMessages] = useState<Msg[]>([]);
  const [pending, setPending] = useState<Pending | null>(null);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const bottom = useRef<HTMLDivElement>(null);
  const typedBeforeSpeaking = useRef("");

  // On load: reopen the saved thread, including a request still waiting for approval (it comes from the server).
  useEffect(() => {
    const id = savedThread();
    if (!id) return;
    api.getThread(id)
      .then((t) => { setMessages(t.messages); setPending(t.pending); })
      .catch(() => { saveThread(null); setThreadId(null); });
  }, []);

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth" });   // no `return`: React would treat it as cleanup
  }, [messages, pending]);

  const show = (r: api.ChatReply) => {
    setThreadId(r.thread_id);
    saveThread(r.thread_id);
    if (r.status === "awaiting_approval" && r.change) {
      setPending({ change: r.change, error: r.error ?? null });
      return;
    }
    setPending(null);
    setMessages((m) => [...m, { role: "assistant", text: r.answer ?? "", status: r.status, citations: r.citations,
      confidence: r.confidence, tools: r.tools, steps: r.steps, plan: r.plan, verification: r.verification,
      record_changed: r.record_changed, deadlines_changed: r.deadlines_changed }]);
    if (r.deadlines_changed) onDeadlinesChanged();
  };

  const guard = async (work: () => Promise<void>) => {
    setBusy(true);
    setError("");
    try { await work(); } catch (e) { setError(e instanceof Error ? e.message : "Something went wrong"); } finally { setBusy(false); }
  };

  const send = (text = input) => {
    text = text.trim();
    if (!text || busy || pending) return;
    setInput("");
    setMessages((m) => [...m, { role: "user", text }]);
    guard(async () => show(await api.chat(userId, text, threadId ?? undefined)));
  };

  const decide = (action: "approve" | "edit" | "reject", change?: api.ProfileChange) =>
    guard(async () => show(await api.resume(threadId!, action, change)));

  const clearChat = () => {
    setThreadId(null);
    saveThread(null);
    setMessages([]);
    setPending(null);
    setInput("");
    setError("");
  };

  const locked = busy || pending !== null;
  return (
    <main className="chat">
      <div className="messages">
        {messages.length === 0 && (
          <div className="welcome">
            <h2>Plan your IIUC CSE degree</h2>
            <p className="hint">Ask in English or Bangla. Add your grades on <a href="#/record">My Record</a> first for
              answers about you. Rules come from the official IIUC pages, with the section.</p>
            <div className="starters">
              {STARTERS.map((s) => <button key={s} className="starter" disabled={locked} onClick={() => send(s)}>{s}</button>)}
            </div>
          </div>
        )}
        {messages.map((m, i) => <Message key={i} msg={m} />)}
        {pending && <ApprovalCard key={JSON.stringify(pending)} change={pending.change} error={pending.error} busy={busy} onDecide={decide} />}
        {busy && <p className="hint">Thinking… the agent checks the rules with its tools; a plan can take up to a minute.</p>}
        {error && <p className="error">{error}</p>}
        <div ref={bottom} />
      </div>
      <form className="composer" onSubmit={(e) => { e.preventDefault(); send(); }}>
        <button type="button" onClick={clearChat} disabled={busy} title="Clear chat messages and start a fresh conversation">
          Clear chat
        </button>
        <input value={input} onChange={(e) => setInput(e.target.value)} placeholder="Ask about courses, credits, plans, IIUC rules or your deadlines…"
          disabled={locked} maxLength={1000} />
        <MicButton disabled={locked}
          onStart={() => { typedBeforeSpeaking.current = input; setError(""); }}
          onTranscript={(t) => setInput(`${typedBeforeSpeaking.current} ${t}`.trim())}
          onError={setError} />
        <button className="primary" disabled={locked || !input.trim()}>Send</button>
      </form>
    </main>
  );
}
