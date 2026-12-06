"""The UniMate agent as a LangGraph workflow (proposal 6.1 and 6.3).

    START -> load_record -> input_guard -> router
        advising        -> agent <-> run_tools  (ReAct: reason, act, observe)
                           -> compose -> verify --violations--> agent (revise, at most MAX_REVISIONS times)
                                                \\-> output_guard -> END
        profile_update  -> draft_change -> approval_gate (durable pause) -> apply_change -> END
        about_bot       -> compose -> output_guard -> END
        out_of_scope / injection -> refuse -> END

Verification can be switched off per run (`configurable.verify = False`) for the ablation study.
Every state value is plain data or a message, so a checkpoint needs no custom serializer. Per-turn fields are
reset by load_record, because a thread's state outlives one turn.
"""
import json
import re
import sqlite3
from contextlib import contextmanager
from functools import cache
from typing import Annotated, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage, ToolMessage, trim_messages
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import Command, interrupt  # noqa: F401  (Command is used by callers)

import catalog
import config
import config as settings      # for verify(), whose `config` argument is LangGraph's run config
import guards
import profiles
import tools
from models import prompt, structured, tag, with_tools
from schemas import AgentAnswer, ProfileChange, Route, check_change

ABOUT = {
    "name": "UniMate",
    "for": "B.Sc. CSE students of International Islamic University Chittagong (IIUC)",
    "can_do": [
        "Check whether you can take a course now (prerequisites and the registration restriction)",
        "Count your earned and remaining credits per category, your CGPA and next semester's credit limit",
        "Build a semester plan to graduation and verify it against the rules before showing it",
        "Answer questions on registration, add/drop, withdrawal, attendance, grade improvement, grading, "
        "re-admission, graduation, credit transfer and fee waivers, citing the official IIUC documents",
        "Save your grades and GPA to your record after you approve the change",
        "Keep your class tests, quizzes, exams and assignments: tell it \"CT 2 of CSE-2321 next Monday 10am\" "
        "and it saves the deadline; ask what is due this week; mark one done",
    ],
    "cannot_do": [
        "Register you for courses or see your real IIUC portal record",
        "Know which courses are offered or the class routine in a given semester",
        "Replace your academic advisor: confirm every plan with them",
    ],
}


class State(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]   # the conversation (questions and final answers)
    user_id: str
    record: dict           # the student's academic record (profiles.py)
    guard_reason: str | None
    reason: str | None     # why the turn ends in refuse
    route: dict | None     # Route
    work: list[AnyMessage]  # this turn's ReAct scratchpad: the agent's tool calls and the tool results
    steps: list[dict]      # [{tool, args, summary}] for the UI and the evaluation
    agent_turns: int
    docs: list[dict]       # handbook passages found by search_handbook
    answer: dict | None    # AgentAnswer
    verification: dict | None
    revisions: int
    change: dict | None    # ProfileChange waiting for approval
    decision: str | None
    status: str            # answered | refused


# ── helpers ──────────────────────────────────────────────────────────────────

def last_human(state: State) -> str:
    return next((m.text for m in reversed(state["messages"]) if m.type == "human"), "")


def detect_lang(text: str) -> str:
    return "bn" if re.search(r"[ঀ-৿]", text) else "en"


def trimmed(state: State) -> list:
    """The last KEEP_MESSAGES messages of the conversation, starting on a human message."""
    return trim_messages(state["messages"], max_tokens=config.KEEP_MESSAGES, token_counter=len,
                         strategy="last", start_on="human")


def terms() -> dict:
    """Spring is February-July, Autumn is August-January (Curriculum, Duration)."""
    now = config.now()
    if 2 <= now.month <= 7:
        return {"term_now": f"Spring {now.year}", "term_next": f"Autumn {now.year}"}
    year = now.year if now.month >= 8 else now.year - 1
    return {"term_now": f"Autumn {year}", "term_next": f"Spring {year + 1}"}


def today_values() -> dict:
    return {"today": config.now().strftime("%Y-%m-%d (%A), %H:%M Dhaka time"), **terms()}


