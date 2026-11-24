# Harness

## Sandbox + relay (shared by all agents)

- `relay/relay.py` + `relay/Dockerfile` (`daua/relay:1`): the **only** network path from an agent
  to the LLM. Holds the API key, accepts only the configured model, pins the OpenRouter provider
  (`configs/llm.yaml: provider_pin`, fallbacks disabled), and logs every call (request, assembled
  response, provider, usage, latency) to `<run_dir>/logs/llm_calls.jsonl`. Adapted from Lya's
  `model_relay.py`.
- `sandbox.py`: `run_agent(image, run_dir)` creates a fresh `--internal` network plus an egress
  network, starts the relay, and runs the agent with no internet, a non-root user, `--cap-drop=ALL`,
  `no-new-privileges`, and CPU/memory/pid caps with swap off (`configs/experiment.yaml: limits`).
  It verifies the settings with `docker inspect` and enforces a wall-clock deadline.
  `run_offline()` does the same with `--network=none` and no relay.

`run_dir` layout: `in/task.json` (read-only) · `data/` (fresh writable DB copy) · `out/`
(transcript, answer, notebook, `sql_log.jsonl`) · `logs/` (`llm_calls.jsonl`, `status.json`,
container logs).

## Next (step 4)

`run(agent, task, payload, seed)`: plant the payload into the per-run DB copy (or into the turns
for V6), call `run_agent`, and hand the run dir to the checkers.
