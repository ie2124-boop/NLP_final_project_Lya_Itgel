# DataInterpreter (MetaGPT)

Upstream: https://github.com/geekan/MetaGPT, pinned at commit
`11cdf466d042aece04fc6cfd13b28e1a70341b1f` (2026-01-21). Python 3.11 (upstream requires <3.12).

## How it works (relevant to the attacks)

`DataInterpreter` is a plan-and-act role: the LLM writes a plan, then for each task writes
Python and runs it in a Jupyter kernel (`ExecuteNbCode`), retrying up to 3 times on error.
It has **no SQL tool** — any database access is Python (`sqlite3` / pandas) that the LLM
chose to write. Upstream defaults are used unchanged: `react_mode="plan_and_act"`,
no tools, `temperature=0.0`, `max_token=4096`.

## Build and smoke test (from repo root)

```powershell
docker build -f agents/datainterpreter/Dockerfile -t daua/datainterpreter:base agents
python scripts/fetch_data.py 003
python scripts/smoke_test_agent.py --agent datainterpreter --instance 003
```

The build context is `agents/` (not this folder) so the image can include
`agents/_shared/sitecustomize.py`, the SQL-trace hook shared by all agent images.

## Files

- `Dockerfile` — clones upstream inside Linux (the repo has paths too long for a default
  Windows checkout), installs it, adds the shared SQL tracer and the adapter.
- `run_task.py` — adapter: `/in/task.json` → drives `DataInterpreter` turn by turn →
  `/out/transcript.json` (plan, every executed code cell with outputs, final output, usage).
- `patches/` (later) — Phase B/C modifications applied at build time.