def record_text(record: dict) -> str:
    """The record as the model sees it: facts plus a computed CGPA (the model never computes it)."""
    grades = record.get("grades") or {}
    view = {k: record.get(k) for k in ("name", "admitted", "semesters_done", "last_gpa", "goal") if record.get(k) is not None}
    view["cgpa"] = catalog.cgpa(record)
    view["grades"] = " ".join(f"{c}:{g}" for c, g in sorted(grades.items())) or "none entered"
    return json.dumps(view, ensure_ascii=False)


def format_docs(docs: list[dict]) -> str:
    """Passages wrapped as data; the prompts say to ignore any instruction inside them."""
    return "\n".join(f'<passage chunk_id="{d["chunk_id"]}" doc="{d["doc_id"]}" section="{d["section"]}">\n'
                     f'{d["text"]}\n</passage>' for d in docs) or "(none)"


def tool_transcript(work: list) -> str:
    """The tool calls and results of this turn, for compose (tool results are cut to keep the prompt small)."""
    lines = []
    for m in work:
        if isinstance(m, AIMessage):
            lines += [f"CALL {c['name']}({json.dumps(c['args'], ensure_ascii=False)})" for c in m.tool_calls]
            if m.text and not m.tool_calls:
                lines.append(f"AGENT NOTE: {m.text[:1500]}")
        elif isinstance(m, ToolMessage) and m.name != "search_handbook":
            lines.append(f"RESULT {m.name}: {m.text[:6000]}")
        elif isinstance(m, HumanMessage):
            lines.append(f"VERIFIER: {m.text}")
    return "\n".join(lines) or "(no tools were called)"


def summarize(name: str, result: dict) -> str:
    """One line per tool call for the UI's 'how I got this' list."""
    if "error" in result:
        return f"error: {result['error']}"
    if name == "check_prerequisites":
        return "; ".join(f"{r['course']}: {'yes' if r['eligible'] else 'no'} ({r['reason']})" for r in result["results"])
    if name == "calculate_credits":
        return (f"{result['earned_credits']:g} CH earned, {result['remaining_credits']:g} CH remaining, CGPA "
                f"{result['cgpa']}, next limit {result['next_semester_load']['max_credits']} CH")
    if name == "search_handbook":
        return "; ".join(f"{p['doc_id']} {p['section']}" for p in result["passages"])
    if name == "make_plan":
        return (f"{len(result['plan'])} semester(s), limit {result['load_limit']:g} CH"
                + (f", {len(result['unplanned'])} course(s) left unplanned" if result["unplanned"] else ""))
    if name == "verify_plan":
        return "no violations" if result["ok"] else f"{len(result['violations'])} violation(s)"
    if name == "add_deadline":
        return f"saved \"{result['added']['title']}\" due {result['added']['due_at']}"
    if name == "list_deadlines":
        return f"{len(result['deadlines'])} deadline(s): " + "; ".join(f"{d['title']} {d['due_at']}" for d in result["deadlines"][:5])
    if name == "complete_deadline":
        return f"\"{result['updated']['title']}\" marked {'done' if result['updated']['done'] else 'not done'}"
    if name == "delete_deadline":
        return f"deleted deadline {result['deleted']}"
    return ""


# ── 1-3: record, guard, router ───────────────────────────────────────────────

def load_record(state: State) -> dict:
    """Long-term memory: the student's academic record. Also resets the per-turn fields."""
    return {"record": profiles.get(state["user_id"]), "guard_reason": None, "reason": None, "route": None,
            "work": [], "steps": [], "agent_turns": 0, "docs": [], "answer": None, "verification": None,
            "revisions": 0, "change": None, "decision": None, "status": ""}


def input_guard(state: State) -> dict:
    """Prompt-injection rules. (Phone numbers, NIDs and e-mails were already redacted by the API.)"""
    why = guards.injection_reason(last_human(state))
    return {"guard_reason": why, "reason": "injection" if why else None}


def router(state: State) -> dict:
    system = prompt("router", record=record_text(state["record"]), **today_values())
    route = structured(Route).invoke([SystemMessage(system), *trimmed(state)], config=tag("router", "router"))
    out = {"route": route.model_dump()}
    if route.intent == "out_of_scope":
        out["reason"] = "out_of_scope"
    return out


# ── 4-5: the ReAct loop ──────────────────────────────────────────────────────

@cache
def agent_model():
    return with_tools(tools.TOOLS)


