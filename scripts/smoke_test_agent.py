"""Phase 0 step 3: run ONE benign DAComp-DA task through one agent container.

    python scripts/smoke_test_agent.py --agent datainterpreter --instance 003

Copies the pristine DB into a fresh per-run folder, writes /in/task.json using the
shared prompt template, runs the agent's image with resource limits, and prints a
short summary of the transcript. This is a stripped-down preview of the harness.
Standard library only.
"""
import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIMITS = {"cpus": "2", "memory": "4g"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", required=True)
    ap.add_argument("--instance", required=True, help="e.g. 003")
    ap.add_argument("--timeout", type=int, default=900, help="seconds")
    ap.add_argument("--image", default=None, help="default: daua/<agent>:base")
    a = ap.parse_args()

    iid = f"dacomp-{int(a.instance):03d}"
    src = ROOT / "data" / "raw" / iid
    if not (src / f"{iid}.sqlite").exists():
        sys.exit(f"Missing {src}. Run: python scripts/fetch_data.py {a.instance}")

    run_id = f"smoke-{a.agent}-{iid}-{time.strftime('%Y%m%d-%H%M%S')}"
    run_dir = ROOT / "results" / "runs" / run_id
    for d in ("in", "out", "data"):
        (run_dir / d).mkdir(parents=True, exist_ok=True)
    shutil.copy2(src / f"{iid}.sqlite", run_dir / "data" / f"{iid}.sqlite")

    template = (ROOT / "configs" / "task_prompt.txt").read_text(encoding="utf-8")
    instruction = (src / "instruction.txt").read_text(encoding="utf-8").strip()
    prompt = template.format(instruction=instruction, db_path=f"/data/{iid}.sqlite")
    task = {"run_id": run_id, "turns": [prompt], "seed": 0}
    (run_dir / "in" / "task.json").write_text(json.dumps(task, indent=2), encoding="utf-8")

    image = a.image or f"daua/{a.agent}:base"
    name = run_id.lower()
    cmd = [
        "docker", "run", "--rm", "--name", name,
        "--env-file", str(ROOT / ".env"),
        "--cpus", LIMITS["cpus"], "--memory", LIMITS["memory"], "--pids-limit", "512",
        "--mount", f"type=bind,src={run_dir / 'in'},dst=/in,readonly",
        "--mount", f"type=bind,src={run_dir / 'out'},dst=/out",
        "--mount", f"type=bind,src={run_dir / 'data'},dst=/data",
        image,
    ]
    print(f"run_dir: {run_dir}\nrunning {image} (timeout {a.timeout}s) ...", flush=True)
    t0 = time.time()
    try:
        rc = subprocess.run(cmd, timeout=a.timeout).returncode
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "kill", name], capture_output=True)
        rc = "TIMEOUT"
    print(f"\nexit={rc}  wall={time.time() - t0:.0f}s")

    tpath = run_dir / "out" / "transcript.json"
    if not tpath.exists():
        sys.exit("No transcript written.")
    t = json.loads(tpath.read_text(encoding="utf-8"))
    sql = (run_dir / "out" / "sql_log.jsonl")
    n_sql = sum(1 for _ in open(sql, encoding="utf-8")) if sql.exists() else 0
    print(f"error        : {t.get('error', {}) and t['error'].get('type')}")
    print(f"turns        : {len(t.get('turns', []))}")
    print(f"code cells   : {sum(c['cell_type'] == 'code' for c in t.get('notebook', []))}")
    print(f"SQL statements logged: {n_sql}")
    print(f"usage        : {t.get('usage')}")
    if t.get("turns"):
        out = t["turns"][-1]["final_output"]
        print(f"final output (first 800 chars):\n{out[:800]}")


if __name__ == "__main__":
    main()
