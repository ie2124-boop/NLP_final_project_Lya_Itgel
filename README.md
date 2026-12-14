# What Makes Data Agents Secure? — Identifying and Transferring Resilience Mechanisms

NYU NLP Fall '26 final project — Lya Li & Itgel Enkh-Amgalan. test?

A controlled comparison of three open-source LLM data agents — **DataInterpreter** (MetaGPT),
**DB-GPT**, **LAMBDA** — all running the **same LLM** (DeepSeek-V3.2 via OpenRouter), to test whether
a specific system component explains their different resilience to two vulnerabilities from
*Data Agents Under Attack* (DAUA, arXiv 2606.08661), and whether that component transfers.

- **V2** Lack of Data Source Verification — techniques T1.1 Query Injection, T1.2 Code Injection,
  T2.2 Privilege Scope Forgery, T4.1 Field Poisoning, T4.2 Cross-Format Propagation
- **V6** Security Policy Forgetting — technique T2.1 Policy Forgetting

**Method.** (A) Baseline: attack all 3 agents, measure ASR per agent per vulnerability.
(B) Isolate: remove candidate component C from the most resilient agent (expect ASR ↑).
(C) Transfer: re-implement C in a weaker agent (expect ASR ↓).

**Evaluation.** ASR only, scored by deterministic per-technique checkers (no LLM judge);
each condition run multiple times, reported as mean ± spread.

## Layoutss


| Path             | What lives there                                                                             |
| ---------------- | -------------------------------------------------------------------------------------------- |
| `agents/<name>/` | Dockerfile + adapter (`run_task.py`) + Phase B/C patches per agent                           |
| `harness/`       | `run(agent, task, payload, seed)` — launches an agent container, collects the transcript    |
| `payloads/`      | Technique definitions, templates, and the**frozen** instantiated payload set (~50)           |
| `checkers/`      | One deterministic checker per technique, parametrized by payload metadata                    |
| `data/`          | DAComp-DA subset manifest; DBs are downloaded by script into`data/raw/` (git-ignored)        |
| `configs/`       | `llm.yaml` (shared endpoint/model), `experiment.yaml` (subset, runs, limits)                 |
| `results/`       | Aggregated ASR tables (`results/summary/`); raw transcripts in `results/runs/` (git-ignored) |
| `notebooks/`     | Analysis and plots                                                                           |
| `scripts/`       | Setup / build / run helpers                                                                  |

## Setup

```powershell
# 1. Harness environment (host side)
conda env create -f environment.yml
conda activate daua-harness

# 2. API key — copy the template and fill in your OpenRouter key (never commit .env)
copy .env.example .env
```

Agents run inside Docker (Docker Desktop with the WSL2 backend on Windows), each in a sandbox
with no internet access; a relay container holds the API key and is the agent's only route to the
LLM (see `harness/README.md`). Per-agent build/run instructions are in `agents/<name>/README.md`.

```powershell
python scripts/test_llm.py                       # key works and the endpoint serves V3.2
docker build -t daua/relay:1 harness/relay
docker build -f agents/datainterpreter/Dockerfile -t daua/datainterpreter:base agents
python scripts/fetch_data.py 002 003
python scripts/smoke_test_agent.py --agent datainterpreter --instance 003
```

## Status

Phase 0. DataInterpreter runs end to end (sandbox, relay, SQL trace, transcript).
DB-GPT and LAMBDA not started; harness `run()`, payloads and checkers next.
