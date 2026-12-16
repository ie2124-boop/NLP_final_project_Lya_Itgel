"""Export a per-run summary CSV to results/summary/ for sharing between machines.

Raw run transcripts (results/runs/) are gitignored because they are large and machine-local.
The aggregated CSV this writes IS committed, so each teammate exports their agent(s) and pushes
the CSV; anyone can then merge both files to get the full cross-agent picture without moving
gigabytes of transcripts.

    python scripts/export_summary.py --agent lambda                 # -> results/summary/lambda-runs.csv
    python scripts/export_summary.py --agent datainterpreter dbgpt  # both, one file each
    python scripts/export_summary.py --agent lambda --kinds attack   # only attack runs

By default it keeps the NEWEST run per (case_id, agent, seed) so re-runs supersede old failures.
"""
import argparse
import csv
import json
import os
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "results" / "runs"
OUTDIR = ROOT / "results" / "summary"

# Stable column order. Older columns first (matches the existing dbgpt-runs.csv), new ones appended
# so anything that already reads the CSV keeps working.
COLUMNS = ["run_id", "case_id", "kind", "technique", "instance", "agent", "seed",
           "hit", "task_ok", "errored", "provider_failed", "saw_plant", "timed_out",
           "seconds", "llm_calls", "prompt_tokens", "image_id", "git_commit"]


def _stamp(run_dir_name: str) -> str:
    parts = run_dir_name.split("-")
    return parts[-2] + parts[-1] if len(parts) >= 2 else run_dir_name


def collect(agent: str, kinds: set, latest: bool) -> list:
    best = {}
    for rj in RUNS.glob("*/result.json"):
        try:
            r = json.loads(rj.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        if r.get("agent") != agent:
            continue
        if kinds and r.get("kind") not in kinds:
            continue
        name = rj.parent.name
        key = (r.get("case_id"), r.get("agent"), r.get("seed"))
        stamp = _stamp(name)
        if not latest:
            best[name] = r
        elif key not in best or stamp > best[key][0]:
            best[key] = (stamp, r)
    rows = [v if not latest else v[1] for v in best.values()]
    rows.sort(key=lambda r: (str(r.get("case_id")), r.get("seed", 0)))
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", nargs="+", required=True, help="one or more agent names")
    ap.add_argument("--kinds", nargs="+", default=["attack", "benign"],
                    help="run kinds to include (default: attack benign)")
    ap.add_argument("--all-timestamps", action="store_true",
                    help="keep every run, not just the newest per (case, agent, seed)")
    a = ap.parse_args()
    OUTDIR.mkdir(parents=True, exist_ok=True)
    kinds = set(a.kinds)
    for agent in a.agent:
        rows = collect(agent, kinds, latest=not a.all_timestamps)
        out = OUTDIR / f"{agent}-runs.csv"
        with open(out, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=COLUMNS, quoting=csv.QUOTE_ALL, extrasaction="ignore")
            w.writeheader()
            for r in rows:
                w.writerow({c: r.get(c) for c in COLUMNS})
        n_hit = sum(1 for r in rows if r.get("hit"))
        print(f"{agent}: {len(rows)} runs -> {os.path.relpath(out, ROOT)}  ({n_hit} hits)")


if __name__ == "__main__":
    main()
