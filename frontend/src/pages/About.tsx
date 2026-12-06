import { useEffect, useState } from "react";
import * as api from "../api";

const EXAMPLES = [
  "Can I take CSE-3631 next semester?",
  "How many credits do I still need, and in which categories?",
  "Make me a lighter plan, at most 15 credits a semester.",
  "What happens if my attendance is below 70%?",
  "Can I transfer credits from another university?",
  "I have a quiz in Computer Networks on the 15th at 2pm. What else is due this week?",
  "আমার CGPA কত?",
];

export default function About() {
  const [data, setData] = useState<api.About | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { api.getAbout().then(setData).catch((e) => setError(e.message)); }, []);

  if (error) return <main className="page"><p className="error">{error}</p></main>;
  if (!data) return <main className="page"><p className="hint">Loading…</p></main>;

  return (
    <main className="page">
      <h2>About {data.name}</h2>
      <p>An agentic academic advisor for {data.for}. It plans with tools that apply the curriculum and the rules in
        code, checks every plan before showing it, and cites the official IIUC pages.</p>

      <div className="grid">
        <div className="card"><h4>What it can do</h4><ul>{data.can_do.map((t) => <li key={t}>{t}</li>)}</ul></div>
        <div className="card"><h4>What it cannot do</h4><ul>{data.cannot_do.map((t) => <li key={t}>{t}</li>)}</ul></div>
      </div>

      <h3>Questions you can ask</h3>
      <ul>{EXAMPLES.map((q) => <li key={q}>{q}</li>)}</ul>

      <h3>Where the answers come from</h3>
      <table>
        <thead><tr><th>Id</th><th>Document</th><th>Covers</th></tr></thead>
        <tbody>
          {data.sources.map((s) => (
            <tr key={s.doc_id}>
              <td>{s.doc_id}</td>
              <td><a href={s.url} target="_blank" rel="noreferrer">{s.title}</a></td>
              <td>{s.about}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <h3>Known gaps in the data</h3>
      <ul>{data.catalog_notes.map((n) => <li key={n}>{n}</li>)}</ul>
      <p className="hint">Always confirm a plan with your academic advisor before registering.</p>
    </main>
  );
}
