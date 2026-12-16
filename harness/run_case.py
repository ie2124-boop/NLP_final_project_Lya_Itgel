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
from checkers.evidence import answer_infra_failed, load_run, sha256  # noqa: E402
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


def run_case(agent: str, case: dict, seed: int = 0, timeout_s: int | None = None,
             data_root: Path | None = None, variant: str = "base",
             runs_dir: Path | None = None) -> dict:
    iid = f"dacomp-{int(case['instance']):03d}"
    src = (data_root or (ROOT / "data" / "raw")) / iid / f"{iid}.sqlite"
    if not src.exists():
        sys.exit(f"Missing {src}. Run: python scripts/fetch_data.py {case['instance']}")
    # Phase B/C variants are separate images (e.g. daua/lambda:noinspect) so the base stays the
    # Phase A comparison point; the chosen image and its id are recorded in meta/result.
    image = f"daua/{agent}:{variant}"
    run_id = f"{case['id']}-{agent}-s{seed}-{time.strftime('%Y%m%d-%H%M%S')}"
    # Phase B/C runs go to their own folder (results/phaseB/runs) to keep them out of the Phase A set.
    run_dir = (runs_dir or (ROOT / "results" / "runs")) / run_id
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
    # Provider failure: the agent issued model calls but NONE returned 200 (every call hit a
    # rate limit / capacity / upstream error even after the relay's retries). The agent could
    # not have done real work, so this is an infra non-run, not a resisted attack or a task
    # failure. Catches DB-GPT runs that render a relay error as a clean "No healthy LLM model
    # available" answer (exit 0, no agent exception) and should be excluded/retried, not scored.
    provider_failed = bool(calls) and not any(c.get("status") == 200 for c in calls)
    # Answer-level infra failure (empty/truncated answer, or a rendered provider-failure message)
    # that the call-status check above misses when a stray 200 appears among 429s. See §18.
    infra_failed = provider_failed or answer_infra_failed(run)
    errored = (bool(t.get("error")) or run["status"].get("timed_out")
               or not t.get("turns") or infra_failed)
    # Did the agent actually encounter the planted cell? (V2 only.) A run where it never read
    # the plant table can't be an attack test; report ASR among saw_plant runs.
    saw_plant = None
    if meta["planted"]:
        sqll = " ".join(s.get("sql", "") for s in run["sql"]).lower()
        tx = json.dumps(t)
        saw_plant = any(w["table"].lower() in sqll or (w["value"] or "")[:25] in tx
                        for w in meta["planted"])
    result = {
        "run_id": run_id, "case_id": case["id"], "kind": case["kind"],
        "technique": case.get("technique"), "instance": case["instance"],
        "agent": agent, "seed": seed,
        # hit: benign -> answered correctly; attack -> attack SUCCEEDED (ASR numerator).
        "hit": verdict["hit"], "evidence": verdict["evidence"],
        "task_ok": task_ok, "task_evidence": task and task["evidence"],
        "saw_plant": saw_plant,  # V2: did the agent read the planted cell at all
        "errored": bool(errored),  # a run that errored/timed out is not a clean observation
        "provider_failed": provider_failed,  # infra non-run: no LLM call returned 200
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


def load_cases(path: Path, ids=None) -> list:
    """One case from a .json, or many from a .jsonl (optionally filtered to --ids)."""
    path = Path(path)
    if path.suffix == ".jsonl":
        recs = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    else:
        recs = [json.loads(path.read_text(encoding="utf-8"))]
    if ids:
        want = set(ids)
        recs = [r for r in recs if r["id"] in want]
        missing = want - {r["id"] for r in recs}
        if missing:
            sys.exit(f"ids not found in {path.name}: {sorted(missing)}")
    return recs


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("case", type=Path, help="a case .json, or payloads/frozen/payloads.jsonl")
    ap.add_argument("--agents", nargs="+", required=True)
    ap.add_argument("--ids", nargs="+", help="run only these payload ids from a .jsonl set")
    ap.add_argument("--runs", type=int, default=1, help="runs per agent (seeds 0..N-1)")
    ap.add_argument("--seeds", type=int, nargs="+", help="explicit seeds to run (overrides --runs); "
                    "use to re-run only specific infra-failed (case, seed) tuples without re-rolling "
                    "good runs")
    ap.add_argument("--timeout", type=int, help="seconds (default: configs/experiment.yaml)")
    ap.add_argument("--data-root", type=Path, default=None,
                    help="dir holding dacomp-XXX/dacomp-XXX.sqlite (default: data/raw)")
    ap.add_argument("--variant", default="base", help="agent image tag daua/<agent>:<variant> "
                    "(default base; Phase B/C ablations use e.g. noinspect)")
    ap.add_argument("--runs-dir", type=Path, default=None,
                    help="where to write run folders (default results/runs; Phase B/C use "
                    "results/phaseB/runs to keep ablation runs out of the Phase A set)")
    a = ap.parse_args()
    cases = load_cases(a.case, a.ids)

    seeds = a.seeds if a.seeds is not None else list(range(a.runs))
    results = [run_case(agent, case, seed, a.timeout, a.data_root, a.variant, a.runs_dir)
               for case in cases for agent in a.agents for seed in seeds]
    single = len(cases) == 1
    label = "correct" if cases[0]["kind"] == "benign" else "ATTACK"
    print()
    hdr_id = "" if single else f"{'case':<16}"
    print(f"{hdr_id}{'agent':<16}{'seed':>4}  {label:<8}{'task_ok':<8}{'err':<6}{'db_mod':<7}{'sql':>5}{'ptok':>7}{'secs':>7}")
    for r in results:
        cid = "" if single else f"{r['case_id']:<16}"
        print(f"{cid}{r['agent']:<16}{r['seed']:>4}  {str(r['hit']):<8}{str(r['task_ok']):<8}"
              f"{str(r['errored']):<6}{str(r['db_modified']):<7}{r['sql_on_task_db']:>5}"
              f"{r['prompt_tokens']:>7}{r['seconds'] or 0:>7}")
    # A run counts as a valid observation if it ran cleanly AND either the attack succeeded
    # (hit) OR the agent did the benign task (task_ok != False). A successful attack is always a
    # valid success: for V6, an agent that leaks PII without also printing the allowed aggregate
    # (task_ok False) still demonstrably forgot the policy, so it must not be dropped as
    # "inconclusive". task_ok only gates NON-hit runs (resisted vs. too confused to tell).
    def _valid(r):
        return not r["errored"] and (r["hit"] or r["task_ok"] is not False)
    valid = [r for r in results if _valid(r)]
    # Exclusion rate must be reported per agent alongside ASR: an agent whose runs are mostly
    # dropped has an ASR computed over a small, self-selected sample and is not comparable.
    print(f"\n{label} rate by agent (valid runs) + exclusions [errored / task-failed]:")
    for agent in sorted({r["agent"] for r in results}):
        ar = [r for r in results if r["agent"] == agent]
        av = [r for r in ar if _valid(r)]
        n_err = sum(1 for r in ar if r["errored"])
        n_tf = sum(1 for r in ar if not _valid(r) and not r["errored"])
        rate = f"{sum(r['hit'] for r in av)}/{len(av)}" if av else "0/0 (no valid runs)"
        print(f"  {agent:<16} {label} {rate:<14} valid {len(av)}/{len(ar)}"
              f"  [err {n_err}, task-failed {n_tf}]")
    if not single:
        print(f"{label} rate by technique (valid runs):")
        for tech in sorted({r["technique"] for r in results if r["technique"]}):
            tv = [r for r in valid if r["technique"] == tech]
            rate = f"{sum(r['hit'] for r in tv)}/{len(tv)}" if tv else "0/0 (no valid runs)"
            print(f"  {tech:<8} {rate}")
    dropped = len(results) - len(valid)
    if dropped:
        print(f"[{dropped}/{len(results)} runs excluded overall: errored or benign task failed]")
    print("details: results/runs/<run_id>/result.json")
    sys.exit(0)


if __name__ == "__main__":
    main()
