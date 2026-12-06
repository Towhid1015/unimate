"""The deadline MCP server (stdio): add, list, complete and delete a student's class tests, exams and assignments.

Like mcp_server.py it is started by the agent as a child process (mcp_tools.py). Every tool takes the student's
user_id; the agent fills it in from the run config, so the model never sees or chooses it. Any other MCP client
(for example Claude Desktop) can use it too.

Never print to stdout here: stdout is the protocol channel. Logs go to stderr.
"""
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from mcp.server.fastmcp import FastMCP  # noqa: E402

import deadlines  # noqa: E402

logging.getLogger("mcp").setLevel(logging.WARNING)

mcp = FastMCP("unimate-deadlines")


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def _safe(fn, *args, **kwargs) -> str:
    """A bad date or course comes back as {"error": ...} for the model to fix, not as a crash."""
    try:
        return _json(fn(*args, **kwargs))
    except ValueError as err:
        return _json({"error": str(err)})


@mcp.tool()
def add_deadline(user_id: str, title: str, kind: str, due_at: str, course: str | None = None,
                 notes: str | None = None) -> str:
    """Save a deadline. `kind`: class_test, quiz, mid, final, assignment, lab, presentation, project or other.
    `due_at`: Dhaka time as "2026-12-08T10:00". `course`: a CSE curriculum code like "CSE-2321", or null.
    Returns the saved deadline as JSON, or {"error": ...}."""
    return _safe(lambda: {"added": deadlines.create(user_id, title, kind, due_at, course, notes, via="chat"),
                          "now": deadlines.now_text()})


@mcp.tool()
def list_deadlines(user_id: str, days: int | None = None, include_done: bool = False) -> str:
    """The student's upcoming deadlines, soonest first. `days`: only those due within the next N days.
    Returns JSON with `now` (Dhaka time) and `deadlines` (each with its id)."""
    return _json({"now": deadlines.now_text(), "deadlines": deadlines.list_for(user_id, days, include_done)})


@mcp.tool()
def complete_deadline(user_id: str, deadline_id: int, done: bool = True) -> str:
    """Mark a deadline as done (or not done again with done=false). Returns JSON."""
    row = deadlines.set_done(user_id, deadline_id, done)
    return _json({"updated": row} if row else {"error": f"no deadline {deadline_id}"})


@mcp.tool()
def delete_deadline(user_id: str, deadline_id: int) -> str:
    """Delete a deadline for good. Returns JSON."""
    return _json({"deleted": deadline_id} if deadlines.delete(user_id, deadline_id)
                 else {"error": f"no deadline {deadline_id}"})


if __name__ == "__main__":
    mcp.run(transport="stdio")
