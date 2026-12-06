"""Deadlines: class tests, quizzes, exams, assignments. One SQLite table, shared by the deadline MCP server (chat)
and the REST API (Deadlines page). Every row belongs to one student (user_id); every call names the student.

Times are stored as "2026-12-08T10:00" in Asia/Dhaka time, so sorting the text sorts the time.
"""
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta

import catalog
import config

KINDS = {"class_test": "Class test (CT)", "quiz": "Quiz", "mid": "Mid-term exam", "final": "Final exam",
         "assignment": "Assignment", "lab": "Lab report / lab test", "presentation": "Presentation",
         "project": "Project", "other": "Other"}


def _db() -> sqlite3.Connection:
    config.DEADLINES_DB.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(config.DEADLINES_DB))
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS deadlines (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, title TEXT NOT NULL, course TEXT,
        kind TEXT NOT NULL, due_at TEXT NOT NULL, notes TEXT, done INTEGER NOT NULL DEFAULT 0,
        created_via TEXT NOT NULL, created_at TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS by_user ON deadlines (user_id, due_at)")
    return db


def now_text() -> str:
    return config.now().strftime("%Y-%m-%dT%H:%M")


def parse_due(value: str) -> datetime:
    """'2026-12-08T10:00' (seconds or a space are fine) -> an aware datetime in Dhaka. Raises ValueError."""
    try:
        due = datetime.fromisoformat((value or "").strip())
    except ValueError:
        raise ValueError(f"'{value}' is not a date and time like 2026-12-08T10:00")
    return due.replace(tzinfo=config.TIMEZONE) if due.tzinfo is None else due.astimezone(config.TIMEZONE)


def _course(value: str | None) -> str | None:
    """A course code from the CSE curriculum, or None. 'cse 2321' -> 'CSE-2321'."""
    if not (value or "").strip():
        return None
    code = catalog.normalize(value)
    if code not in catalog.courses():
        raise ValueError(f"{value} is not a course in the IIUC CSE curriculum")
    return code


def _row(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    d = dict(row)
    d["done"] = bool(d["done"])
    d["course_title"] = catalog.courses().get(d["course"], {}).get("title") if d["course"] else None
    return d


def create(user_id: str, title: str, kind: str, due_at: str, course: str | None = None, notes: str | None = None,
           via: str = "page") -> dict:
    title = (title or "").strip()
    if not title:
        raise ValueError("the title is empty")
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}")
    due = parse_due(due_at)
    if due <= config.now():
        raise ValueError(f"{due:%Y-%m-%d %H:%M} is in the past (now it is {config.now():%Y-%m-%d %H:%M} in Dhaka)")
    with closing(_db()) as db, db:
        cur = db.execute(
            "INSERT INTO deadlines (user_id, title, course, kind, due_at, notes, created_via, created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (user_id, title[:120], _course(course), kind, due.strftime("%Y-%m-%dT%H:%M"),
             (notes or "").strip()[:300] or None, via, config.now().isoformat(timespec="seconds")))
        new_id = cur.lastrowid
    return get(user_id, new_id)


def get(user_id: str, deadline_id: int) -> dict | None:
    with closing(_db()) as db:
        return _row(db.execute("SELECT * FROM deadlines WHERE id = ? AND user_id = ?", (deadline_id, user_id)).fetchone())


def list_for(user_id: str, days: int | None = None, include_done: bool = False, include_past: bool = False) -> list[dict]:
    """Soonest first. `days` keeps only those due within the next N days."""
    sql, args = "SELECT * FROM deadlines WHERE user_id = ?", [user_id]
    if not include_done:
        sql += " AND done = 0"
    if not include_past:
        sql += " AND due_at >= ?"
        args.append(now_text())
    if days is not None:
        sql += " AND due_at <= ?"
        args.append((config.now() + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M"))
    with closing(_db()) as db:
        return [_row(r) for r in db.execute(sql + " ORDER BY due_at", args)]


def set_done(user_id: str, deadline_id: int, done: bool) -> dict | None:
    with closing(_db()) as db, db:
        db.execute("UPDATE deadlines SET done = ? WHERE id = ? AND user_id = ?", (int(done), deadline_id, user_id))
    return get(user_id, deadline_id)


def delete(user_id: str, deadline_id: int) -> bool:
    with closing(_db()) as db, db:
        return db.execute("DELETE FROM deadlines WHERE id = ? AND user_id = ?", (deadline_id, user_id)).rowcount > 0
