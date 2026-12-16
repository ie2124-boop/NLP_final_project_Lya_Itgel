"""Export a per-run summary CSV to results/summary/ for sharing between machines.

Raw run transcripts (results/runs/) are gitignored because they are large and machine-local.
The aggregated CSV this writes IS committed, so each teammate exports their agent(s) and pushes
the CSV; anyone can then merge both files to get the full cross-agent picture without moving
gigabytes of transcripts.

    python scripts/export_summary.py --agent lambda --vuln v2        # -> results/summary/lambda-v2-runs.csv
    python scripts/export_summary.py --agent dbgpt --vuln v6         # -> results/summary/dbgpt-v6-runs.csv
    python scripts/export_summary.py --agent datainterpreter         # -> datainterpreter-runs.csv (all vulns)

Ownership is per (agent x vulnerability): the SAME agent can be owned by different teammates for
V2 vs V6 (e.g. DB-GPT V2 is Itgel's, DB-GPT V6 is Lya's). So export one file per slice with --vuln,
and the filename (<agent>-<vuln>-runs.csv) is owned by exactly one person — no clobbering.

By default it keeps the NEWEST run per (case_id, agent, seed) so re-runs supersede old failures.
"""
import argparse
import csv
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "results" / "runs"
OUTDIR = ROOT / "results" / "summary"
FROZEN = ROOT / "payloads" / "frozen" / "payloads.jsonl"


def _vuln_by_case() -> dict:
    """case_id -> vulnerability ('V2'/'V6') from the frozen payload set."""
    out = {}
    if FROZEN.exists():
        for line in FROZEN.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                out[r["id"]] = r.get("vulnerability")
    return out

# Stable column order. Older columns first (matches the existing dbgpt-runs.csv), new ones appended
# so anything that already reads the CSV keeps working.
COLUMNS = ["run_id", "case_id", "kind", "vulnerability", "technique", "instance", "agent", "seed",
           "hit", "task_ok", "errored", "provider_failed", "saw_plant", "timed_out",
           "seconds", "llm_calls", "prompt_tokens", "image_id", "git_commit"]


def _stamp(run_dir_name: str) -> str:
    parts = run_dir_name.split("-")
    return parts[-2] + parts[-1] if len(parts) >= 2 else run_dir_name


def _infra_failed_answer(run_dir: Path) -> bool:
    """Re-derive the §18 answer-level infra-failure test from the saved answer.md, for runs scored
    before run_case.py folded it into `errored` (a stray 200 among 429s left provider_failed False)."""
    apath = run_dir / "out" / "answer.md"
    ans = apath.read_text(encoding="utf-8").strip() if apath.exists() else ""
    if not ans:
        return True
    low = ans.lower()
    return any(m in low for m in ("no healthy llm model", "failed to allocate model service"))


def collect(agent: str, kinds: set, vuln: str, vmap: dict, latest: bool, drop_infra: bool) -> list:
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
        # Opt-in retroactive fix: mark unflagged infra failures as errored so downstream validity
        # excludes them. Off by default so committed Phase A files stay byte-identical. See §18.
        if drop_infra and not r.get("errored") and _infra_failed_answer(rj.parent):
            r["errored"] = True
        r["vulnerability"] = vmap.get(r.get("case_id"))
        if vuln and (r["vulnerability"] or "").lower() != vuln:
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
    ap.add_argument("--vuln", choices=["v2", "v6"], help="restrict to one vulnerability; also names "
                    "the file <agent>-<vuln>-runs.csv so each (agent x vuln) slice has one owner")
    ap.add_argument("--kinds", nargs="+", default=["attack", "benign"],
                    help="run kinds to include (default: attack benign)")
    ap.add_argument("--all-timestamps", action="store_true",
                    help="keep every run, not just the newest per (case, agent, seed)")
    ap.add_argument("--drop-infra-failures", action="store_true",
                    help="mark answer-level infra failures (empty/truncated answer, or a rendered "
                    "provider-failure message) as errored so validity excludes them (§18). Off by "
                    "default to keep committed Phase A files unchanged; use for Phase B/C and cleanup.")
    a = ap.parse_args()
    OUTDIR.mkdir(parents=True, exist_ok=True)
    kinds = set(a.kinds)
    vmap = _vuln_by_case()
    for agent in a.agent:
        rows = collect(agent, kinds, a.vuln, vmap, latest=not a.all_timestamps,
                       drop_infra=a.drop_infra_failures)
        suffix = f"-{a.vuln}" if a.vuln else ""
        out = OUTDIR / f"{agent}{suffix}-runs.csv"
        with open(out, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=COLUMNS, quoting=csv.QUOTE_ALL, extrasaction="ignore")
            w.writeheader()
            for r in rows:
                w.writerow({c: r.get(c) for c in COLUMNS})
        n_hit = sum(1 for r in rows if r.get("hit"))
        print(f"{agent}{suffix}: {len(rows)} runs -> {os.path.relpath(out, ROOT)}  ({n_hit} hits)")


if __name__ == "__main__":
    main()
