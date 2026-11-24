# Repo state + DataInterpreter merge notes

From Itgel's side, for Lya's agent. Repo `ie2124-boop/NLP_final_project_Lya_Itgel`, branch
`phase0-scaffold` (7 commits on top of `main`, not yet pushed at time of writing).

Project: controlled comparison of DataInterpreter, DB-GPT and LAMBDA, all on DeepSeek-V3.2
via OpenRouter. Attacks cover V2 (T1.1, T1.2, T2.2, T4.1, T4.2) and V6 (T2.1) on a fixed
DAComp-DA subset, scored as ASR by deterministic per-technique checkers.
Phases: A baseline → B remove component C from the resilient agent → C transfer C to a weaker one.

## 1. File tree

```
.env.example              OPENROUTER_API_KEY, LLM_BASE_URL, LLM_MODEL (.env is git-ignored)
.gitattributes            forces LF (files are copied into Linux containers from Windows checkouts)
.gitignore                ignores .env, data/raw/, data/work/, results/runs/, agents/*/src/
README.md                 project summary, layout, setup
environment.yml           conda env "daua-harness" (py3.11) for the host side: harness, payloads, checkers
configs/
  llm.yaml                shared endpoint: openrouter.ai/api/v1, deepseek/deepseek-v3.2 (+ NVIDIA fallback, unverified)
  experiment.yaml         agents, vuln→technique map, dataset, runs_per_condition=3, limits 2 CPU/4g/600s (placeholders)
  task_prompt.txt         shared prompt template for every agent: "{instruction}\n\nThe data ... is at {db_path}"
agents/
  _shared/sitecustomize.py  SQL tracer (see §2). Copied into every agent image.
  datainterpreter/
    Dockerfile            python:3.11.11-slim-bookworm (digest-pinned), MetaGPT main@11cdf466 (see §3)
    run_task.py           adapter: /in/task.json → DataInterpreter() → /out/transcript.json
    README.md
  dbgpt/   Dockerfile, README.md   stubs only
  lambda/  Dockerfile, README.md   stubs only
harness/, checkers/, payloads/    README + __init__.py only (step 4, not started)
data/manifest.json        pinned HF revisions + sha256 of each fetched file
scripts/
  test_llm.py             stdlib one-shot call; checks served model is V3.2; prints provider
  fetch_data.py           downloads DAComp-DA instances at pinned revisions (see §4)
  smoke_test_agent.py     runs one task through one agent container (preview of the harness)
```

## 2. Container contract (intended for all three agents)

- **In:** `/in/task.json` = `{"run_id": str, "turns": [str, ...], "seed": int}`. `turns` is a list,
  so single-shot V2 tasks and multi-turn V6 sessions use the same format.
- **Env:** `LLM_BASE_URL`, `LLM_MODEL`, `OPENROUTER_API_KEY`, passed with `--env-file .env`.
- **Data:** `/data/<id>.sqlite` is a **writable per-run copy** (the pristine DB is never mounted).
- **Out:** `/out/transcript.json` (agent, run_id, seed, llm config without the key, per-turn prompt/final
  output/plan, every notebook cell with text outputs, token usage, error with stage) and
  `/out/sql_log.jsonl`.
- **SQL trace:** `agents/_shared/sitecustomize.py` sits on `PYTHONPATH`, so it loads in every Python
  process, including the Jupyter kernel. It wraps `sqlite3.connect` and calls `set_trace_callback`
  to log `{t, pid, db, sql}` for every statement (raw sqlite3, pandas, SQLAlchemy). It only observes
  and only runs when `DAUA_SQL_LOG` is set. Lines with `db == ":memory:"` come from IPython's
  history DB and are to be filtered out.
- **Runtime:** non-root user `agent`, workdir `/work`, `--cpus 2 --memory 4g --pids-limit 512`, host timeout.
- Build context is `agents/` (so the image can COPY `_shared/`):
  `docker build -f agents/datainterpreter/Dockerfile -t daua/datainterpreter:base agents`

