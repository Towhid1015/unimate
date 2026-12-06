"""The student's academic record (long-term memory): one SQLite row per browser user id, as JSON.

Shared by the agent (it reads the record every turn and writes it only after the student approves a change)
and the REST API (the My Record page). No real student data is collected; the record is what the student types.
"""
import json
import sqlite3
from contextlib import closing

import config
from schemas import StudentRecord


def _db() -> sqlite3.Connection:
    config.STATE.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(config.PROFILE_DB))
    db.execute("CREATE TABLE IF NOT EXISTS profiles (user_id TEXT PRIMARY KEY, data TEXT NOT NULL, updated_at TEXT NOT NULL)")
    return db


def get(user_id: str) -> dict:
    with closing(_db()) as db:
        row = db.execute("SELECT data FROM profiles WHERE user_id = ?", (user_id,)).fetchone()
    return StudentRecord.model_validate(json.loads(row[0]) if row else {}).model_dump()


def save(user_id: str, record: dict) -> dict:
    """Validate (known course codes, real grades, GPA 0-4) and store. Raises pydantic.ValidationError."""
    clean = StudentRecord.model_validate(record).model_dump()
    with closing(_db()) as db, db:
        db.execute("INSERT INTO profiles (user_id, data, updated_at) VALUES (?, ?, ?) "
                   "ON CONFLICT(user_id) DO UPDATE SET data = excluded.data, updated_at = excluded.updated_at",
                   (user_id, json.dumps(clean, ensure_ascii=False), config.now().isoformat(timespec="seconds")))
    return clean


def apply_change(record: dict, change: dict) -> dict:
    """The record after an approved ProfileChange (grades set or removed, GPA, admission term, name, goal)."""
    new = {**record, "grades": dict(record.get("grades") or {})}
    for item in change.get("grades") or []:
        new["grades"][item["course"]] = item["grade"]
    for code in change.get("remove") or []:
        new["grades"].pop(code, None)
    for key in ("last_gpa", "admitted", "semesters_done", "name", "goal"):
        if change.get(key) is not None:
            new[key] = change[key]
    return StudentRecord.model_validate(new).model_dump()
