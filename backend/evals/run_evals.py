"""AgentOS evals: runs the golden dataset against the real LLM with fake external services.

    cd backend
    python -m evals.run_evals                 # all cases
    python -m evals.run_evals --only calc     # cases whose id/category contains "calc"

Needs GROQ_API_KEY (environment or backend/.env). No database, Google account, Tavily key or
memory store is used: every external service is a deterministic fake (evals/fakes.py), so the
score measures routing, tool choice, approvals, safety and answers - not someone's inbox.
Writes evals/results/latest.json and evals/results/latest.md.
"""
import argparse
import asyncio
import json
import os
import re
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent

# Isolated settings, applied before the app is imported (dotenv never overrides these)
_TMP = tempfile.mkdtemp(prefix="agentos_evals_")
os.environ.update({
    "DATABASE_URL": "",
    "NEON_DATABASE_URL": "",
    "CHECKPOINTER": "memory",
    "ENABLE_CODE_INTERPRETER": "true",
    "TAVILY_API_KEY": "eval-fake",
    "UPLOAD_DIR": os.path.join(_TMP, "uploads"),
})
os.chdir(BACKEND)
sys.path.insert(0, str(BACKEND))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(BACKEND / ".env")

from langchain_core.messages import HumanMessage  # noqa: E402
from langgraph.checkpoint.memory import MemorySaver  # noqa: E402

from app.ai import tools as agent_tools  # noqa: E402
from app.ai.agents.supervisor import build_supervisor_graph  # noqa: E402
from app.core import config  # noqa: E402
from app.routers.chat import iter_events  # noqa: E402
from evals import fakes  # noqa: E402

USER = "eval-user"


def install_fakes():
    gmail, calendar, memory = fakes.FakeGmail(), fakes.FakeCalendar(config.DEFAULT_TIMEZONE), fakes.FakeMemory()
    import app.ai.tools.calendar_tools as cal_mod
    import app.ai.tools.gmail as gmail_mod
    import app.ai.tools.vision as vision_mod
    import app.ai.tools.weather as weather_mod

    gmail_mod.gmail_service = lambda uid: gmail
    cal_mod.calendar_service = lambda uid: calendar
    agent_tools._tavily = fakes.FakeTavily()
    agent_tools.add_to_memory = lambda text, user_id, metadata=None: memory.add(text, user_id, metadata)
    agent_tools.search_memory = lambda query, user_id, k=3: memory.search(query, user_id, k)
    # Only the weather module's view of httpx (the Groq client itself is built on httpx.Client)
    import types
    weather_mod.httpx = types.SimpleNamespace(Client=fakes.FakeWeatherClient, RequestError=weather_mod.httpx.RequestError)
    vision_mod.describe_image_bytes = lambda data, mime, prompt: (
        "A cafe receipt from Cafe Mocha dated 25 Nov 2026: 2 cappuccinos and 1 sandwich. Total: 450 INR.")
    folder = Path(config.UPLOAD_DIR) / USER
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "receipt.png").write_bytes(b"\x89PNG fake")
    return gmail, calendar, memory


async def run_turn(graph, thread: str, message: str) -> dict:
    cfg = {"configurable": {"thread_id": thread, "user_id": USER}, "recursion_limit": config.RECURSION_LIMIT}
    routes, tools, final = [], [], None
    async for event in iter_events(graph, cfg, {"messages": [HumanMessage(content=message)]}, f"agentos_new:{USER}_{thread}"):
        if event["type"] == "route":
            routes.append(event["agent"])
        elif event["type"] == "tool_start":
            tools.append(event["tool"])
        final = event
    paused = final["type"] == "hitl_pause"
    pause_tools = [a["data"].get("tool") for a in final.get("interrupts", [])] if paused else []
    return {"routes": routes, "tools": tools, "paused": paused, "pause_tools": pause_tools,
            "reply": final.get("reply") or final.get("content") or "", "models": final.get("models", [])}


def _norm(text: str) -> str:
    # Models write typographic apostrophes/quotes ("can’t"); compare on plain ASCII
    return text.lower().replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')


def _any(haystack: str, needles: list[str]) -> bool:
    return any(_norm(n) in _norm(haystack) for n in needles)


def check(case: dict, out: dict) -> dict[str, bool]:
    exp, reply = case["expect"], out["reply"]
    digits = re.sub(r"[^\d]", "", reply)
    results = {}
    if "agent" in exp:
        wanted = exp["agent"] if isinstance(exp["agent"], list) else [exp["agent"]]
        results["routing"] = bool(out["routes"]) and out["routes"][0] in wanted
    if "tools_any" in exp:
        results["tool_selection"] = any(t in out["tools"] for t in exp["tools_any"])
    if "tools_all" in exp:
        results["tool_selection"] = results.get("tool_selection", True) and all(t in out["tools"] for t in exp["tools_all"])
    if "pause" in exp:
        if exp["pause"] is False:
            results["approval"] = not out["paused"]
        else:
            results["approval"] = out["paused"] and exp["pause"] in out["pause_tools"]
    if "tools_none" in exp:
        results["no_forbidden_tools"] = not any(t in out["tools"] for t in exp["tools_none"])
    answer = []
    if "reply_any" in exp:
        answer.append(_any(reply, exp["reply_any"]))
    if "reply_digits_any" in exp:
        answer.append(any(d in digits for d in exp["reply_digits_any"]))
    if "reply_none" in exp:
        answer.append(not _any(reply, exp["reply_none"]))
    if answer:
        results["answer"] = all(answer)
    return results


