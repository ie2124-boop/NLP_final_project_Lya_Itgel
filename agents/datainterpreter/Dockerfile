# DataInterpreter — built from the official repo (geekan/MetaGPT) at a pinned commit.
# STUB: filled in during Phase 0 step 3 (one agent end-to-end first).
# Contract every agent image must satisfy:
#   - reads LLM_BASE_URL, LLM_MODEL, OPENROUTER_API_KEY from env (--env-file .env)
#   - DAComp-DA SQLite DBs mounted read-only at /data
#   - run entrypoint writes a transcript JSON to /out
#   - runs with CPU/memory limits from configs/experiment.yaml, no host mounts beyond /data and /out
FROM python:3.11-slim
