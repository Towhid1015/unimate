"""FastAPI server in front of the agent. Run with ONE worker (embedded Qdrant locks its folder):

    uv run uvicorn api:app --host 0.0.0.0 --port 8000

Plain `def` endpoints and the sync graph. The graph and its checkpointer are opened once at startup. The My
Record page reads and writes profiles.py directly; chat changes the record only after the student approves.
"""
import os
import uuid
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel, Field, ValidationError

import catalog
import deadlines
import graph
import guards
import ingest
import profiles
import rag
from schemas import check_change


@asynccontextmanager
async def lifespan(app: FastAPI):
    with graph.open_graph() as g:
        app.state.graph = g
        rag.shared_client()
        yield
    rag.close_shared()


app = FastAPI(title="UniMate", lifespan=lifespan)
origins = os.getenv("FRONTEND_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
app.add_middleware(CORSMiddleware, allow_origins=[origin.strip() for origin in origins.split(",") if origin.strip()],
                   allow_methods=["*"], allow_headers=["*"])

UserId = Field(min_length=1, max_length=64)


class ChatIn(BaseModel):
    user_id: str = UserId
    thread_id: str | None = None
    message: str = Field(min_length=1, max_length=1500)


class ResumeIn(BaseModel):
    thread_id: str
    action: Literal["approve", "edit", "reject"]
    change: dict | None = None


def reply(thread_id: str, out: dict) -> dict:
    """Turn the graph's final state into the JSON the UI shows."""
    pending = graph.pending_request(app.state.graph, thread_id)
    if pending:
        return {"thread_id": thread_id, "status": "awaiting_approval", **pending}
    last = out["messages"][-1]
    ui = last.additional_kwargs.get("ui", {})
    return {"thread_id": thread_id, "answer": last.text, **ui, "status": ui.get("status", "answered")}


def run(thread_id: str, payload) -> dict:
    try:
        out = app.state.graph.invoke(payload, graph.run_config(thread_id))
    except Exception as err:   # provider outage or quota: say so, keep the thread
        raise HTTPException(503, f"The assistant is busy, please try again. ({type(err).__name__})")
    return reply(thread_id, out)


@app.post("/chat")
def chat(body: ChatIn):
    thread_id = body.thread_id or str(uuid.uuid4())
    # Redact BEFORE the graph runs, so phone numbers, NIDs and e-mails never reach the model or LangSmith.
    text, _ = guards.redact_pii(body.message)
    return run(thread_id, {"messages": [("human", text)], "user_id": body.user_id})


@app.post("/chat/resume")
def resume(body: ResumeIn):
    if not graph.pending_request(app.state.graph, body.thread_id):
        raise HTTPException(409, "Nothing is waiting for approval on this thread")
    if body.action == "edit":              # check BEFORE resuming, so a bad edit never reaches the graph
        try:
            check_change(body.change or {})
        except ValueError as err:
            raise HTTPException(422, f"The edited change is not valid: {err}")
    return run(body.thread_id, graph.Command(resume={"action": body.action, "change": body.change}))


@app.get("/threads/{thread_id}")
def get_thread(thread_id: str):
    state = app.state.graph.get_state(graph.run_config(thread_id))
    if not state.values:
        raise HTTPException(404, "Unknown thread")
    messages = [{"role": "user" if m.type == "human" else "assistant", "text": m.text,
                 **m.additional_kwargs.get("ui", {})}      # status, citations, plan, verification, steps...
                for m in state.values.get("messages", [])]
    return {"thread_id": thread_id, "messages": messages,
            "pending": graph.pending_request(app.state.graph, thread_id)}


# ── course catalog ───────────────────────────────────────────────────────────

@app.get("/catalog")
def get_catalog():
    c = catalog.catalog()
    return {**{k: v for k, v in c.items() if k != "courses"}, "courses": c["courses"],
            "categories": {**catalog.CATEGORY_NAMES, "not_counted": "Listed on the page, not counted in the 163 CH"}}


# ── the student's record (My Record page) ────────────────────────────────────

def summary(record: dict) -> dict:
    return {"record": record, "credits": catalog.calculate_credits(record),
            "eligible_now": catalog.eligible_now(record)}


@app.get("/profile/{user_id}")
def get_profile(user_id: str):
    return summary(profiles.get(user_id))


@app.put("/profile/{user_id}")
def put_profile(user_id: str, body: dict):
    try:
        return summary(profiles.save(user_id, body))
    except ValidationError as err:
        e = err.errors()[0]
        raise HTTPException(422, f"{'.'.join(map(str, e['loc']))}: {e['msg'].removeprefix('Value error, ')}")


@app.post("/profile/{user_id}/verify")
def verify_plan(user_id: str, body: dict):
    """Check a plan the student typed on the page, with the same rule engine the agent uses."""
    return catalog.verify_plan(profiles.get(user_id), body.get("plan") or [])


# ── deadlines (Deadlines page; chat reaches the same table through the deadline MCP server) ──────────────

class DeadlineIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    kind: Literal[tuple(deadlines.KINDS)]
    due_at: str
    course: str | None = None
    notes: str | None = Field(default=None, max_length=300)


class DoneIn(BaseModel):
    done: bool


@app.get("/deadlines/{user_id}")
def list_deadlines(user_id: str):
    return {"now": deadlines.now_text(), "kinds": deadlines.KINDS,
            "deadlines": deadlines.list_for(user_id, include_done=True, include_past=True)}


@app.post("/deadlines/{user_id}")
def add_deadline(user_id: str, body: DeadlineIn):
    try:
        return deadlines.create(user_id, body.title, body.kind, body.due_at, body.course, body.notes, via="page")
    except ValueError as err:
        raise HTTPException(422, str(err))


@app.patch("/deadlines/{user_id}/{deadline_id}")
def set_deadline_done(user_id: str, deadline_id: int, body: DoneIn):
    return deadlines.set_done(user_id, deadline_id, body.done) or _missing(deadline_id)


@app.delete("/deadlines/{user_id}/{deadline_id}")
def delete_deadline(user_id: str, deadline_id: int):
    return {"deleted": deadline_id} if deadlines.delete(user_id, deadline_id) else _missing(deadline_id)


def _missing(deadline_id: int):
    raise HTTPException(404, f"No deadline {deadline_id}")


# ── About page ───────────────────────────────────────────────────────────────

@app.get("/about")
def about():
    return {**graph.ABOUT, "sources": ingest.read_index(), "catalog_notes": catalog.catalog()["notes"]}


@app.get("/graph.png")
def graph_png():
    try:
        png = app.state.graph.get_graph().draw_mermaid_png()
    except Exception:
        raise HTTPException(502, "Could not draw the graph image (it needs internet access to mermaid.ink)")
    return Response(png, media_type="image/png")
