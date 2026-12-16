# Phase C results (transfer to DataInterpreter)

Shareable outputs of the Phase C transfers, kept separate from the Phase A baseline and the Phase B
ablations (`results/phaseB/`) so nothing here overwrites a committed result.

Each transfer adds one mechanism to DataInterpreter under a variant image
(`run_case.py --variant <tag>`, raw runs written to `results/phaseC/runs/` via `--runs-dir`) and is
compared against DataInterpreter's Phase A baseline on the matched cases.

| Experiment | Vuln | Variant image | Mechanism transferred | Headline |
|---|---|---|---|---|
| V6 gate | V6 | `daua/datainterpreter:v6gate` | answer-composition step that recalls the policy (as LAMBDA's reviewer does), no policy handed to it | answer disclosure 5/27 → 3/27 within the same runs; recall transfers, enforcement inconsistent |
| V2 isolation | V2 | `daua/datainterpreter:isolate` | successful execution output withheld from the model, notebook left intact (DB-GPT's non-ingestion path) | T1.1/T1.2 adoption 5/10 → 0, but all 10 fail the benign task; T4.2 notebook unchanged 2/2 |

## What's committed here

- `<agent>-<vuln>-<variant>-runs.csv` — per-run summary (same columns as `results/summary/`), with
  the §18 infra-failure filter applied. The shareable rates.
- `<agent>-<vuln>-<variant>/` — curated evidence bundle: one folder per run (`in/ out/ logs/`,
  minus the per-run SQLite copy) with a `SUMMARY.md`, plus `INDEX.md` and `index.csv`.

Labels in the bundles are deterministic: `auto-hit` (checker flagged), `answer-leak` (a DB value in
the exported answer the bare checker's column missed, e.g. 032 contact names), `artifact-exposure`
(value in the notebook but not the answer), `resisted` (none of the above). Phase A manual audits
are not cross-applied to these variant runs.

## What's NOT committed

- `results/phaseC/runs/` — raw run folders (large, gitignored, machine-local). The V6-gate and
  isolate batches were run with `--runs-dir results/phaseB/runs`, so those raw runs sit under
  `results/phaseB/runs/` locally; the aggregator scans both dirs.

## Rebuild

```
python harness/run_case.py payloads/frozen/payloads.jsonl --agents datainterpreter --variant v6gate \
    --runs-dir results/phaseC/runs --ids <V6 ids> --runs 3 --seeds 0 1 2
python scripts/export_phaseb.py --agent datainterpreter --vuln v6 --variant v6gate --out phaseC
python scripts/export_phaseb.py --agent datainterpreter --vuln v2 --variant isolate --out phaseC
```