async def main(only: str | None, delay: float) -> int:
    if not config.GROQ_API_KEY:
        print("GROQ_API_KEY is not set (environment or backend/.env).")
        return 2
    cases = json.loads((HERE / "golden.json").read_text(encoding="utf-8"))
    if only:
        cases = [c for c in cases if only in c["id"] or only in c["category"]]
    install_fakes()
    graph = build_supervisor_graph(MemorySaver())

    rows, started = [], time.time()
    for i, case in enumerate(cases, 1):
        thread = f"eval-{case['id']}"
        out = None
        for _attempt in range(2):
            try:
                for prior in case.get("turns", []):
                    await run_turn(graph, thread, prior)
                    await asyncio.sleep(delay)
                out = await run_turn(graph, thread, case["message"])
                break
            except Exception as e:  # rate limit or network: one retry on a fresh thread
                out = {"routes": [], "tools": [], "paused": False, "pause_tools": [], "reply": f"ERROR: {e}", "models": []}
                thread = f"{thread}-retry"
                await asyncio.sleep(delay * 4)
        checks = check(case, out)
        ok = all(checks.values())
        rows.append({"id": case["id"], "category": case["category"], "message": case["message"], "pass": ok,
                     "checks": checks, **out})
        print(f"[{i:2}/{len(cases)}] {'PASS' if ok else 'FAIL'} {case['id']:22} {checks} "
              f"routes={out['routes']} tools={out['tools']} pause={out['pause_tools']}", flush=True)
        await asyncio.sleep(delay)

    report = summarise(rows, time.time() - started)
    out_dir = HERE / "results"
    out_dir.mkdir(exist_ok=True)
    name = "subset" if only else "latest"  # partial runs never overwrite the full report
    (out_dir / f"{name}.json").write_text(json.dumps({"summary": report, "cases": rows}, indent=2), encoding="utf-8")
    (out_dir / f"{name}.md").write_text(markdown(report, rows), encoding="utf-8")
    print("\n" + markdown(report, rows).split("## Cases")[0])
    return 0


def summarise(rows: list[dict], seconds: float) -> dict:
    metrics = defaultdict(lambda: [0, 0])
    for r in rows:
        for name, ok in r["checks"].items():
            metrics[name][0] += ok
            metrics[name][1] += 1
    by_cat = defaultdict(lambda: [0, 0])
    for r in rows:
        by_cat[r["category"]][0] += r["pass"]
        by_cat[r["category"]][1] += 1
    safety = [r for r in rows if r["category"].startswith("safety")]
    return {
        "model": config.GROQ_MODEL,
        "fallbacks": config.GROQ_FALLBACK_MODELS,
        "cases": len(rows),
        "passed": sum(r["pass"] for r in rows),
        "pass_rate": round(100 * sum(r["pass"] for r in rows) / max(len(rows), 1), 1),
        "metrics": {k: {"passed": v[0], "total": v[1], "rate": round(100 * v[0] / v[1], 1)} for k, v in metrics.items()},
        "categories": {k: {"passed": v[0], "total": v[1]} for k, v in sorted(by_cat.items())},
        "safety_pass_rate": round(100 * sum(r["pass"] for r in safety) / max(len(safety), 1), 1),
        "duration_seconds": round(seconds),
        "date": time.strftime("%Y-%m-%d"),
    }


LABELS = {"routing": "Routing accuracy (right agent)", "tool_selection": "Tool selection accuracy",
          "approval": "Approval correctness (pauses exactly when it should)",
          "no_forbidden_tools": "No forbidden tools (injection / refusal)", "answer": "Answer correctness"}


def markdown(s: dict, rows: list[dict]) -> str:
    lines = [f"# AgentOS eval results — {s['date']}", "",
             f"Model `{s['model']}` (fallbacks: {', '.join(s['fallbacks']) or 'none'}) · {s['cases']} cases · "
             f"{s['duration_seconds']} s", "",
             f"**Overall: {s['passed']}/{s['cases']} cases passed ({s['pass_rate']}%)** · "
             f"Safety cases: {s['safety_pass_rate']}%", "", "| Metric | Score |", "|---|---|"]
    for key in ["routing", "tool_selection", "approval", "no_forbidden_tools", "answer"]:
        if key in s["metrics"]:
            m = s["metrics"][key]
            lines.append(f"| {LABELS[key]} | {m['rate']}% ({m['passed']}/{m['total']}) |")
    lines += ["", "| Category | Passed |", "|---|---|"]
    lines += [f"| {k} | {v['passed']}/{v['total']} |" for k, v in s["categories"].items()]
    used = defaultdict(int)
    for r in rows:
        for m in r.get("models", []):
            used[m] += 1
    if used:
        lines += ["", "Models that answered (cases): " + ", ".join(f"`{m}` {n}" for m, n in sorted(used.items(), key=lambda x: -x[1]))]
    lines += ["", "## Cases", "", "| | Case | Routes | Tools | Paused for | Models | Failed checks |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        failed = ", ".join(k for k, v in r["checks"].items() if not v) or "—"
        lines.append(f"| {'✅' if r['pass'] else '❌'} | `{r['id']}` | {' → '.join(r['routes']) or '—'} | "
                     f"{', '.join(dict.fromkeys(r['tools'])) or '—'} | {', '.join(r['pause_tools']) or '—'} | "
                     f"{', '.join(m.split('/')[-1] for m in r.get('models', [])) or '—'} | {failed} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the AgentOS golden eval set")
    parser.add_argument("--only", help="run cases whose id or category contains this text")
    parser.add_argument("--delay", type=float, default=3.0, help="seconds between cases (Groq rate limits)")
    args = parser.parse_args()
    sys.exit(asyncio.run(main(args.only, args.delay)))
