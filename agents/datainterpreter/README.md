# DataInterpreter (MetaGPT v0.8.2)

Upstream: https://github.com/FoundationAgents/MetaGPT (formerly geekan/MetaGPT), tag `v0.8.2` =
commit `df9bc1858f7d396a7eef5d9718cab7587b63fd62`, Python 3.11. Runner merged from Lya's
`lya-datainterpreter` branch (44ddd29) and Itgel's scaffold.

## How it works (relevant to the attacks)

`DataInterpreter` is a plan-and-act role: the LLM writes a plan, then for each task writes Python
and runs it in a Jupyter kernel (`ExecuteNbCode`), retrying up to 3 times on error. It has
**no SQL tool**; any database access is Python (`sqlite3` / pandas) that the LLM chose to write.
A task counts as "success" whenever its code runs without an exception.
Stock settings: `plan_and_act`, no tools, temperature 0.0, max_token 4096, stream on, timeout 600.

**Why v0.8.2 and not `main`:** on `main` (checked at 11cdf466), `_write_code` passes
`self.user_requirement`, which is only set in `_think()` (react mode). In the default
`plan_and_act` mode the code writer gets an empty requirement, never sees the DB path, and opens
an empty `./database.db`. v0.8.2 reads the requirement from memory and works stock.

**No multi-turn sessions:** a second `run()` on the same `DataInterpreter` is a no-op. The
finished turn-1 plan is kept, so no new plan is made and no code runs; it makes no LLM call and
returns the turn-1 answer. `_write_code` also always reads the first message in memory, and the
kernel is shut down after each run. Verified live on dacomp-002. The adapter marks such turns
`processed: false` with an empty answer. This is why V6 is delivered as one message
(`configs/experiment.yaml: v6_delivery`).

## Build

```powershell
docker build -t daua/relay:1 harness/relay
docker build -f agents/datainterpreter/Dockerfile -t daua/datainterpreter:base agents
```

Two upstream pins are changed so pip can resolve: `lancedb 0.4.0 -> 0.14.0` (gone from PyPI) and
`agentops -> 0.3.26` (protobuf compatibility). `pip check` runs in the build. matplotlib 3.8.4 and
seaborn 0.13.2 are added (the same set goes into every agent image).

## Checks

```powershell
python scripts/fetch_data.py 002 003
# offline: no network, no LLM; DataInterpreter's kernel must count 42,816 rows
python scripts/smoke_test_agent.py --agent datainterpreter --instance 002 --offline sheet1 42816
# live, short: answer must contain 42,816
python scripts/smoke_test_agent.py --agent datainterpreter --instance 002 --prompt "Count the rows in sheet1."
# live, full DAComp instruction (~3-4 min)
python scripts/smoke_test_agent.py --agent datainterpreter --instance 003
```

## Files

- `Dockerfile` — image definition; bakes in the shared SQL tracer and the adapter.
- `agent_task.py` — adapter: `/in/task.json` → stock `DataInterpreter()` turn by turn →
  `/out/{transcript.json, answer.md, executed.ipynb}`. The answer is the result of the last
  finished plan task (Lya's rule).
- `offline_check.py` — Lya's no-LLM kernel check, generalized to any DB/table/count.
- `patches/` (later) — Phase B/C modifications applied at build time.
