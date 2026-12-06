import { useCallback, useEffect, useState } from "react";
import * as api from "./api";
import Chat from "./pages/Chat";
import Record from "./pages/Record";
import Deadlines from "./pages/Deadlines";
import Courses from "./pages/Courses";
import About from "./pages/About";
import { dueWithin, relative } from "./time";

// Simple line icons (24×24, stroked), so the menu needs no icon library.
const ICONS = {
  chat: "M4 5h16v11H8l-4 4z",
  record: "M6 3h9l4 4v14H6zM14 3v5h5M9 13h7M9 17h5",
  deadlines: "M5 5h14v15H5zM5 10h14M9 3v4M15 3v4M9 14h2",
  courses: "M4 5h6a3 3 0 0 1 3 3v12a2 2 0 0 0-2-2H4zM20 5h-6a3 3 0 0 0-3 3v12a2 2 0 0 1 2-2h7z",
  about: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 11v5M12 7.5v.5",
};
const PAGES = { chat: "Chat", record: "My Record", deadlines: "Deadlines", courses: "Courses", about: "About" } as const;
type Page = keyof typeof PAGES;

// Hash routes (#/chat, #/record, ...) so a reload stays on the same page. No router library.
const readPage = (): Page => {
  const p = location.hash.replace("#/", "");
  return p in PAGES ? (p as Page) : "chat";
};

// An anonymous id for this browser: it is the key of the student's record on the server.
const userId = (() => {
  try {
    let id = localStorage.getItem("user_id");
    if (!id) {
      id = crypto.randomUUID();
      localStorage.setItem("user_id", id);
    }
    return id;
  } catch {
    return "anonymous";
  }
})();

// Browser reminders: once per deadline, within 24 hours of it, while a tab is open.
const notified = (): number[] => { try { return JSON.parse(localStorage.getItem("notified") || "[]"); } catch { return []; } };
function remind(data: api.Deadlines) {
  if (typeof Notification === "undefined" || Notification.permission !== "granted") return;
  const seen = notified();
  const due = data.deadlines.filter((d) => !d.done && dueWithin(d.due_at, data.now, 24) && !seen.includes(d.id));
  due.forEach((d) => new Notification(`${d.title} is due ${relative(d.due_at, data.now)}`, { body: d.course_title ?? "UniMate" }));
  try { localStorage.setItem("notified", JSON.stringify([...seen, ...due.map((d) => d.id)].slice(-200))); } catch { /* no storage */ }
}

const Icon = ({ d }: { d: string }) => (
  <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.8"
    strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>
);

export default function App() {
  const [page, setPage] = useState<Page>(readPage());
  const [dueSoon, setDueSoon] = useState(0);
  useEffect(() => {
    const onHash = () => setPage(readPage());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  // The menu badge: deadlines due in the next 3 days. Checked on load, every 5 minutes, and after a change.
  const refreshDeadlines = useCallback(() => {
    api.getDeadlines(userId).then((data) => {
      setDueSoon(data.deadlines.filter((d) => !d.done && dueWithin(d.due_at, data.now, 72)).length);
      remind(data);
    }).catch(() => { /* the backend may be down; the pages show that */ });
  }, []);
  useEffect(() => {
    refreshDeadlines();
    const timer = setInterval(refreshDeadlines, 5 * 60_000);
    return () => clearInterval(timer);
  }, [refreshDeadlines]);

  return (
    <div className="app">
      <aside className="sidebar">
        <a className="brand" href="#/chat">
          <span className="logo">U</span>
          <span>UniMate<small>IIUC · B.Sc. CSE</small></span>
        </a>
        <nav>
          {(Object.keys(PAGES) as Page[]).map((p) => (
            <a key={p} href={`#/${p}`} className={page === p ? "active" : ""}>
              <Icon d={ICONS[p]} />
              <span>{PAGES[p]}</span>
              {p === "deadlines" && dueSoon > 0 && <em className="count" title="Due in the next 3 days">{dueSoon}</em>}
            </a>
          ))}
        </nav>
        <p className="side-note">Confirm every plan with your academic advisor.</p>
      </aside>
      <div className="content">
        {page === "chat" && <Chat userId={userId} onDeadlinesChanged={refreshDeadlines} />}
        {page === "record" && <Record userId={userId} />}
        {page === "deadlines" && <Deadlines userId={userId} onChange={refreshDeadlines} />}
        {page === "courses" && <Courses />}
        {page === "about" && <About />}
      </div>
    </div>
  );
}
