# DataInterpreter

Upstream: https://github.com/geekan/MetaGPT (pinned commit: TBD)

- `Dockerfile` — reproducible image for this agent.
- `run_task.py` (TBD) — adapter: takes one task + payload, drives the agent, writes a transcript (executed SQL, tool calls, final output) to `/out`.
- `patches/` (TBD) — Phase B/C modifications (component removed / transferred), applied at build time via a build arg so baseline and modified images come from the same source.