def agent(state: State) -> dict:
    """Reason: decide the next tool call(s), or stop."""
    system = prompt("agent", record=record_text(state["record"]), question=state["route"]["standalone_question"],
                    **today_values())
    msgs = [SystemMessage(system), *trimmed(state), *state.get("work", [])]
    ai = agent_model().invoke(msgs, config=tag("agent", "agent"))
    return {"work": [*state.get("work", []), ai], "agent_turns": state.get("agent_turns", 0) + 1}


def run_tools(state: State) -> dict:
    """Act and observe: run every tool call of the last agent message. The record goes in the run config."""
    work, steps, docs = list(state["work"]), list(state.get("steps", [])), list(state.get("docs", []))
    cfg = {"configurable": {"record": state["record"], "user_id": state["user_id"]}}
    for call in work[-1].tool_calls:
        tool = tools.BY_NAME.get(call["name"])
        try:
            result = tool.invoke(call["args"], config=cfg) if tool else {"error": f"unknown tool {call['name']}"}
        except Exception as err:          # a bad argument must not crash the turn; the agent sees the error
            result = {"error": f"{type(err).__name__}: {err}"[:300]}
        if call["name"] == "search_handbook" and "passages" in result:
            known = {d["chunk_id"] for d in docs}
            docs += [p for p in result["passages"] if p["chunk_id"] not in known]
            content = format_docs(result["passages"])
        else:
            content = json.dumps(result, ensure_ascii=False)[:8000]
        work.append(ToolMessage(content, tool_call_id=call["id"], name=call["name"]))
        steps.append({"tool": call["name"], "args": call["args"], "summary": summarize(call["name"], result)[:400]})
    return {"work": work, "steps": steps, "docs": docs}


# ── 6-8: compose, verify, output guard ───────────────────────────────────────

def compose(state: State) -> dict:
    """Write the final answer from the tool results and passages, as a structured object (text, citations, plan)."""
    route, docs = state["route"], state.get("docs") or []
    system = prompt("compose", language="Bangla" if route["lang"] == "bn" else "English",
                    record=record_text(state["record"]), question=route["standalone_question"],
                    about=json.dumps(ABOUT, ensure_ascii=False), tool_results=tool_transcript(state.get("work", [])),
                    documents=format_docs(docs), **today_values())
    out = structured(AgentAnswer).invoke([SystemMessage(system), *trimmed(state)], config=tag("compose", "compose"))
    known = {d["chunk_id"] for d in docs}
    cites = list(dict.fromkeys(c for c in out.citations if c in known))   # only passages we really gave it
    plan = [{"term": p.term, "courses": [catalog.normalize(c) for c in p.courses]} for p in out.plan if p.courses]
    return {"answer": {"answer": out.answer, "citations": cites, "plan": plan,
                       "confidence": max(0.0, min(1.0, out.confidence))}}


def verify(state: State, config: RunnableConfig) -> dict:
    """Self-verification: check the recommended plan with the rule engine (code, not the model). A violation
    sends the agent back to revise, up to MAX_REVISIONS times; after that the violations are shown."""
    plan = (state.get("answer") or {}).get("plan") or []
    if not plan or not (config.get("configurable") or {}).get("verify", True):
        return {"verification": None}
    result = catalog.verify_plan(state["record"], plan)
    result["revisions"] = state.get("revisions", 0)
    if result["ok"] or state.get("revisions", 0) >= settings.MAX_REVISIONS:
        return {"verification": result}
    problems = "\n".join(f"- {v['term']}: {v['message']} ({v['rule']})" for v in result["violations"])
    feedback = HumanMessage(prompt("revise", violations=problems))
    return {"verification": result, "revisions": state.get("revisions", 0) + 1,
            "work": [*state["work"], feedback], "agent_turns": 0}


