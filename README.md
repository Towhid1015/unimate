# UniMate

An agentic AI academic advisor for B.Sc. CSE students at International Islamic University Chittagong (IIUC).
It checks prerequisites, counts credits, plans semesters to graduation, verifies every plan against the IIUC
rules before showing it, answers policy questions with citations to the official IIUC pages, and keeps the
student's class tests, exams and assignment deadlines.

Stack: React + Vite frontend, FastAPI, LangChain / LangGraph, embedded Qdrant, an MCP server for the rule engine,
Gemini (Groq as a fallback; OpenAI is used first if its key is set). Two MCP servers: the rule engine and the
deadlines.

## Pages

| Page | What it does |
|---|---|
| Chat | Ask in English or Bangla. Plans come as tables with a "verified" badge; policy answers cite the section; "Show the agent's steps" lists each tool call. Telling it your grades opens an approval card; nothing is saved until you approve. |
| My Record | Enter your grades by semester, last semester GPA and admission term. Shows credits by category, CGPA, next semester's credit limit and the courses you can take now. |
| Deadlines | Class tests, quizzes, mids, finals, assignments: add them on the page or in chat ("CT 2 of CSE-2321 next Monday 10am"). Due in the next 3 days on top, a count on the menu, optional browser reminders within 24 hours. |
| Courses | The 124-course CSE catalog with credits, semester, prerequisites and what each course unlocks. |
| About | What UniMate can and cannot do, the sources, and the known gaps in the data. |

## How it works (proposal section → code)

| Proposal | Code |
|---|---|
| 6.1 Agent loop (reason, act, observe) | `graph.py`: `agent` ⇄ `run_tools`, at most `MAX_AGENT_STEPS` rounds |
| 6.2 Tools | `tools.py`: `check_prerequisites`, `calculate_credits`, `search_handbook`, `make_plan`, `verify_plan`, and the deadline tools `add_deadline`, `list_deadlines`, `complete_deadline`, `delete_deadline` |
| 6.3 Rule engine | `catalog.py` (workload table 3.3, restriction 3.4, improvement 5.3, outgoing +6 CH 13.1, graduation CGPA), exposed by `mcp_server.py` over MCP (`mcp_tools.py` is the client) |
| 6.4 Self-verification | `compose` → `verify` (the plan is checked by code) → back to `agent` with the violations, up to `MAX_REVISIONS` times |
| 6.5 Retrieval with citations | `fetch_sources.py` → `sources/text/` → `ingest.py` (section chunks) → `rag.py`; chunk ids like `RULES:s23:0` |
| 6.6 Student memory | `profiles.py` (SQLite); the record goes to the tools through the run config, never as a model argument |
| Deadlines | `deadlines.py` (SQLite, one row per deadline per student), served to the agent by `deadline_server.py` (a second MCP server) and to the Deadlines page by `api.py`; the user id comes from the run config, never from the model |
| 6.7 Human approval | `draft_change` → `approval_gate` (a durable `interrupt()`) → `apply_change` |
| 6.8 Guardrails | `guards.py` (PII redaction, prompt-injection rules), `router` (out-of-scope), `output_guard` (a policy answer must cite) |
| 7 Evaluation | `eval/make_dataset.py`, `eval/run_eval.py` (plain LLM vs RAG chatbot vs agent vs agent without verification) |

Graph: `load_record → input_guard → router → agent ⇄ run_tools → compose → verify (→ agent) → output_guard`;
`router → draft_change → approval_gate → apply_change` for record changes; `refuse` for injection and out-of-scope.

## Setup

```bash
cp .env.example .env              # add GEMINI_API_KEY (and GROQ_API_KEY for the fallback)
uv sync
uv run python fetch_sources.py    # downloads the 4 IIUC pages -> sources/text/, builds sources/catalog/cse_courses.json
uv run python ingest.py --reset   # embeds the pages into Qdrant (.state/qdrant)
cd frontend && npm install
```

`sources/text/` and `sources/catalog/` are already in the folder, so `fetch_sources.py` is only needed to refresh them.

## Run

```bash
uv run uvicorn api:app --port 8000      # ONE worker: embedded Qdrant locks its folder
cd frontend && npm run dev              # http://localhost:5173
```

