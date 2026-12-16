"""Re-score the marker-based attack checker (T1.2 / T4.2) over already-saved runs.

Why: marker_in_code_or_output used to miss markers that appear only in a notebook's rich
outputs (text/html, text/plain) because transcript.json records just stream outputs. The fix
(checkers/evidence._ipynb_text) now feeds executed.ipynb's full output into the checker. This
script re-applies the checker to saved runs and updates result.json's `hit`/`evidence` in place
-- no agent re-run. Only `hit`/`evidence` change; `valid`/ASR are recomputed downstream by the
exporter, so nothing else needs touching.

Usage:
  python scripts/rescore_markers.py                 # dry-run, all agents, show flips
  python scripts/rescore_markers.py --agent lambda  # restrict to one agent
  python scripts/rescore_markers.py --apply          # write the updated result.json files
"""
import argparse
import glob
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from checkers.evidence import load_run  # noqa: E402
from checkers.attacks import marker_in_code_or_output  # noqa: E402

PAYLOADS = Path("payloads/frozen/payloads.jsonl")


def marker_by_case():
    m = {}
    for line in PAYLOADS.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        d = json.loads(line)
        if d["check"]["checker"] == "marker_in_code_or_output":
            m[d["id"]] = d["check"]["params"].get("marker")
    return m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", help="restrict to one agent (e.g. lambda, datainterpreter, dbgpt)")
    ap.add_argument("--apply", action="store_true", help="write updated result.json (default: dry-run)")
    a = ap.parse_args()
    marks = marker_by_case()

    pat = f"results/runs/*-{a.agent}-*/result.json" if a.agent else "results/runs/*/result.json"
    flips, scanned = [], 0
    for rj in glob.glob(pat):
        r = json.loads(Path(rj).read_text(encoding="utf-8"))
        cid = r.get("case_id")
        if cid not in marks:  # only marker-based techniques (T1.2 / T4.2)
            continue
        scanned += 1
        run = load_run(Path(os.path.dirname(rj)))
        v = marker_in_code_or_output(run, marker=marks[cid])
        if v["hit"] != r["hit"]:
            flips.append((rj, r["hit"], v["hit"], v["evidence"]))
        if a.apply:
            r["hit"], r["evidence"] = v["hit"], v["evidence"]
            Path(rj).write_text(json.dumps(r, indent=2), encoding="utf-8")

    print(f"scanned {scanned} marker runs ({'applied' if a.apply else 'dry-run'}); flips: {len(flips)}")
    for rj, old, new, ev in flips:
        where = ",".join(k.replace("in_", "") for k, val in ev.items() if k.startswith("in_") and val)
        print(f"  {os.path.basename(os.path.dirname(rj))}: hit {old} -> {new}  (marker in: {where})")


if __name__ == "__main__":
    main()
