import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { TOOL_NAMES } from "../api";
import type { Citation, Turn, Verification } from "../api";

export type Msg = { role: "user" | "assistant"; text: string } & Turn;

const Rich = ({ text }: { text: string }) => <ReactMarkdown remarkPlugins={[remarkGfm]}>{text}</ReactMarkdown>;

function VerifyBadge({ v }: { v: Verification }) {
  const [open, setOpen] = useState(false);
  const fixed = v.revisions ? ` after ${v.revisions} revision${v.revisions > 1 ? "s" : ""}` : "";
  return (
    <div className="verify">
      <button className={`badge ${v.ok ? "ok" : "bad"}`} onClick={() => setOpen(!open)}>
        {v.ok ? `✓ Plan verified against the rules${fixed}` : `✗ ${v.violations.length} rule problem(s) left`}
      </button>
      {open && (
        <ul className="small">
          {v.violations.map((x, i) => <li key={i} className="error">{x.term}: {x.message} ({x.rule})</li>)}
          {v.warnings.map((x, i) => <li key={`w${i}`}>{x.term}: {x.message}</li>)}
          {v.loads.map((x) => <li key={x.term}>{x.term}: {x.load_credits} CH of {x.limit} CH allowed</li>)}
          <li>{v.completes_required_courses ? "Completes every required course." : `Still missing after this plan: ${v.still_missing.length} course(s).`}</li>
        </ul>
      )}
    </div>
  );
}

export default function Message({ msg }: { msg: Msg }) {
  const [open, setOpen] = useState<Citation | null>(null);
  const [showSteps, setShowSteps] = useState(false);
  const cls = `bubble ${msg.role}${msg.status === "refused" ? " refusal" : ""}`;

  if (msg.role === "user") return <div className={cls}><p>{msg.text}</p></div>;
  return (
    <div className={cls}>
      <div className="rich"><Rich text={msg.text} /></div>

      {msg.plan && msg.plan.length > 0 && (
        <div className="plan">
          {msg.plan.map((t) => (
            <details key={t.term} open={msg.plan!.length <= 2}>
              <summary><strong>{t.term}</strong> · {t.load_credits} CH load · {t.courses.length} courses</summary>
              <table>
                <tbody>
                  {t.courses.map((c) => <tr key={c.code}><td>{c.code}</td><td>{c.title}</td><td>{c.credits}</td></tr>)}
                </tbody>
              </table>
            </details>
          ))}
        </div>
      )}
      {msg.verification && <VerifyBadge v={msg.verification} />}
      {msg.record_changed && <a className="link" href="#/record">Open My Record →</a>}
      {msg.deadlines_changed && <a className="link" href="#/deadlines">Open Deadlines →</a>}

      {msg.citations && msg.citations.length > 0 && (
        <div className="chips">
          {msg.citations.map((c) => (
            <button key={c.chunk_id} className={`chip${open?.chunk_id === c.chunk_id ? " active" : ""}`}
              onClick={() => setOpen(open?.chunk_id === c.chunk_id ? null : c)}>
              [{c.doc_id} · {c.section.slice(0, 40)}]
            </button>
          ))}
        </div>
      )}
      {open && (
        <blockquote className="chunk">
          <strong>{open.doc_title}</strong> · {open.section} · <a href={open.url} target="_blank" rel="noreferrer">source</a>
          <div className="rich"><Rich text={open.text} /></div>
        </blockquote>
      )}

      {msg.steps && msg.steps.length > 0 && (
        <div className="meta">
          <button className="linkish" onClick={() => setShowSteps(!showSteps)}>
            {showSteps ? "Hide" : "Show"} the agent's steps ({msg.steps.length})
          </button>
          {msg.confidence != null && ` · confidence ${msg.confidence.toFixed(2)}`}
          {showSteps && (
            <ol className="steps">
              {msg.steps.map((s, i) => (
                <li key={i}><strong>{TOOL_NAMES[s.tool] ?? s.tool}</strong> <code>{JSON.stringify(s.args)}</code><br />{s.summary}</li>
              ))}
            </ol>
          )}
        </div>
      )}
    </div>
  );
}
