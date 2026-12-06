import { useEffect, useMemo, useState } from "react";
import * as api from "../api";
import type { Catalog } from "../api";

// The CSE curriculum as the agent's tools see it: credits, semester, prerequisites, and what each course unlocks.
export default function Courses() {
  const [data, setData] = useState<Catalog | null>(null);
  const [error, setError] = useState("");
  const [q, setQ] = useState("");
  useEffect(() => { api.getCatalog().then(setData).catch((e) => setError(e.message)); }, []);

  const unlocks = useMemo(() => {
    const out: Record<string, string[]> = {};
    for (const c of data?.courses ?? []) for (const p of c.prerequisites) (out[p] ??= []).push(c.code);
    return out;
  }, [data]);

  if (error) return <main className="page"><p className="error">{error}</p></main>;
  if (!data) return <main className="page"><p className="hint">Loading…</p></main>;

  const needle = q.trim().toLowerCase();
  const shown = data.courses.filter((c) => !needle || `${c.code} ${c.title}`.toLowerCase().includes(needle));

  return (
    <main className="page">
      <h2>Courses</h2>
      <p className="hint">{data.program}, {data.university}. {data.courses.length} courses copied
        from <a href={data.source} target="_blank" rel="noreferrer">the curriculum page</a> on {data.fetched}.</p>
      <input className="search" placeholder="Search by code or title" value={q} onChange={(e) => setQ(e.target.value)} />
      <table>
        <thead><tr><th>Code</th><th>Title</th><th>CH</th><th>Sem.</th><th>Needs</th><th>Unlocks</th></tr></thead>
        <tbody>
          {shown.map((c) => (
            <tr key={c.code}>
              <td>{c.code}</td>
              <td>{c.title}<br /><span className="hint">{data.categories[c.category] ?? c.category}</span></td>
              <td>{c.credits}</td>
              <td>{c.semester}</td>
              <td>{c.prerequisites.join(", ") || "–"}</td>
              <td>{(unlocks[c.code] ?? []).join(", ") || "–"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <h3>Notes on this data</h3>
      <ul>{data.notes.map((n) => <li key={n}>{n}</li>)}</ul>
    </main>
  );
}