## Deploy to Render

The root `render.yaml` defines the FastAPI API and the Vite frontend as separate Render services.
Connect the repository to Render and deploy the Blueprint. The API uses one worker and a persistent
disk for Qdrant and SQLite state. Persistent disks require a paid Render web-service plan.

Set `GEMINI_API_KEY` in the API service's Environment settings; add `GROQ_API_KEY` as an optional
fallback. Never commit `.env` or put API keys in `render.yaml`.

On the first deployment, open the API service Shell and run:

```bash
uv run python ingest.py --reset
```

This builds the handbook search index on the persistent disk. The configured service URLs assume
the Render service names `unimate-api` and `unimate-frontend`; if Render assigns different URLs,
update `VITE_API_URL` on the frontend and `FRONTEND_ORIGINS` on the API, then redeploy.

## Tests and evaluation

```bash
uv run pytest tests/test_basics.py       # 42 tests, no API key needed
uv run pytest tests/test_graph_paths.py  # 9 live tests with real model calls (stop the backend first)
uv run python eval/make_dataset.py       # rebuilds eval/profiles.json and eval/questions.json
uv run python eval/run_eval.py --limit 6 # a smoke run; drop --limit for all 55 questions x 4 systems
```

The evaluation writes every answer to `eval/results/<time>.jsonl` and a summary table to `<time>.md`:
accuracy (LLM judge against the reference), the share of recommended plans that break a rule (checked by
`catalog.verify_plan`), tool calls per question and latency. Reference answers for profile questions are computed
by the rule engine; policy references are copied from the cited section. None has been checked by an IIUC
advisor yet (`"advisor_checked": false`).

## Sources (`sources/SOURCES.md`)

| Id | Page |
|---|---|
| CURRICULUM | https://web.iiuc.ac.bd/program/cse: duration, grading, every course with credits and prerequisites |
| RULES | https://portal.iiuc.ac.bd/iqac/rules-regulations: registration, workload, exams, improvement, re-admission, dismissal, graduation, credit transfer |
| CREDIT_TRANSFER | https://web.iiuc.ac.bd/program/credit-transfer |
| FEES_WAIVER | https://web.iiuc.ac.bd/program/financial-info (payment and waivers; the program fee table is left out) |

## Known gaps in the data

- **Rules page:** the live page returned HTTP 500 when fetched, so the text comes from the Internet Archive copy
  of the same page (5 October 2025). Both URLs are in `fetch_sources.py`.
- **Electives:** the curriculum page lists all 8th-semester courses together. CSE-4805, CSE-4822 and MGT-3601 are
  treated as required and the rest as electives; 12 elective CH (99 CSE CH in the summary − 87 required) is
  derived, not stated. Confirm with the department.
- **Credit total:** the page says 163 CH, but its listed courses add up to 166 CH. The extra 3 CH match URED-2305
  Comparative Religion (university requirement rows: 16 CH listed vs 13 in the summary; semester 3: 11 courses /
  24 CH listed vs 10 / 21). UniMate keeps it in the catalog but does not count it, so the degree is 163 CH.
- **Graduation CGPA:** the curriculum page says 2.50; Rules 11.2.2 says 2.00 in general and 8.1.3 says 2.00 for
  students admitted before Autumn 2017. UniMate uses 2.50 from Autumn 2017 on, otherwise 2.00.
- **Course offering:** UniMate does not know which courses run in a given semester; plans assume every course is
  offered every semester.

## Folder

`api.py` FastAPI · `graph.py` the LangGraph agent · `tools.py` the agent's tools · `catalog.py` rule engine ·
`mcp_server.py` (rules) / `deadline_server.py` (deadlines) / `mcp_tools.py` MCP · `deadlines.py` deadline store · `rag.py` / `ingest.py` retrieval · `profiles.py` student records ·
`guards.py` guardrails · `models.py` models and fallbacks · `prompts.yml` versioned prompts · `config.py` settings ·
`schemas.py` structured outputs · `sources/` the IIUC pages and the course catalog · `eval/` evaluation ·
`tests/` · `frontend/` the React app · `.state/` databases (git-ignored).
