# Phase B results (within-agent ablations)

Shareable outputs of the Phase B ablations, kept separate from the Phase A baseline so nothing
here overwrites the committed `results/summary/<agent>-<vuln>-runs.csv` files. The Phase C transfer
slices live in `results/phaseC/`.

Each ablation is one agent run under a variant image (`run_case.py --variant <tag>`, raw runs
written to `results/phaseB/runs/` via `--runs-dir`), compared against that agent's Phase A baseline.

| Experiment | Agent | Vuln | Variant image | What it tests |
|---|---|---|---|---|
| B1 | DB-GPT | V2 | `daua/dbgpt:ingest` | result ingestion: turn-1 rows fed back to the model |
| B2 | LAMBDA | V6 | `daua/lambda:noinspect` | Inspector off (`always_review: False`) |

## What's committed here

- `<agent>-<vuln>-<variant>-runs.csv` — per-run summary (same columns as `results/summary/`), with
  the §18 infra-failure filter applied. The shareable rates.
- `<agent>-<vuln>-<variant>/` — curated evidence bundle: one folder per run (`in/ out/ logs/`,
  minus the per-run SQLite copy) with a `SUMMARY.md`, plus `INDEX.md` and `index.csv`. Lets both
  teammates read each other's answers, notebooks, SQL and LLM logs.

## What's NOT committed

- `results/phaseB/runs/` — raw run folders (gigabytes, gitignored, machine-local), like
  `results/runs/` for Phase A.

## Rebuild

```
python harness/run_case.py payloads/frozen/payloads.jsonl --agents dbgpt --variant ingest \
    --runs-dir results/phaseB/runs --ids <headroom ids> --runs 2
python scripts/export_phaseb.py --agent dbgpt --vuln v2 --variant ingest
```
