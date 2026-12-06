import { useEffect, useMemo, useState } from "react";
import * as api from "../api";
import { GRADES } from "../api";
import type { Course, Grade, Profile, StudentRecord } from "../api";

// The student's academic record: grades per course, last GPA, admission term. The agent's tools read it.
export default function Record({ userId }: { userId: string }) {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [courses, setCourses] = useState<Course[]>([]);
  const [form, setForm] = useState<StudentRecord | null>(null);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    Promise.all([api.getProfile(userId), api.getCatalog()])
      .then(([p, c]) => { setProfile(p); setForm(p.record); setCourses(c.courses); })
      .catch((e) => setError(e.message));
  }, [userId]);

  const bySemester = useMemo(() => {
    const groups: Record<number, Course[]> = {};
    for (const c of courses) (groups[c.semester] ??= []).push(c);
    return groups;
  }, [courses]);

  if (error && !form) return <main className="page"><p className="error">{error}</p></main>;
  if (!form || !profile) return <main className="page"><p className="hint">Loading…</p></main>;

  const dirty = JSON.stringify(form) !== JSON.stringify(profile.record);
  const setGrade = (code: string, grade: Grade | "") => {
    const grades = { ...form.grades };
    if (grade) grades[code] = grade; else delete grades[code];
    setForm({ ...form, grades });
  };
  const save = () => {
    setError(""); setSaved(false);
    api.saveProfile(userId, form)
      .then((p) => { setProfile(p); setForm(p.record); setSaved(true); })
      .catch((e) => setError(e.message));
  };
  const c = profile.credits;

  return (
    <main className="page">
      <h2>My Record</h2>
      <p className="hint">Stored on this computer's UniMate server under an anonymous id. Only the grades you enter here or
        approve in chat are used. This is not your IIUC portal record.</p>

      <div className="grid stats">
        <div className="card"><h4>Credits</h4><b>{c.earned_credits}</b> of {c.required_credits} CH earned<br />
          <span className="hint">{c.remaining_credits} CH to go</span></div>
        <div className="card"><h4>CGPA</h4><b>{c.cgpa ?? "–"}</b><br />
          <span className="hint">{c.graduation_cgpa_needed.toFixed(2)} needed to graduate</span></div>
        <div className="card"><h4>Next semester limit</h4><b>{c.next_semester_load.max_credits} CH</b><br />
          <span className="hint">{c.next_semester_load.gpa == null ? "add your last GPA" : c.next_semester_load.band} ({c.next_semester_load.ref})</span></div>
        <div className="card"><h4>To retake</h4>{c.courses_to_retake.length ? c.courses_to_retake.join(", ") : "none"}</div>
      </div>

      <h3>About you</h3>
      <div className="form">
        <label className="grow">Name<input value={form.name ?? ""} onChange={(e) => setForm({ ...form, name: e.target.value || null })} /></label>
        <label>Admitted<input placeholder="Autumn 2022" value={form.admitted ?? ""}
          onChange={(e) => setForm({ ...form, admitted: e.target.value || null })} /></label>
        <label>Semesters done<input type="number" min="0" max="14" value={form.semesters_done ?? ""}
          onChange={(e) => setForm({ ...form, semesters_done: e.target.value === "" ? null : Number(e.target.value) })} /></label>
        <label>Last semester GPA<input type="number" step="0.01" min="0" max="4" value={form.last_gpa ?? ""}
          onChange={(e) => setForm({ ...form, last_gpa: e.target.value === "" ? null : Number(e.target.value) })} /></label>
        <label className="grow">Goal<input placeholder="graduate by Autumn 2028" value={form.goal ?? ""}
          onChange={(e) => setForm({ ...form, goal: e.target.value || null })} /></label>
      </div>

      <div className="savebar">
        <button className="primary" disabled={!dirty} onClick={save}>Save record</button>
        {dirty && <span className="hint">Unsaved changes</span>}
        {saved && !dirty && <span className="hint">Saved.</span>}
        {error && <span className="error">{error}</span>}
      </div>

      <h3>Courses you can take now</h3>
      <p>{profile.eligible_now.length ? profile.eligible_now.join(", ") : "none: add your grades below"}</p>

      <h3>Credits by category</h3>
      <table>
        <thead><tr><th>Category</th><th>Earned</th><th>Required</th><th>Remaining</th></tr></thead>
        <tbody>
          {Object.entries(c.by_category).map(([k, v]) => (
            <tr key={k}><td>{v.name}</td><td>{v.earned}</td><td>{v.required}</td><td>{v.remaining}</td></tr>
          ))}
        </tbody>
      </table>

      <h3>Grades</h3>
      <p className="hint">Your best grade in each course. Leave a course empty if you have not taken it. F, X (absent in the
        final) and Y (barred) count as fails.</p>
      {Object.entries(bySemester).map(([sem, list]) => (
        <details key={sem} open={Number(sem) <= (form.semesters_done ?? 0) + 1}>
          <summary><strong>Semester {sem}</strong> · {list.filter((x) => form.grades[x.code]).length}/{list.length} graded</summary>
          <table>
            <tbody>
              {list.map((x) => (
                <tr key={x.code}>
                  <td>{x.code}</td><td>{x.title}{x.category === "cse_elective" ? " (elective)" : ""}</td><td>{x.credits} CH</td>
                  <td>
                    <select value={form.grades[x.code] ?? ""} onChange={(e) => setGrade(x.code, e.target.value as Grade | "")}>
                      <option value="">–</option>
                      {GRADES.map((g) => <option key={g}>{g}</option>)}
                    </select>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      ))}
      <p className="hint">{c.note}</p>
    </main>
  );
}
