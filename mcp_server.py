"""The IIUC catalog MCP server (stdio): prerequisite checks, credit calculation, planning and plan verification.

The agent reaches it through langchain-mcp-adapters (mcp_tools.py). It is started as a child process; you do not
run it yourself. It is stateless: the student's record comes in every call (the agent fills it in, the model
never sees or chooses it). Any other MCP client (for example Claude Desktop) can use it too.

Never print to stdout here: stdout is the protocol channel. Logs go to stderr.
"""
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from mcp.server.fastmcp import FastMCP  # noqa: E402

import catalog  # noqa: E402

logging.getLogger("mcp").setLevel(logging.WARNING)   # no "Processing request" line per call

mcp = FastMCP("iiuc-catalog")


def _record(grades: dict | None, last_gpa: float | None, admitted: str | None, semesters_done: int | None = None) -> dict:
    return {"grades": {catalog.normalize(k): v for k, v in (grades or {}).items()}, "last_gpa": last_gpa,
            "admitted": admitted, "semesters_done": semesters_done}


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False)


@mcp.tool()
def check_prerequisites(courses: list[str], grades: dict[str, str] | None = None, last_gpa: float | None = None,
                        admitted: str | None = None) -> str:
    """For each course code, whether the student may register for it now: prerequisites passed, the
    registration restriction (rules 3.4), and whether a passed course may be retaken for improvement.
    `grades` maps course code to letter grade (A+ ... D, F, X, Y). Returns JSON."""
    return _json(catalog.check_prerequisites(_record(grades, last_gpa, admitted), courses))


@mcp.tool()
def calculate_credits(grades: dict[str, str] | None = None, last_gpa: float | None = None,
                      admitted: str | None = None) -> str:
    """Earned and remaining credit hours per category, CGPA, courses to retake, the CGPA needed to graduate,
    and next semester's credit limit (from the previous semester's GPA, rules 3.3). Returns JSON."""
    return _json(catalog.calculate_credits(_record(grades, last_gpa, admitted)))


@mcp.tool()
def make_plan(grades: dict[str, str] | None = None, last_gpa: float | None = None, admitted: str | None = None,
              semesters: int = 8, max_credits: float | None = None, include: list[str] | None = None,
              electives: list[str] | None = None, start_term: str | None = None) -> str:
    """A semester-by-semester plan to finish the degree within the credit limit. `include`: courses the student
    wants in the plan; `electives`: preferred 8th-semester electives; `start_term`: e.g. 'Spring 2027'. Returns JSON."""
    return _json(catalog.make_plan(_record(grades, last_gpa, admitted), semesters, max_credits, include, electives,
                                   start_term))


@mcp.tool()
def verify_plan(plan: list[dict], grades: dict[str, str] | None = None, last_gpa: float | None = None,
                admitted: str | None = None, semesters_done: int | None = None) -> str:
    """Check a plan [{"term": "Spring 2027", "courses": ["CSE-3631", ...]}, ...] against the prerequisites, the
    credit limit, the registration restriction, duplicates and the improvement rule. Returns JSON with
    `ok`, `violations` (each with the rule broken) and `warnings`."""
    return _json(catalog.verify_plan(_record(grades, last_gpa, admitted, semesters_done), plan))


@mcp.tool()
def course_info(courses: list[str]) -> str:
    """Title, credits, semester, category and prerequisites of each course code. Returns JSON."""
    return _json({"courses": [catalog.courses().get(catalog.normalize(c)) or {"code": c, "error": "not in the curriculum"}
                              for c in courses]})


if __name__ == "__main__":
    mcp.run(transport="stdio")
