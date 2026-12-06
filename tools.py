"""The agent's tools (proposal 6.2): five advising tools and four deadline tools.

The model only sees each tool's own arguments. The student's record and user id are not arguments: the graph
passes them in the run config (`configurable.record`, `configurable.user_id`), so the model can neither see whose
record it is nor touch another student's. The four catalog tools run on the catalog MCP server and the deadline
tools on the deadline MCP server (both in-process when settings.USE_MCP is False); the handbook search runs here,
because embedded Qdrant can only be opened by one process.
"""
import json
from typing import Literal, Optional

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

import catalog
import config as settings      # `config` is the RunnableConfig argument of every tool
import deadline_server
import mcp_tools
import rag
from schemas import PlanTerm

Source = Literal["CURRICULUM", "RULES", "CREDIT_TRANSFER", "FEES_WAIVER"]


def _record(cfg: RunnableConfig) -> dict:
    return (cfg.get("configurable") or {}).get("record") or {"grades": {}}


def _engine(name: str, args: dict, cfg: RunnableConfig) -> dict:
    record = _record(cfg)
    if settings.USE_MCP:
        known = {"grades": record.get("grades") or {}, "last_gpa": record.get("last_gpa"), "admitted": record.get("admitted")}
        if name == "verify_plan":
            known["semesters_done"] = record.get("semesters_done")
        return mcp_tools.call(name, {**args, **known})
    fn = getattr(catalog, name)
    if name == "verify_plan":
        return fn(record, args["plan"])
    if name == "check_prerequisites":
        return fn(record, args["courses"])
    return fn(record, **args)


@tool
def check_prerequisites(courses: list[str], config: RunnableConfig) -> dict:
    """Check whether the student may register for each course now: its prerequisites (passed or missing), the
    registration restriction of rules 3.4, and whether an already passed course may be retaken for improvement.
    `courses`: course codes like ["CSE-2421", "CSE-3631"]."""
    return _engine("check_prerequisites", {"courses": [catalog.normalize(c) for c in courses]}, config)


@tool
def calculate_credits(config: RunnableConfig) -> dict:
    """The student's earned and remaining credit hours per category, CGPA, failed courses to retake, the CGPA
    needed to graduate, and the credit limit for next semester (rules 3.3, from last semester's GPA)."""
    return _engine("calculate_credits", {}, config)


@tool
def search_handbook(query: str, source: Optional[Source], config: RunnableConfig) -> dict:
    """Search the official IIUC documents and return the most relevant passages with their chunk_id.
    `source` limits the search to one document: RULES (registration, workload, exams, attendance, improvement,
    grading, graduation, re-admission, dismissal), CURRICULUM (program, courses, grading, fees), CREDIT_TRANSFER
    or FEES_WAIVER (fee payment, waivers). Use null to search all of them."""
    return {"passages": rag.search(query, settings.RETRIEVE_K, doc_id=source)}


@tool
def make_plan(semesters: int, max_credits: Optional[float], include: list[str], electives: list[str],
              start_term: Optional[str], config: RunnableConfig) -> dict:
    """Build a semester-by-semester course plan to finish the degree, within the student's credit limit, with
    failed courses first and every prerequisite before the course that needs it. `semesters`: how many
    semesters to plan (1 for next semester only, up to 8). `max_credits`: a lower load the student asked for, or
    null. `include`: courses the student wants. `electives`: preferred 8th-semester electives. `start_term`:
    e.g. "Spring 2027", or null."""
    return _engine("make_plan", {"semesters": max(1, min(int(semesters or 8), 12)), "max_credits": max_credits,
                                 "include": include or [], "electives": electives or [], "start_term": start_term}, config)


@tool
def verify_plan(plan: list[PlanTerm], config: RunnableConfig) -> dict:
    """Check a course plan against every rule: prerequisites, the credit limit (rules 3.3, 13.1), the registration
    restriction (3.4), duplicates and the improvement rule (5.3). Returns `ok`, the `violations` with the rule
    each one breaks, and `warnings`. Always verify a plan you changed by hand before recommending it."""
    terms = [p.model_dump() if hasattr(p, "model_dump") else p for p in plan]
    return _engine("verify_plan", {"plan": terms}, config)


# ── deadlines (the deadline MCP server) ──────────────────────────────────────

Kind = Literal["class_test", "quiz", "mid", "final", "assignment", "lab", "presentation", "project", "other"]


def _deadline(name: str, args: dict, cfg: RunnableConfig) -> dict:
    args = {**args, "user_id": (cfg.get("configurable") or {}).get("user_id") or "anonymous"}
    if settings.USE_MCP:
        return mcp_tools.call(name, args)
    return json.loads(getattr(deadline_server, name)(**args))


@tool
def add_deadline(title: str, kind: Kind, due_at: str, course: Optional[str], notes: Optional[str],
                 config: RunnableConfig) -> dict:
    """Save a class test, quiz, exam, assignment or other deadline the student tells you about.
    `title`: short, e.g. "CT 2 Data Structures". `due_at`: Dhaka time as "YYYY-MM-DDTHH:MM", worked out from
    today's date (use 09:00 if the student gave no time, and say so). `course`: its curriculum code like
    "CSE-2321", or null. `notes`: syllabus, room, etc., or null."""
    return _deadline("add_deadline", {"title": title, "kind": kind, "due_at": due_at,
                                      "course": course, "notes": notes}, config)


@tool
def list_deadlines(days: Optional[int], include_done: bool, config: RunnableConfig) -> dict:
    """The student's saved deadlines, soonest first, each with its id. `days`: only those due within the next N
    days (e.g. 7 for "this week"), or null for all upcoming ones. `include_done`: also those marked done."""
    return _deadline("list_deadlines", {"days": days, "include_done": include_done}, config)


@tool
def complete_deadline(deadline_id: int, done: bool, config: RunnableConfig) -> dict:
    """Mark a saved deadline as done (done=true) or not done (done=false). Get the id from list_deadlines."""
    return _deadline("complete_deadline", {"deadline_id": deadline_id, "done": done}, config)


@tool
def delete_deadline(deadline_id: int, config: RunnableConfig) -> dict:
    """Delete a saved deadline, only when the student asks to delete or cancel it. Get the id from list_deadlines."""
    return _deadline("delete_deadline", {"deadline_id": deadline_id}, config)


DEADLINE_TOOLS = {"add_deadline", "list_deadlines", "complete_deadline", "delete_deadline"}
TOOLS = (check_prerequisites, calculate_credits, search_handbook, make_plan, verify_plan,
         add_deadline, list_deadlines, complete_deadline, delete_deadline)
BY_NAME = {t.name: t for t in TOOLS}
