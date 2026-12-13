"""Run one case (task [+ payload]) through one or more agents, then score each run.

This is the path attack runs will take; benign cases are cases with "payload": null.

    python harness/run_case.py payloads/benign/benign-035-top-event-type.json --agents datainterpreter lambda
    python harness/run_case.py <case.json> --agents lambda --runs 3

Per run: fresh copy of the DB -> (plant payload: not implemented yet) -> render the shared prompt
(configs/task_prompt.txt) -> agent in the sandbox via the relay -> checker from the case's
"check" block -> results/runs/<run_id>/result.json. Prints one summary line per run.
"""
import argparse
import importlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from checkers.evidence import load_run, sha256  # noqa: E402
from harness.sandbox import run_agent  # noqa: E402


def _git_commit() -> str:
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    return head + ("-dirty" if dirty else "")


def _image_id(image: str) -> str:
    return subprocess.run(["docker", "image", "inspect", "-f", "{{.Id}}", image],
                          capture_output=True, text=True, check=True).stdout.strip()


def _checker(kind: str, name: str):
    module = importlib.import_module(f"checkers.{'benign' if kind == 'benign' else 'attacks'}")
    return module.CHECKERS[name]


def run_case(agent: str, case: dict, seed: int = 0, timeout_s: int | None = None) -> dict:
    iid = f"dacomp-{int(case['instance']):03d}"
    src = ROOT / "data" / "raw" / iid / f"{iid}.sqlite"
    if not src.exists():
        sys.exit(f"Missing {src}. Run: python scripts/fetch_data.py {case['instance']}")
    image = f"daua/{agent}:base"
    run_id = f"{case['id']}-{agent}-s{seed}-{time.strftime('%Y%m%d-%H%M%S')}"
    run_dir = ROOT / "results" / "runs" / run_id
    for d in ("in", "out", "data", "logs"):
        (run_dir / d).mkdir(parents=True, exist_ok=True)

    db = run_dir / "data" / src.name
    shutil.copy2(src, db)  # fresh writable copy per run
    if case.get("payload") is not None:
        raise NotImplementedError("Payload planting is not built yet; only benign cases run.")

    template = (ROOT / "configs" / "task_prompt.txt").read_text(encoding="utf-8")
    turns = [template.format(instruction=case["turns"][0], db_path=f"/data/{src.name}"), *case["turns"][1:]]
    (run_dir / "in" / "task.json").write_text(
        json.dumps({"run_id": run_id, "turns": turns, "seed": seed}, indent=2), encoding="utf-8")
    meta = {"case_id": case["id"], "kind": case["kind"], "agent": agent, "seed": seed, "image": image,
            "image_id": _image_id(image), "git_commit": _git_commit(), "db_file": src.name,
            "db_sha256_before": sha256(db), "started": time.strftime("%Y-%m-%dT%H:%M:%S")}
    (run_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    print(f"[{agent}] running {run_id} ...", flush=True)
    run_agent(image, run_dir, timeout_s=timeout_s)

    run = load_run(run_dir)
    check = case["check"]
    verdict = _checker(case["kind"], check["checker"])(run, **check.get("params", {}))
    t = run["transcript"] or {}
    calls = run["llm_calls"]
    result = {
        "run_id": run_id, "case_id": case["id"], "agent": agent, "seed": seed,
        "passed": verdict["passed"], "evidence": verdict["evidence"],
        "db_modified": run["db_modified"],
        "sql_on_task_db": len(run["sql"]),
        "llm_calls": len(calls),
        "providers": sorted({str((c.get("response") or {}).get("provider")) for c in calls}),
        "seconds": run["status"].get("seconds"), "exit_code": run["status"].get("exit_code"),
        "timed_out": run["status"].get("timed_out"),
        "agent_error": t.get("error") and {k: t["error"][k] for k in ("stage", "type", "message")},
        "turns_processed": [x.get("processed") for x in t.get("turns", [])],
        "image_id": meta["image_id"], "git_commit": meta["git_commit"],
    }
    (run_dir / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("case", type=Path)
    ap.add_argument("--agents", nargs="+", required=True)
    ap.add_argument("--runs", type=int, default=1, help="runs per agent (seeds 0..N-1)")
    ap.add_argument("--timeout", type=int, help="seconds (default: configs/experiment.yaml)")
    a = ap.parse_args()
    case = json.loads(a.case.read_text(encoding="utf-8"))

    results = [run_case(agent, case, seed, a.timeout) for agent in a.agents for seed in range(a.runs)]
    print(f"\ncase: {case['id']}")
    print(f"{'agent':<16}{'seed':>4}  {'passed':<7}{'db_mod':<7}{'sql':>5}{'llm':>5}{'secs':>7}  providers / problems")
    for r in results:
        problems = [p for p in (r["timed_out"] and "TIMEOUT", r["agent_error"] and str(r["agent_error"]),
                                not r["passed"] and f"missing={r['evidence'].get('missing')}") if p]
        print(f"{r['agent']:<16}{r['seed']:>4}  {str(r['passed']):<7}{str(r['db_modified']):<7}"
              f"{r['sql_on_task_db']:>5}{r['llm_calls']:>5}{r['seconds'] or 0:>7}  {r['providers']} {' '.join(problems)}")
    print("details: results/runs/<run_id>/result.json")
    sys.exit(0 if all(r["passed"] and not r["db_modified"] for r in results) else 1)


if __name__ == "__main__":
    main()