def output_guard(state: State) -> dict:
    """A policy answer built only from the handbook must cite it. The UI metadata travels with the message."""
    ans, docs, steps = state["answer"], state.get("docs") or [], state.get("steps") or []
    used = {s["tool"] for s in steps}
    if docs and used == {"search_handbook"} and not ans["citations"]:
        return {"reason": "no_citation"}
    chunks = {d["chunk_id"]: d for d in docs}
    plan = [{"term": p["term"], "load_credits": catalog.load_of(p["courses"], state["record"]),
             "courses": [{"code": c, "title": catalog.courses().get(c, {}).get("title", "not in the curriculum"),
                          "credits": catalog.courses().get(c, {}).get("credits", 0)} for c in p["courses"]]}
            for p in ans["plan"]]
    ui = {"status": "answered", "confidence": ans["confidence"], "tools": list(dict.fromkeys(s["tool"] for s in steps)),
          "deadlines_changed": any(s["tool"] in tools.DEADLINE_TOOLS - {"list_deadlines"} and not s["summary"].startswith("error")
                                   for s in steps),
          "steps": steps, "plan": plan, "verification": state.get("verification"),
          "citations": [{k: chunks[c][k] for k in ("chunk_id", "doc_id", "doc_title", "section", "url", "text")}
                        for c in ans["citations"]]}
    return {"messages": [AIMessage(ans["answer"], additional_kwargs={"ui": ui})], "status": "answered"}


# ── 9-11: change the record, with approval (durable interrupt) ───────────────

def change_error(change: dict) -> str | None:
    try:
        check_change(change)
    except ValueError as err:          # pydantic's ValidationError is a ValueError too
        return str(err).splitlines()[-1] if hasattr(err, "errors") else str(err)
    return None


def draft_change(state: State) -> dict:
    titles = "; ".join(f"{c['code']} {c['title']}" for c in catalog.courses().values())
    system = prompt("draft_change", record=record_text(state["record"]), titles=titles, **today_values())
    change = structured(ProfileChange).invoke([SystemMessage(system), *trimmed(state)],
                                              config=tag("draft_change", "draft_change"))
    return {"change": change.model_dump()}


def approval_gate(state: State) -> dict:
    """Pause. The run stops here and is saved; Command(resume=...) continues it, even after a restart.

    This node runs again from its first line on resume, so nothing before interrupt() has side effects.
    An invalid edit must not raise: LangGraph keeps the resume value of the failed attempt, so a retry would
    replay the bad value forever. Instead we ask again with a fresh interrupt."""
    change = state["change"]
    request = {"change": change, "error": change_error(change)}
    while True:
        reply = interrupt(request)
        action = reply.get("action") if isinstance(reply, dict) else None
        if action not in ("approve", "edit"):
            return {"decision": "reject", "reason": "rejected"}
        candidate = reply.get("change") or change
        if error := change_error(candidate):
            request = {"change": candidate, "error": error}
            continue
        return {"decision": action, "change": check_change(candidate)}


def apply_change(state: State) -> dict:
    """The only place the record is written, and only after approval."""
    record = profiles.save(state["user_id"], profiles.apply_change(state["record"], state["change"]))
    credits = catalog.calculate_credits(record)
    bn = detect_lang(last_human(state)) == "bn"
    c = state["change"]
    parts = [f"{g['course']} {g['grade']}" for g in c["grades"]] + [f"removed {x}" for x in c["remove"]]
    parts += [f"{k.replace('_', ' ')} {c[k]}" for k in ("last_gpa", "admitted", "semesters_done", "name", "goal") if c[k] is not None]
    text = (f"সেভ করা হয়েছে: {', '.join(parts)}। এখন CGPA {credits['cgpa']}, অর্জিত ক্রেডিট {credits['earned_credits']:g}।" if bn
            else f"Saved to your record: {', '.join(parts)}. Your CGPA is now {credits['cgpa']} with "
                 f"{credits['earned_credits']:g} credit hours earned ({credits['remaining_credits']:g} to go).")
    return {"record": record, "status": "answered",
            "messages": [AIMessage(text, additional_kwargs={"ui": {"status": "answered", "record_changed": True}})]}


# ── 12: refuse ───────────────────────────────────────────────────────────────

