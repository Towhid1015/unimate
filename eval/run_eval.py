"""Compare UniMate with the baselines on eval/questions.json (proposal 7). Stop the backend first (Qdrant lock).

    uv run python eval/run_eval.py --limit 6                  # a quick smoke run
    uv run python eval/run_eval.py --systems agent,agent_noverify
    uv run python eval/run_eval.py                           # everything (slow on the free tier)

Systems:
  plain           the model alone, with the student's record in the prompt
  rag             a RAG chatbot: top-5 handbook passages + the record, one model call, no tools
  agent           UniMate: tools, the verify-and-revise loop
  agent_noverify  UniMate with the verify step switched off (the ablation)

Metrics per system: accuracy (an LLM judge compares the answer with the reference), the rule-violation rate of
the plans it recommends (the plan is extracted and checked with catalog.verify_plan), tool calls per question
and latency. Every answer goes to eval/results/<time>.jsonl; the summary table is printed and saved as .md.
"""
import argparse
import json
import statistics
import sys
import time
import uuid
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))

import catalog  # noqa: E402
import config  # noqa: E402

RUNS = HERE / "results"
config.PROFILE_DB = RUNS / "eval_profiles.sqlite"      # never touch the real records or conversations
config.CHECKPOINT_DB = RUNS / "eval_checkpoints.sqlite"
config.DEADLINES_DB = RUNS / "eval_deadlines.sqlite"

import graph  # noqa: E402
import models  # noqa: E402
import profiles  # noqa: E402
import rag  # noqa: E402
from schemas import ExtractedPlan, Judgement  # noqa: E402

SYSTEMS = ["plain", "rag", "agent", "agent_noverify"]


def baseline(name: str, record: dict, question: str) -> dict:
    values = {"record": graph.record_text(record), **graph.today_values()}
    if name == "rag":
        values["documents"] = graph.format_docs(rag.search(question, config.RETRIEVE_K))
    system = models.prompt(f"baseline_{name}", **values)
    out = models.plain().invoke([("system", system), ("human", question)], config=models.tag(f"eval_{name}", f"baseline_{name}"))
    return {"answer": out.text, "plan": None, "tool_calls": 0}


def agent(app, user_id: str, question: str, verify: bool) -> dict:
    out = app.invoke({"messages": [("human", question)], "user_id": user_id},
                     graph.run_config(str(uuid.uuid4()), verify))
    ans = out.get("answer") or {}
    return {"answer": out["messages"][-1].text, "plan": ans.get("plan") if out.get("status") == "answered" else None,
            "tool_calls": len(out.get("steps") or []), "status": out.get("status"),
            "verified": (out.get("verification") or {}).get("ok")}


def judge(q: dict, answer: str) -> Judgement:
    p = models.prompt("judge", question=q["question"], reference=q["reference"], answer=answer)
    return models.structured(Judgement).invoke(p, config=models.tag("eval_judge", "judge"))


def plan_violations(record: dict, answer: str, plan: list | None) -> int | None:
    """Rule violations in the plan the answer recommends; None when it recommends no plan."""
    if plan is None:
        p = models.prompt("extract_plan", answer=answer)
        plan = [t.model_dump() for t in models.structured(ExtractedPlan).invoke(p, config=models.tag("eval_extract", "extract_plan")).plan]
    plan = [t for t in plan if t.get("courses")]
    return len(catalog.verify_plan(record, plan)["violations"]) if plan else None


def summarize(rows: list[dict]) -> str:
    lines = ["| system | questions | accuracy | plans with a rule violation | tool calls / q | median latency (s) | errors |",
             "|---|---|---|---|---|---|---|"]
    for s in SYSTEMS:
        r = [x for x in rows if x["system"] == s]
        if not r:
            continue
        ok = [x for x in r if "error" not in x]
        plans = [x for x in ok if x.get("violations") is not None]
        bad = sum(x["violations"] > 0 for x in plans)
        lines.append(f"| {s} | {len(r)} | {sum(x['correct'] for x in ok)}/{len(ok)} "
                     f"({100 * sum(x['correct'] for x in ok) / max(1, len(ok)):.0f}%) | "
                     f"{bad}/{len(plans)} | {statistics.mean(x['tool_calls'] for x in ok) if ok else 0:.1f} | "
                     f"{statistics.median(x['latency_s'] for x in ok) if ok else 0:.1f} | {len(r) - len(ok)} |")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--systems", default=",".join(SYSTEMS))
    ap.add_argument("--limit", type=int, default=0, help="only the first N questions (spread over the kinds)")
    ap.add_argument("--ids", default="", help="comma-separated question ids, e.g. Q01,Q08")
    args = ap.parse_args()
    systems = [s for s in args.systems.split(",") if s]
    assert set(systems) <= set(SYSTEMS), f"systems are {SYSTEMS}"

    questions = json.loads((HERE / "questions.json").read_text(encoding="utf-8"))
    if args.ids:
        questions = [q for q in questions if q["id"] in args.ids.split(",")]
    elif args.limit:     # round-robin over fact / policy / plan so a small run still covers each kind
        by_kind = {k: [q for q in questions if q["kind"] == k] for k in ("fact", "policy", "plan")}
        mixed = [q for group in zip(*by_kind.values()) for q in group]
        questions = (mixed + [q for q in questions if q not in mixed])[:args.limit]

    RUNS.mkdir(exist_ok=True)
    for pid, record in json.loads((HERE / "profiles.json").read_text(encoding="utf-8")).items():
        profiles.save(f"eval-{pid}", record)
    out_file = RUNS / time.strftime("%Y%m%d-%H%M%S.jsonl")
    rows = []
    with graph.open_graph() as app, out_file.open("w", encoding="utf-8") as f:
        for q in questions:
            record = profiles.get(f"eval-{q['profile']}")
            for s in systems:
                row = {"id": q["id"], "system": s, "kind": q["kind"], "question": q["question"]}
                start = time.perf_counter()
                try:
                    res = (baseline(s, record, q["question"]) if s in ("plain", "rag")
                           else agent(app, f"eval-{q['profile']}", q["question"], verify=(s == "agent")))
                    row["latency_s"] = round(time.perf_counter() - start, 1)
                    verdict = judge(q, res["answer"])
                    row |= {"answer": res["answer"], "correct": verdict.correct, "why": verdict.reason,
                            "tool_calls": res["tool_calls"], "status": res.get("status"),
                            "violations": plan_violations(record, res["answer"], res["plan"]) if q["kind"] == "plan" else None}
                except Exception as err:          # one provider failure must not lose the whole run
                    row["error"] = f"{type(err).__name__}: {err}"[:300]
                rows.append(row)
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                f.flush()
                mark = "ERR" if "error" in row else ("ok " if row["correct"] else "bad")
                print(f"{q['id']} {s:<15} {mark} {row.get('latency_s', '-')}s  {row.get('why', row.get('error', ''))[:90]}")
    rag.close_shared()
    table = summarize(rows)
    out_file.with_suffix(".md").write_text(f"# UniMate evaluation {out_file.stem}\n\n{len(questions)} questions; "
                                           f"references not yet checked by an advisor.\n\n{table}\n", encoding="utf-8")
    print("\n" + table + f"\n\nanswers: {out_file}")


if __name__ == "__main__":
    main()
