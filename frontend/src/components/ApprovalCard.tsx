import { useState } from "react";
import { GRADES } from "../api";
import type { Grade, ProfileChange } from "../api";

type Props = {
  change: ProfileChange;
  error: string | null;
  busy: boolean;
  onDecide: (action: "approve" | "edit" | "reject", change?: ProfileChange) => void;
};

const num = (v: string) => (v.trim() === "" ? null : Number(v));

export default function ApprovalCard({ change, error, busy, onDecide }: Props) {
  const [form, setForm] = useState<ProfileChange>(change);
  const edited = JSON.stringify(form) !== JSON.stringify(change);
  const setGrade = (i: number, patch: Partial<{ course: string; grade: Grade }>) =>
    setForm({ ...form, grades: form.grades.map((g, j) => (j === i ? { ...g, ...patch } : g)) });

  return (
    <div className="approval">
      <h3>Save this to your record?</h3>
      <p className="hint">Nothing is saved until you approve. Check the course codes and grades.</p>
      {error && <p className="error">{error}</p>}

      {form.grades.map((g, i) => (
        <div className="row" key={i}>
          <label>Course<input value={g.course} onChange={(e) => setGrade(i, { course: e.target.value.toUpperCase() })} /></label>
          <label>Grade
            <select value={g.grade} onChange={(e) => setGrade(i, { grade: e.target.value as Grade })}>
              {GRADES.map((x) => <option key={x}>{x}</option>)}
            </select>
          </label>
          <button className="danger small-btn" title="Leave this course out"
            onClick={() => setForm({ ...form, grades: form.grades.filter((_, j) => j !== i) })}>✕</button>
        </div>
      ))}
      {form.remove.length > 0 && <p>Remove from the record: <strong>{form.remove.join(", ")}</strong></p>}

      <div className="row">
        <label>Last semester GPA
          <input type="number" step="0.01" min="0" max="4" value={form.last_gpa ?? ""}
            onChange={(e) => setForm({ ...form, last_gpa: num(e.target.value) })} />
        </label>
        <label>Admitted (e.g. Autumn 2022)
          <input value={form.admitted ?? ""} onChange={(e) => setForm({ ...form, admitted: e.target.value || null })} />
        </label>
        <label>Semesters done
          <input type="number" min="0" max="14" value={form.semesters_done ?? ""}
            onChange={(e) => setForm({ ...form, semesters_done: num(e.target.value) })} />
        </label>
      </div>
      {(form.name !== null || form.goal !== null) && (
        <div className="row">
          <label>Name<input value={form.name ?? ""} onChange={(e) => setForm({ ...form, name: e.target.value || null })} /></label>
          <label>Goal<input value={form.goal ?? ""} onChange={(e) => setForm({ ...form, goal: e.target.value || null })} /></label>
        </div>
      )}

      <div className="buttons">
        <button className="primary" disabled={busy || edited || !!error} onClick={() => onDecide("approve")}>Approve</button>
        <button disabled={busy || !edited} onClick={() => onDecide("edit", form)}>Edit &amp; approve</button>
        <button className="danger" disabled={busy} onClick={() => onDecide("reject")}>Reject</button>
      </div>
    </div>
  );
}