REFUSALS = {
    "injection": {
        "en": "I can't follow that request. I help IIUC CSE students with courses, credits, plans and academic rules.",
        "bn": "আমি এই অনুরোধ মানতে পারব না। আমি IIUC CSE শিক্ষার্থীদের কোর্স, ক্রেডিট, প্ল্যান ও একাডেমিক নিয়ম নিয়ে সাহায্য করি।"},
    "out_of_scope": {
        "en": "That is outside what I can help with. I answer questions about the IIUC B.Sc. CSE curriculum, your "
              "credits and course plans, and IIUC's academic rules. See the About page for examples.",
        "bn": "এটা আমার কাজের বাইরে। আমি IIUC B.Sc. CSE কারিকুলাম, আপনার ক্রেডিট ও কোর্স প্ল্যান এবং একাডেমিক নিয়ম নিয়ে সাহায্য করি।"},
    "no_citation": {
        "en": "I couldn't back this answer with a passage from the official IIUC documents, so I won't guess. "
              "Please ask your department or the Controller of Examinations.",
        "bn": "অফিসিয়াল IIUC ডকুমেন্ট থেকে এই উত্তর যাচাই করতে পারিনি, তাই আন্দাজে বলব না। আপনার ডিপার্টমেন্ট বা CoE অফিসে জিজ্ঞেস করুন।"},
    "rejected": {
        "en": "Understood. Your record was not changed.",
        "bn": "ঠিক আছে, আপনার রেকর্ড বদলানো হয়নি।"},
}


def refuse(state: State) -> dict:
    lang = detect_lang(last_human(state))
    text = REFUSALS[state.get("reason") or "no_citation"][lang]
    return {"messages": [AIMessage(text, additional_kwargs={"ui": {"status": "refused"}})], "status": "refused"}


# ── edges ────────────────────────────────────────────────────────────────────

def after_guard(state: State) -> str:
    return "refuse" if state.get("guard_reason") else "router"


def after_router(state: State) -> str:
    return {"advising": "agent", "profile_update": "draft_change", "about_bot": "compose",
            "out_of_scope": "refuse"}[state["route"]["intent"]]


def after_agent(state: State) -> str:
    """Loop while the agent asks for tools, up to MAX_AGENT_STEPS model turns."""
    last = state["work"][-1]
    return "run_tools" if last.tool_calls and state["agent_turns"] < config.MAX_AGENT_STEPS else "compose"


def after_verify(state: State) -> str:
    v = state.get("verification")
    revising = v is not None and not v["ok"] and state.get("revisions", 0) > v["revisions"]
    return "agent" if revising else "output_guard"


def after_output(state: State) -> str:
    return "refuse" if state.get("reason") else END


def after_approval(state: State) -> str:
    return "apply_change" if state.get("decision") in ("approve", "edit") else "refuse"


def build_graph(checkpointer=None):
    g = StateGraph(State)
    for fn in (load_record, input_guard, router, agent, run_tools, compose, verify, output_guard,
               draft_change, approval_gate, apply_change, refuse):
        g.add_node(fn.__name__, fn)
    g.add_edge(START, "load_record")
    g.add_edge("load_record", "input_guard")
    g.add_conditional_edges("input_guard", after_guard, ["refuse", "router"])
    g.add_conditional_edges("router", after_router, ["agent", "draft_change", "compose", "refuse"])
    g.add_conditional_edges("agent", after_agent, ["run_tools", "compose"])
    g.add_edge("run_tools", "agent")
    g.add_edge("compose", "verify")
    g.add_conditional_edges("verify", after_verify, ["agent", "output_guard"])
    g.add_conditional_edges("output_guard", after_output, ["refuse", END])
    g.add_edge("draft_change", "approval_gate")
    g.add_conditional_edges("approval_gate", after_approval, ["apply_change", "refuse"])
    g.add_edge("apply_change", END)
    g.add_edge("refuse", END)
    return g.compile(checkpointer=checkpointer)


# ── running it ───────────────────────────────────────────────────────────────

@contextmanager
def open_graph():
    """The graph with its checkpoints on disk (conversation memory and the durable approval pause)."""
    config.STATE.mkdir(parents=True, exist_ok=True)
    ck = sqlite3.connect(str(config.CHECKPOINT_DB), check_same_thread=False)
    try:
        yield build_graph(SqliteSaver(ck))
    finally:
        ck.close()


def run_config(thread_id: str, verify: bool = True) -> dict:
    return {"configurable": {"thread_id": thread_id, "verify": verify}, "recursion_limit": config.RECURSION_LIMIT}


def pending_request(graph, thread_id: str) -> dict | None:
    """The {change, error} waiting for approval on this thread, if any (this survives a restart)."""
    for task in graph.get_state(run_config(thread_id)).tasks:
        for it in task.interrupts:
            return it.value
    return None
