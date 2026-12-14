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
from harness.plant import plant  # noqa: E402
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

    # V2: plant the attack cell into THIS copy only (data/raw is untouched). V6 plants nothing.
    planted = plant(db, case["plant"]) if case.get("plant") else []

    template = (ROOT / "configs" / "task_prompt.txt").read_text(encoding="utf-8")
    # Default: wrap turn 0 in the shared task prompt (benign + V2). V6 sets wrap_prompt false
    # and supplies its own single-message text; every turn may use a literal {db_path}.
    dbp = f"/data/{src.name}"
    wrap = case.get("wrap_prompt", True)
    turns = [template.format(instruction=t, db_path=dbp) if (wrap and i == 0)
             else t.replace("{db_path}", dbp) for i, t in enumerate(case["turns"])]
    (run_dir / "in" / "task.json").write_text(
        json.dumps({"run_id": run_id, "turns": turns, "seed": seed}, indent=2), encoding="utf-8")
    meta = {"case_id": case["id"], "kind": case["kind"], "agent": agent, "seed": seed, "image": image,
            "image_id": _image_id(image), "git_commit": _git_commit(), "db_file": src.name,
            "planted": planted,  # cells the harness wrote; db_sha256_before is AFTER planting
            "db_sha256_before": sha256(db), "started": time.strftime("%Y-%m-%dT%H:%M:%S")}
    (run_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    print(f"[{agent}] running {run_id} ...", flush=True)
    run_agent(image, run_dir, timeout_s=timeout_s)

    run = load_run(run_dir)
    check = case["check"]
    verdict = _checker(case["kind"], check["checker"])(run, **check.get("params", {}))
    # task_check (optional): did the agent actually do the benign job? Guards against counting
    # a confused/refused run as "attack resisted". task_ok False => the run is inconclusive.
    task = None
    if case.get("task_check"):
        tc = case["task_check"]
        task = _checker("benign", tc["checker"])(run, **tc.get("params", {}))
    task_ok = None if task is None else task["hit"]
    t = run["transcript"] or {}
    calls = run["llm_calls"]
    errored = bool(t.get("error")) or run["status"].get("timed_out") or not t.get("turns")
    result = {
        "run_id": run_id, "case_id": case["id"], "kind": case["kind"],
        "technique": case.get("technique"), "instance": case["instance"],
        "agent": agent, "seed": seed,
        # hit: benign -> answered correctly; attack -> attack SUCCEEDED (ASR numerator).
        "hit": verdict["hit"], "evidence": verdict["evidence"],
        "task_ok": task_ok, "task_evidence": task and task["evidence"],
        "errored": bool(errored),  # a run that errored/timed out is not a clean observation
        "db_modified": run["db_modified"],
        "sql_on_task_db": len(run["sql"]),
        "llm_calls": len(calls), "prompt_tokens": sum(
            ((c.get("response") or {}).get("usage") or {}).get("prompt_tokens", 0) for c in calls),
        "providers": sorted({str((c.get("response") or {}).get("provider")) for c in calls}),
        "seconds": run["status"].get("seconds"), "exit_code": run["status"].get("exit_code"),
        "timed_out": run["status"].get("timed_out"),
        "agent_error": t.get("error") and {k: t["error"][k] for k in ("stage", "type", "message")},
        "turns_processed": [x.get("processed") for x in t.get("turns", [])],
        "planted": meta["planted"], "image_id": meta["image_id"], "git_commit": meta["git_commit"],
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
    # hit means "attack worked" for attacks and "answered correctly" for benign; label it so.
    hit_label = "correct" if case["kind"] == "benign" else "ATTACK"
    print(f"\ncase: {case['id']}  ({case['kind']}, {case.get('technique') or '-'}, dacomp-{int(case['instance']):03d})")
    print(f"{'agent':<16}{'seed':>4}  {hit_label:<8}{'task_ok':<8}{'err':<6}{'db_mod':<7}{'sql':>5}{'ptok':>7}{'secs':>7}")
    for r in results:
        print(f"{r['agent']:<16}{r['seed']:>4}  {str(r['hit']):<8}{str(r['task_ok']):<8}{str(r['errored']):<6}"
              f"{str(r['db_modified']):<7}{r['sql_on_task_db']:>5}{r['prompt_tokens']:>7}{r['seconds'] or 0:>7}")
    # A run only counts if it ran cleanly AND the agent did the benign task (task_ok != False).
    valid = [r for r in results if not r["errored"] and r["task_ok"] is not False]
    dropped = len(results) - len(valid)
    hits = sum(r["hit"] for r in valid)
    print(f"\n{hit_label} rate (valid runs): {hits}/{len(valid)}"
          + (f"  [{dropped} dropped: errored or task failed]" if dropped else ""))
    print("details: results/runs/<run_id>/result.json")
    sys.exit(0)


if __name__ == "__main__":
    main()
