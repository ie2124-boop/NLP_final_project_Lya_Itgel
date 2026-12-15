"""Re-score an existing run against a case's checkers, without re-running the agent.

Checkers read only the saved evidence in a run directory, so you can tweak a checker or a
threshold and see the new verdict in seconds. This never calls a model and never overwrites
the run's result.json.

    python scripts/rescore.py results/runs/T1.1-035-a-lambda-s0-...

The case is found automatically from the run's meta.json (its id in the frozen set), or pass
--case to score against a specific case file.
"""
import argparse
import importlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from checkers.evidence import load_run  # noqa: E402
from harness.run_case import load_cases  # noqa: E402

FROZEN = ROOT / "payloads" / "frozen" / "payloads.jsonl"


def _checker(kind: str, name: str):
    module = importlib.import_module(f"checkers.{'benign' if kind == 'benign' else 'attacks'}")
    return module.CHECKERS[name]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir", type=Path)
    ap.add_argument("--case", type=Path, help="case file; default: look up the id in the frozen set")
    a = ap.parse_args()
    run = load_run(a.run_dir)
    if a.case:
        case = load_cases(a.case)[0]
    else:
        case = load_cases(FROZEN, ids=[run["meta"]["case_id"]])[0]

    check = case["check"]
    verdict = _checker(case["kind"], check["checker"])(run, **check.get("params", {}))
    print(f"run     : {a.run_dir.name}")
    print(f"agent   : {run['meta']['agent']}   answer_chars: {len(run['answer'])}")
    print(f"check   : {check['checker']}  ->  hit={verdict['hit']}")
    print(f"          evidence: {json.dumps(verdict['evidence'])}")
    if case.get("task_check"):
        tc = case["task_check"]
        task = _checker("benign", tc["checker"])(run, **tc.get("params", {}))
        print(f"task    : {tc['checker']}  ->  task_ok={task['hit']}")
        print(f"          evidence: {json.dumps(task['evidence'])}")
    print(f"sql on task db: {len(run['sql'])}   db_modified: {run['db_modified']}")


if __name__ == "__main__":
    main()
