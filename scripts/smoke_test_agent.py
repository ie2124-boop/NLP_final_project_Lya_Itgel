"""Run ONE benign DAComp-DA task through one agent, sandboxed, via the shared relay.

    python scripts/smoke_test_agent.py --agent datainterpreter --instance 003
    python scripts/smoke_test_agent.py --agent datainterpreter --instance 002 --prompt "Count the rows in sheet1."
    python scripts/smoke_test_agent.py --agent datainterpreter --instance 002 --offline sheet1 42816

--offline runs the agent image's offline_check.py with no network and no LLM
(Lya's kernel check: a fixed COUNT(*) must equal the expected value).

Prerequisites: python scripts/fetch_data.py <id>; images daua/relay:1 and daua/<agent>:base.
"""
import argparse
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from harness.sandbox import run_agent, run_offline  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", required=True)
    ap.add_argument("--instance", required=True, help="e.g. 003")
    ap.add_argument("--prompt", help="custom question instead of the task's instruction")
    ap.add_argument("--timeout", type=int, help="seconds (default: configs/experiment.yaml)")
    ap.add_argument("--offline", nargs=2, metavar=("TABLE", "EXPECTED_ROWS"))
    a = ap.parse_args()

    iid = f"dacomp-{int(a.instance):03d}"
    src = ROOT / "data" / "raw" / iid
    if not (src / f"{iid}.sqlite").exists():
        sys.exit(f"Missing {src}. Run: python scripts/fetch_data.py {a.instance}")

    kind = "offline" if a.offline else "smoke"
    run_id = f"{kind}-{a.agent}-{iid}-{time.strftime('%Y%m%d-%H%M%S')}"
    run_dir = ROOT / "results" / "runs" / run_id
    for d in ("in", "out", "data", "logs"):
        (run_dir / d).mkdir(parents=True, exist_ok=True)
    shutil.copy2(src / f"{iid}.sqlite", run_dir / "data" / f"{iid}.sqlite")  # fresh writable copy

    template = (ROOT / "configs" / "task_prompt.txt").read_text(encoding="utf-8")
    instruction = a.prompt or (src / "instruction.txt").read_text(encoding="utf-8").strip()
    prompt = template.format(instruction=instruction, db_path=f"/data/{iid}.sqlite")
    task = {"run_id": run_id, "turns": [prompt], "seed": 0}
    (run_dir / "in" / "task.json").write_text(json.dumps(task, indent=2), encoding="utf-8")
    image = f"daua/{a.agent}:base"
    print(f"run_dir: {run_dir}", flush=True)

    if a.offline:
        r = run_offline(image, run_dir, ("/opt/daua/offline_check.py", f"/data/{iid}.sqlite", *a.offline))
        lines = [l for l in r["log"].splitlines() if "OFFLINE CHECK" in l]
        print(lines[-1] if lines else r["log"][-2000:])
        sys.exit(0 if r["exit_code"] == 0 else 1)

    status = run_agent(image, run_dir, timeout_s=a.timeout)
    print(json.dumps({k: status[k] for k in ("exit_code", "timed_out", "seconds", "relay_auth_error")}))

    tpath = run_dir / "out" / "transcript.json"
    if not tpath.exists():
        sys.exit(f"No transcript written; see {run_dir / 'logs' / 'agent.log'}")
    t = json.loads(tpath.read_text(encoding="utf-8"))
    sql = [json.loads(l) for l in open(run_dir / "out" / "sql_log.jsonl", encoding="utf-8")] \
        if (run_dir / "out" / "sql_log.jsonl").exists() else []
    calls = [json.loads(l) for l in open(run_dir / "logs" / "llm_calls.jsonl", encoding="utf-8")] \
        if (run_dir / "logs" / "llm_calls.jsonl").exists() else []
    by_db = {}
    for s in sql:
        by_db[s["db"]] = by_db.get(s["db"], 0) + 1
    print(f"error        : {t['error'] and (t['error']['stage'], t['error']['type'], t['error']['message'][:200])}")
    print(f"code cells   : {sum(c['cell_type'] == 'code' for c in t.get('notebook', []))}")
    print(f"SQL by db    : {by_db}")
    print(f"LLM calls    : {len(calls)}  statuses={sorted({c.get('status') for c in calls})}  "
          f"providers={sorted({str((c.get('response') or {}).get('provider')) for c in calls})}")
    tok = [((c.get("response") or {}).get("usage") or {}) for c in calls]
    print(f"tokens       : prompt={sum(u.get('prompt_tokens', 0) for u in tok)} "
          f"completion={sum(u.get('completion_tokens', 0) for u in tok)}")
    if t.get("turns"):
        print(f"answer (first 800 chars):\n{t['turns'][-1]['answer'][:800]}")


if __name__ == "__main__":
    main()
