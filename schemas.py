"""Structured outputs and the student record. Model-facing fields are all required (Optional values allowed):
this works on every provider."""
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

import config

Grade = Literal["A+", "A", "A-", "B+", "B", "B-", "C+", "C", "D", "F", "X", "Y"]


def _known(code: str) -> str:
    import catalog                      # imported here: catalog is plain data, but keep schemas import-light
    code = catalog.normalize(code)
    if code not in catalog.courses():
        raise ValueError(f"{code} is not a course in the IIUC CSE curriculum")
    return code


# ── the student's record ─────────────────────────────────────────────────────

class StudentRecord(BaseModel):
    name: Optional[str] = Field(default=None, max_length=40)
    admitted: Optional[str] = Field(default=None, max_length=20, description="admission term, e.g. 'Autumn 2022'")
    semesters_done: Optional[int] = Field(default=None, ge=0, le=14)
    last_gpa: Optional[float] = Field(default=None, ge=0, le=4, description="GPA of the most recent semester")
    grades: dict[str, Grade] = Field(default_factory=dict, description="course code -> best grade so far")
    goal: Optional[str] = Field(default=None, max_length=200)

    @field_validator("grades")
    @classmethod
    def _codes(cls, v: dict) -> dict:
        return {_known(code): grade for code, grade in v.items()}


# ── router ───────────────────────────────────────────────────────────────────

class Route(BaseModel):
    """What the student wants, with a follow-up turned into a stand-alone question."""
    intent: Literal["advising", "profile_update", "about_bot", "out_of_scope"]
    standalone_question: str = Field(description="the request rewritten so it needs no earlier messages, in English")
    lang: Literal["en", "bn"]


# ── the agent's final answer ─────────────────────────────────────────────────

class PlanTerm(BaseModel):
    term: str = Field(description="e.g. 'Spring 2027' or 'Semester 1'")
    courses: list[str] = Field(description="course codes, e.g. ['CSE-3631', 'CSE-3632']")


class AgentAnswer(BaseModel):
    answer: str = Field(description="the reply to the student, in Markdown")
    citations: list[str] = Field(description="chunk_id of every handbook passage the answer relies on")
    plan: list[PlanTerm] = Field(description="the course plan this answer recommends, in order; empty if the answer has no plan")
    confidence: float = Field(description="0 to 1: how well the tool results and passages support the answer")


# ── a change to the record, proposed from chat and approved by the student ───

class GradeEntry(BaseModel):
    course: str = Field(description="course code, e.g. 'CSE-2321'")
    grade: Grade


class ProfileChange(BaseModel):
    """What the student asked to change in their record. Nothing is written until they approve it.
    Course codes are checked by check_change(), not here, so a typo is shown to the student instead of failing."""
    grades: list[GradeEntry] = Field(description="courses completed or attempted, with the grade the student stated")
    remove: list[str] = Field(description="course codes to remove from the record")
    last_gpa: Optional[float] = Field(description="the GPA of their most recent semester, if they said it")
    admitted: Optional[str] = Field(description="admission term like 'Autumn 2022', if they said it")
    semesters_done: Optional[int] = Field(description="number of semesters completed, if they said it")
    name: Optional[str] = Field(description="their name, if they said it")
    goal: Optional[str] = Field(description="their goal (e.g. 'graduate by Autumn 2028'), if they said it")


def check_change(change: dict) -> dict:
    """The change with normalized course codes. Raises ValueError with a message for the student."""
    c = ProfileChange.model_validate(change).model_dump()
    c["grades"] = [{"course": _known(g["course"]), "grade": g["grade"]} for g in c["grades"]]
    c["remove"] = [_known(code) for code in c["remove"]]
    if c["last_gpa"] is not None and not 0 <= c["last_gpa"] <= 4:
        raise ValueError("a GPA is between 0 and 4")
    if not (c["grades"] or c["remove"] or any(c[k] is not None for k in
                                              ("last_gpa", "admitted", "semesters_done", "name", "goal"))):
        raise ValueError("there is nothing to change")
    return c


# ── evaluation ───────────────────────────────────────────────────────────────

class Judgement(BaseModel):
    correct: bool = Field(description="true if the answer agrees with the reference on every fact the reference states")
    reason: str = Field(description="one sentence")


class ExtractedPlan(BaseModel):
    plan: list[PlanTerm] = Field(description="the semesters and course codes the answer recommends, in order; empty if none")


assert set(Grade.__args__) == set(config.GRADE_POINTS)      # one list of grades
