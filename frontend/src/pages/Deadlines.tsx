import { useEffect, useState } from "react";
import * as api from "../api";
import type { Course, Deadline, DeadlineKind } from "../api";
import { dueWithin, pretty, relative } from "../time";

const EMPTY = { title: "", kind: "class_test" as DeadlineKind, course: "", due_at: "", notes: "" };

export default function Deadlines({ userId, onChange }: { userId: string; onChange: () => void }) {
  const [data, setData] = useState<api.Deadlines | null>(null);
  const [courses, setCourses] = useState<Course[]>([]);
  const [form, setForm] = useState(EMPTY);
  const [error, setError] = useState("");
  const [perm, setPerm] = useState(typeof Notification === "undefined" ? "unsupported" : Notification.permission);

  const load = () => api.getDeadlines(userId).then(setData).catch((e) => setError(e.message));
  useEffect(() => {
    load();
    api.getCatalog().then((c) => setCourses(c.courses)).catch(() => { /* the course list is optional */ });
  }, []);

  const changed = () => { load(); onChange(); };
  const act = (work: Promise<unknown>) => { setError(""); work.then(changed).catch((e) => setError(e.message)); };

  const add = (e: React.FormEvent) => {
    e.preventDefault();
    act(api.addDeadline(userId, { title: form.title, kind: form.kind, due_at: form.due_at,
      course: form.course || null, notes: form.notes.trim() || null }).then(() => setForm(EMPTY)));
  };

  if (!data) return <main className="page">{error ? <p className="error">{error}</p> : <p className="hint">Loading…</p>}</main>;
  const { now, kinds, deadlines } = data;
  const upcoming = deadlines.filter((d) => !d.done && d.due_at >= now);
  const soon = upcoming.filter((d) => dueWithin(d.due_at, now, 72));
  const later = upcoming.filter((d) => !dueWithin(d.due_at, now, 72));
  const past = deadlines.filter((d) => d.done || d.due_at < now).reverse();

  const row = (d: Deadline) => {
    const urgent = !d.done && dueWithin(d.due_at, now, 24);
    return (
      <li key={d.id} className={`deadline${d.done ? " done" : ""}${urgent ? " urgent" : ""}`}>
        <input type="checkbox" checked={d.done} onChange={(e) => act(api.setDeadlineDone(userId, d.id, e.target.checked))}
          title={d.done ? "Mark as not done" : "Mark as done"} />
        <div className="when">
          <b>{pretty(d.due_at).split(",")[0]}</b>
          <span>{pretty(d.due_at).split(",").slice(1).join(",").trim()}</span>
        </div>
        <div className="grow">
          <strong>{d.title}</strong>
          <div className="hint">
            <span className={`kind ${d.kind}`}>{kinds[d.kind]}</span>
            {d.course && <> · {d.course} {d.course_title}</>}
            {!d.done && d.due_at >= now && <> · <em>{relative(d.due_at, now)}</em></>}
            {d.notes && <> · {d.notes}</>}
            {d.created_via === "chat" && <> · added in chat</>}
          </div>
        </div>
        <button className="danger ghost" onClick={() => confirm(`Delete "${d.title}"?`) && act(api.deleteDeadline(userId, d.id))}>Delete</button>
      </li>
    );
  };

  return (
    <main className="page">
      <h2>Deadlines</h2>
      <p className="hint">Class tests, quizzes, exams and assignments. Add them here, or tell the chat
        (“CT 2 of CSE-2321 next Monday 10am”). Times are Dhaka time.</p>

      <form className="card form" onSubmit={add}>
        <label className="grow">Title
          <input required maxLength={120} value={form.title} placeholder="e.g. CT 2 Data Structures"
            onChange={(e) => setForm({ ...form, title: e.target.value })} />
        </label>
        <label>Type
          <select value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value as DeadlineKind })}>
            {Object.entries(kinds).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
        <label className="grow">Course (optional)
          <select value={form.course} onChange={(e) => setForm({ ...form, course: e.target.value })}>
            <option value="">None</option>
            {courses.map((c) => <option key={c.code} value={c.code}>{c.code} {c.title}</option>)}
          </select>
        </label>
        <label>Date and time
          <input required type="datetime-local" value={form.due_at} onChange={(e) => setForm({ ...form, due_at: e.target.value })} />
        </label>
        <label className="grow">Notes (optional)
          <input maxLength={300} value={form.notes} placeholder="syllabus, room…" onChange={(e) => setForm({ ...form, notes: e.target.value })} />
        </label>
        <button className="primary">Add</button>
      </form>
      {error && <p className="error">{error}</p>}

      {perm === "default" && (
        <p className="hint">
          <button className="linkish" onClick={() => Notification.requestPermission().then(setPerm)}>Turn on browser reminders</button>{" "}
          — they appear within 24 hours of a deadline, only while UniMate is open in a tab.
        </p>
      )}
      {perm === "granted" && <p className="hint">Browser reminders are on (while UniMate is open in a tab).</p>}

      <h3>Next 3 days</h3>
      <ul className="deadlines">{soon.length ? soon.map(row) : <li className="empty">Nothing due in the next 3 days.</li>}</ul>
      <h3>Later</h3>
      <ul className="deadlines">{later.length ? later.map(row) : <li className="empty">No later deadlines.</li>}</ul>
      {past.length > 0 && (<><h3>Done or past</h3><ul className="deadlines">{past.map(row)}</ul></>)}
    </main>
  );
}