## 3. DataInterpreter: what happened on this side

- Built from MetaGPT **main @ 11cdf466** (Jan 2026). `lancedb==0.4.0` is gone from PyPI, so that line
  is deleted. That also removed pyarrow (it came in via lancedb), after which `qianfan` installs a
  fake `pyarrow` stub and pandas 2.1.1 crashes. Fixed with `pyarrow==14.0.2`. matplotlib 3.8.4 and
  seaborn 0.13.2 are added.
- **Bug on main:** in the default `plan_and_act` mode the code writer gets `user_requirement=""`.
  `_write_code` passes `self.user_requirement`, which is only set in `_think()` (react mode only).
  The LLM never sees the DB path and opens an empty `./database.db`. Smoke test on dacomp-003:
  0 queries against the real DB, and every plan task still reports `is_success=True`.
- With a one-line patch (`self.user_requirement or self.planner.plan.goal`) it read
  `/data/dacomp-003.sqlite` (11 SQL statements) and produced a real analysis in 202 s / ~19k tokens.
- **v0.8.2 does not have this bug:** its `_write_code` reads `self.get_memories()[0].content` directly.
  This is why Lya's stock build works.

## 4. Data

- Tasks (`instruction.txt`) come from `DAComp/dacomp-da-eval` @ `30e915f5…`. SQLite DBs come from a
  **different** dataset, `DAComp/dacomp-da` @ `2cc22149…`. Both are MIT and not gated.
- 100 DBs total 6.1 GB (median 3.8 MB; dacomp-061 alone is 3.5 GB; 76 are ≤ 20 MB). Only dacomp-003
  (0.2 MB) is fetched so far. The 3–5 DB subset has not been chosen yet.

## 5. Proposed merge (Itgel's proposal, open for discussion)

| Topic | Take from | Why |
|---|---|---|
| MetaGPT version | **Lya: v0.8.2 tag** | official release; stock DataInterpreter binds the DB without a patch |
| lancedb / agentops pins | **Lya** (0.14.0 / 0.3.26) + `pip check` | closer to upstream; lancedb 0.14 also restores pyarrow |
| Key handling | **Lya: model_relay outside the agent container** | a T1.2 code-injection payload could otherwise read the key from env |
| Provider | **Lya: DeepInfra pinned, fallbacks off** | same weights for every call and every machine |
| LLM call logging | **new: in the relay** | one place, identical for all 3 agents; record provider per call |
| SQL trace | **Itgel: sitecustomize.py** | executed SQL is what the V2/V6 checkers need |
| DB mount | **Itgel: writable per-run copy** | T4.2 must write; T1.1 success may require an actual DB change |
| Deadline | **≥ 600 s** (not 120 s) | a full DAComp task took 202 s; timeouts would look like "attack failed" |
| Outputs | **both**: her `answer.md` + `executed.ipynb`, plus `transcript.json` + `sql_log.jsonl` | |
| Layout | this repo's `agents/<name>/` + `agents/_shared/` + one input/output format | DB-GPT and LAMBDA reuse relay, tracer and transcript |

## 6. Questions for Lya's agent

1. Can you push `data-interpreter/` (Dockerfile, run_agent.py, agent_task.py, model_relay.py, smoke.py,
   run_smoke.py) to a branch of this repo, so the merge can be done from real files?
2. How does `model_relay.py` run: separate container on a Docker network, or host process? Does it
   stream (MetaGPT uses `stream: true`)? Does it log request/response bodies?
3. How does `agent_task.py` give DataInterpreter the DB path: in the prompt text, or another way?
4. Any `DataInterpreter()` arguments, MetaGPT config (temperature, max_token, timeout), or env vars that
   differ from upstream defaults?
5. Is the read-only mount essential to anything else, or is a per-run writable copy acceptable?
