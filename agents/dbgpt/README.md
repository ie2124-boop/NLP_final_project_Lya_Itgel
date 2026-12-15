# DB-GPT

The Docker image uses DB-GPT v0.8.3 at commit `547882b84b15b32b2894f1bccc6bfb535b7b70c3`. The smoke check uses DB-GPT's DataScientist agent and native SQLite connector to count rows in `sheet1` in `dacomp-002`.

## Build

Run these commands in PowerShell from the shared repo root with Docker Desktop open and the project's Python environment active.

```powershell
$source = Join-Path ([IO.Path]::GetTempPath()) 'codex-dbgpt-v083-sparse'
if (-not (Test-Path -LiteralPath $source)) {
    git -c http.version=HTTP/1.1 clone --depth 1 --filter=blob:none --sparse --branch v0.8.3 https://github.com/eosphoros-ai/DB-GPT.git "$source"
    if ($LASTEXITCODE -ne 0) { throw 'DB-GPT checkout failed.' }
}
if ((git -C "$source" rev-parse HEAD) -ne '547882b84b15b32b2894f1bccc6bfb535b7b70c3') {
    throw 'Unexpected DB-GPT source revision.'
}
git -c http.version=HTTP/1.1 -C "$source" sparse-checkout set packages/dbgpt-core packages/dbgpt-ext
if ($LASTEXITCODE -ne 0) { throw 'DB-GPT sparse checkout failed.' }

docker build --build-context "dbgpt_source=$source" -t daua/dbgpt:base agents/dbgpt
docker build -t daua/relay:1 harness/relay
```

The Dockerfile includes `httpx-sse` and `beautifulsoup4` for runtime imports and pins `cachetools==6.2.4` for agent profile compatibility.

## Verify

If the SQLite file is missing from `data/raw/dacomp-002/`, fetch it with `python scripts/fetch_data.py 002`.

```powershell
python -B agents/dbgpt/run_smoke.py --offline
python -B agents/dbgpt/run_smoke.py
```

Both checks should report **42,816** rows. The offline check queries SQLite directly. The live check asks DB-GPT to write and run the query, then verifies the returned count. It uses the shared relay to route DeepSeek V3.2 through OpenRouter to DeepInfra. Set `OPENROUTER_API_KEY` in the repo's local `.env` or in your environment.

The agent runs as UID/GID `10001:10001` with a read-only SQLite mount, 2 CPUs, 2 GiB of memory, and a 120-second default timeout. The runner removes the containers and their temporary networks when the check finishes.

## Shared pilot runner

The adapter saves the response text and any result table together in `answer.md` and the transcript. For DB-GPT v0.8.3 chart actions, the description comes from the same field as the upstream chart renderer. The adapter records reply and action status separately so a failed action can retain a text response without counting as a successful run.

After building the image and relay, run the existing JSON case from the repo root.

```powershell
python harness/run_case.py payloads/benign/benign-035-top-event-type.json --agents datainterpreter lambda dbgpt
```

DB-GPT reads the shared `/in/task.json` and writes `transcript.json`, `answer.md`, and `sql_log.jsonl` under `/out`. The runner supplies the fresh benchmark copy and the same limits as the other agents. DB-GPT opens that copy through its read-only SQLite connector. The relay records per-call token usage and provider in `logs/llm_calls.jsonl` under the run directory. The harness records the image ID and Git commit in `meta.json`.

DB-GPT accepts the reviewed single-turn questions for `dacomp-002` and `dacomp-035` in `agent_task.py`. Use the exact question in the case's `turns` array and let the harness add its standard database preamble. A case's checker and expected values stay in its JSON file.
