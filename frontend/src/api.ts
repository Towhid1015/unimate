export const API = import.meta.env.VITE_API_URL || "http://localhost:8000";

export type Grade = "A+" | "A" | "A-" | "B+" | "B" | "B-" | "C+" | "C" | "D" | "F" | "X" | "Y";
export const GRADES: Grade[] = ["A+", "A", "A-", "B+", "B", "B-", "C+", "C", "D", "F", "X", "Y"];

export type StudentRecord = {
  name: string | null;
  admitted: string | null;          // "Autumn 2022"
  semesters_done: number | null;
  last_gpa: number | null;
  grades: Record<string, Grade>;    // course code -> best grade so far
  goal: string | null;
};

export type ProfileChange = {
  grades: { course: string; grade: Grade }[];
  remove: string[];
  last_gpa: number | null;
  admitted: string | null;
  semesters_done: number | null;
  name: string | null;
  goal: string | null;
};

export type Citation = {
  chunk_id: string;
  doc_id: string;
  doc_title: string;
  section: string;
  url: string;
  text: string;
};
export type Step = { tool: string; args: Record<string, unknown>; summary: string };
export type PlanTerm = {
  term: string;
  load_credits: number;
  courses: { code: string; title: string; credits: number }[];
};
export type Violation = { term: string; course: string | null; rule: string; message: string };
export type Verification = {
  ok: boolean;
  violations: Violation[];
  warnings: { term: string; course: string | null; message: string }[];
  loads: { term: string; load_credits: number; limit: number }[];
  completes_required_courses: boolean;
  still_missing: string[];
  revisions?: number;
};

export type Status = "answered" | "refused" | "awaiting_approval";
export type Pending = { change: ProfileChange; error: string | null };
export type Turn = {
  status?: Status;
  citations?: Citation[];
  confidence?: number | null;
  tools?: string[];
  steps?: Step[];
  plan?: PlanTerm[];
  verification?: Verification | null;
  record_changed?: boolean;
  deadlines_changed?: boolean;
};
export type ChatReply = { thread_id: string; answer?: string } & Turn & Partial<Pending>;
export type ThreadView = {
  thread_id: string;
  messages: ({ role: "user" | "assistant"; text: string } & Turn)[];
  pending: Pending | null;
};

export type Course = {
  code: string;
  title: string;
  credits: number;
  semester: number;
  prerequisites: string[];
  category: string;
  kind: string;
};
export type Catalog = {
  university: string;
  program: string;
  source: string;
  fetched: string;
  total_credits: number;
  elective_credits_required: number;
  notes: string[];
  courses: Course[];
  categories: Record<string, string>;
};

export type Credits = {
  earned_credits: number;
  remaining_credits: number;
  required_credits: number;
  by_category: Record<string, { name: string; earned: number; required: number; remaining: number; remaining_courses: string[] }>;
  cgpa: number | null;
  graduation_cgpa_needed: number;
  courses_to_retake: string[];
  next_semester_load: { max_credits: number; gpa: number | null; band: string; ref: string };
  can_graduate_now: boolean;
  note: string;
};
export type Profile = { record: StudentRecord; credits: Credits; eligible_now: string[] };

export type About = {
  name: string;
  for: string;
  can_do: string[];
  cannot_do: string[];
  sources: { doc_id: string; title: string; url: string; about: string }[];
  catalog_notes: string[];
};

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  // A chat turn is several model calls (10 to 60 s on the free tier). Give up after 3 minutes
  // instead of showing "Thinking…" forever.
  const res = await fetch(API + path, {
    headers: { "Content-Type": "application/json" },
    signal: AbortSignal.timeout(180_000),
    ...init,
  }).catch((e) => {
    throw new Error(
      e?.name === "TimeoutError"
        ? "The assistant took too long. Please try again."
        : "Cannot reach the server. Is the backend running on port 8000?",
    );
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : `Request failed (${res.status})`);
  }
  return res.json() as Promise<T>;
}

export const getThread = (id: string) => call<ThreadView>(`/threads/${id}`);
export const chat = (user_id: string, message: string, thread_id?: string) =>
  call<ChatReply>("/chat", { method: "POST", body: JSON.stringify({ user_id, message, thread_id }) });
export const resume = (thread_id: string, action: "approve" | "edit" | "reject", change?: ProfileChange) =>
  call<ChatReply>("/chat/resume", { method: "POST", body: JSON.stringify({ thread_id, action, change }) });

export const getProfile = (user_id: string) => call<Profile>(`/profile/${user_id}`);
export const saveProfile = (user_id: string, record: StudentRecord) =>
  call<Profile>(`/profile/${user_id}`, { method: "PUT", body: JSON.stringify(record) });

export const getCatalog = () => call<Catalog>("/catalog");
export const getAbout = () => call<About>("/about");

// ── deadlines ──
export type DeadlineKind = "class_test" | "quiz" | "mid" | "final" | "assignment" | "lab" | "presentation" | "project" | "other";
export type Deadline = {
  id: number;
  title: string;
  kind: DeadlineKind;
  course: string | null;
  course_title: string | null;
  due_at: string;                   // "2026-12-08T10:00", Dhaka time
  notes: string | null;
  done: boolean;
  created_via: "chat" | "page";
};
export type NewDeadline = { title: string; kind: DeadlineKind; due_at: string; course: string | null; notes: string | null };
export type Deadlines = { now: string; kinds: Record<DeadlineKind, string>; deadlines: Deadline[] };

export const getDeadlines = (user_id: string) => call<Deadlines>(`/deadlines/${user_id}`);
export const addDeadline = (user_id: string, d: NewDeadline) =>
  call<Deadline>(`/deadlines/${user_id}`, { method: "POST", body: JSON.stringify(d) });
export const setDeadlineDone = (user_id: string, id: number, done: boolean) =>
  call<Deadline>(`/deadlines/${user_id}/${id}`, { method: "PATCH", body: JSON.stringify({ done }) });
export const deleteDeadline = (user_id: string, id: number) =>
  call<{ deleted: number }>(`/deadlines/${user_id}/${id}`, { method: "DELETE" });

export const TOOL_NAMES: Record<string, string> = {
  check_prerequisites: "Checked prerequisites",
  calculate_credits: "Counted credits",
  search_handbook: "Searched the handbook",
  make_plan: "Built a plan",
  verify_plan: "Verified a plan",
  add_deadline: "Saved a deadline",
  list_deadlines: "Looked up deadlines",
  complete_deadline: "Updated a deadline",
  delete_deadline: "Deleted a deadline",
};
