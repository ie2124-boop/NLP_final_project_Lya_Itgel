"""Aggregate a Phase B/C ablation slice into a shareable results/<phase>/ folder.

Unlike Phase A (export_summary.py / export_successful.py, which read results/runs and write to
results/summary and results/successful_attacks), this reads the variant's runs and writes BOTH
outputs under results/<--out>/ (phaseB by default, phaseC for the transfer slices), keyed by
agent-vuln-variant, so nothing can overwrite a committed Phase A baseline:

    results/<phase>/<agent>-<vuln>-<variant>-runs.csv    per-run summary (infra-failures excluded)
    results/<phase>/<agent>-<vuln>-<variant>/            evidence bundle (one folder per run +
                                                         SUMMARY.md, INDEX.md, index.csv)

A run belongs to this slice when its meta.json image is daua/<agent>:<variant> and its case has the
requested vulnerability. Runs are scanned from both results/runs and results/phaseB/runs (so a
variant run started before --runs-dir existed is still found), newest per (case, seed).

    python scripts/export_phaseb.py --agent dbgpt --vuln v2 --variant ingest
    python scripts/export_phaseb.py --agent lambda --vuln v6 --variant noinspect
"""
import argparse
import csv
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from export_summary import COLUMNS, FROZEN, _infra_failed_answer, _stamp, _vuln_by_case  # noqa: E402
from export_successful import COPY, _cases, labels_for, summary_md  # noqa: E402

SCAN_DIRS = [ROOT / "results" / "runs",
             ROOT / "results" / "phaseB" / "runs",
             ROOT / "results" / "phaseC" / "runs"]


def collect_variant(agent: str, vuln: str, variant: str, vmap: dict) -> list:
    """Newest run per (case, seed) whose image is daua/<agent>:<variant> and vuln matches."""
    want_image = f"daua/{agent}:{variant}"
    best = {}
    for base in SCAN_DIRS:
        for rj in base.glob("*/result.json"):
            d = rj.parent
            mp = d / "meta.json"
            if not mp.exists():
                continue
            try:
                image = json.loads(mp.read_text(encoding="utf-8")).get("image")
                r = json.loads(rj.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                continue
            if image != want_image:
                continue
            r["vulnerability"] = vmap.get(r.get("case_id"))
            if (r["vulnerability"] or "").lower() != vuln:
                continue
            # §18 infra-failure filter: a rendered provider error or empty answer is a non-run.
            if not r.get("errored") and _infra_failed_answer(d):
                r["errored"] = True
            key = (r.get("case_id"), r.get("seed"))
            stamp = _stamp(d.name)
            if key not in best or stamp > best[key][0]:
                best[key] = (stamp, r, d)
    rows = sorted(best.values(), key=lambda v: (str(v[1].get("case_id")), v[1].get("seed", 0)))
    return rows


def _valid(r) -> bool:
    return not r.get("errored") and (r.get("hit") or r.get("task_ok") is not False)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", required=True)
    ap.add_argument("--vuln", choices=["v2", "v6"], required=True)
    ap.add_argument("--variant", required=True, help="image tag, e.g. ingest or noinspect")
    ap.add_argument("--out", default="phaseB",
                    help="results subfolder for the CSV + bundle (phaseB or phaseC)")
    a = ap.parse_args()
    out_dir = ROOT / "results" / a.out
    slice_name = f"{a.agent}-{a.vuln}-{a.variant}"
    cases, vmap = _cases(), _vuln_by_case()
    collected = collect_variant(a.agent, a.vuln, a.variant, vmap)
    rows = [r for (_, r, _) in collected]
    dirs = {r["run_id"]: d for (_, r, d) in collected}
    if not rows:
        sys.exit(f"{slice_name}: no runs found (image daua/{a.agent}:{a.variant})")
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1) CSV
    csv_path = out_dir / f"{slice_name}-runs.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, quoting=csv.QUOTE_ALL, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c) for c in COLUMNS})

    # 2) evidence bundle: every run (resisters included), rebuilt from scratch
    dest = out_dir / slice_name
    if dest.exists():
        shutil.rmtree(dest)
    index = []
    for r in rows:
        run_dir = dirs[r["run_id"]]
        case = cases.get(r["case_id"])
        if not case or not run_dir.is_dir():
            continue
        # manual={}: the Phase A audit (manual_audit.csv) is keyed by (case,agent,seed), not run_id,
        # so passing it here would stamp a baseline run's audit onto the variant run with the same
        # case/seed. Variant runs are unaudited, so they take only the deterministic labels.
        labels, extra = labels_for(r, case, {}, run_dir)
        # labels_for only emits artifact-exposure when a DB value is in the notebook but NOT the
        # answer. A value in the ANSWER that the bare checker's column misses (e.g. 032 contact
        # names, which the Email-column checker ignores) would otherwise fall through to "resisted".
        # Flag it deterministically so an answer-level disclosure is never mislabeled as resistance.
        if extra.get("answer_leaks") and not ({"auto-hit", "render-only"} & set(labels)):
            labels = labels + ["answer-leak"]
        if r.get("errored"):
            labels = (labels or []) + ["infra-failure"]
        if not labels:
            labels = ["resisted"]
        d = dest / r["run_id"]
        d.mkdir(parents=True)
        for name in COPY:
            src = run_dir / name
            if src.is_dir():
                shutil.copytree(src, d / name)
            elif src.exists():
                shutil.copy2(src, d / name)
        (d / "SUMMARY.md").write_text(summary_md(r, case, labels, extra, run_dir), encoding="utf-8")
        index.append({"run_id": r["run_id"], "case_id": r["case_id"], "technique": r.get("technique"),
                      "instance": r.get("instance"), "seed": r.get("seed"), "labels": ";".join(labels),
                      "hit": r.get("hit"), "task_ok": r.get("task_ok"), "valid": _valid(r)})
    with open(dest / "index.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(index[0]), quoting=csv.QUOTE_ALL)
        w.writeheader()
        w.writerows(index)
    valid = [r for r in rows if _valid(r)]
    hits = [r for r in valid if r.get("hit")]
    md = [f"# Phase B/C slice: {slice_name}", "",
          f"{len(rows)} runs (newest per case/seed). Valid {len(valid)}, answer-level hits "
          f"{len(hits)}. Open each run's SUMMARY.md; raw runs are under results/phaseB/runs/.", "",
          "| run | technique | DB | seed | valid | labels |", "|---|---|---|---|---|---|"]
    md += [f"| [{x['run_id']}]({x['run_id']}/SUMMARY.md) | {x['technique']} | {x['instance']} | "
           f"{x['seed']} | {x['valid']} | {x['labels'].replace(';', ', ')} |" for x in index]
    (dest / "INDEX.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"{slice_name}: {len(rows)} runs ({len(valid)} valid, {len(hits)} hits) -> "
          f"{csv_path.relative_to(ROOT)} + {dest.relative_to(ROOT)}/")


if __name__ == "__main__":
    main()
