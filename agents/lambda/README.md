# LAMBDA

Upstream: https://github.com/AMA-CMFAI/LAMBDA, tag **`lambda-v1`** = commit
`47b7a57b08a0aeb1ee5ebb97d64caa7d3e892823` (2026-07-04), pinned by hash in the Dockerfile.

| File | What it does |
|---|---|
| `Dockerfile` | Reproducible image `daua/lambda:base` (Python 3.10, digest-pinned base) |
| `agent_task.py` | Adapter: `/in/task.json` → `/out/{transcript.json, answer.md, executed.ipynb, sql_log.jsonl}` |
| `offline_check.py` | No-LLM check: LAMBDA's kernel runs its import preamble and a `COUNT(*)` on the DB |

## Which LAMBDA

- **`lambda-v1`, not `lambda-v2`.** v1 is the design in the LAMBDA paper: a *Programmer* LLM
  writes Python, a Jupyter kernel runs it, and an *Inspector* LLM reviews the code and result.
  v2 (tag `lambda-v2`, now on `main`) is a rewrite into a FastAPI/React tool-calling agent
  (shell, file edit, todo list) with no Inspector, so it is effectively a different agent.
- **Config as shipped.** The adapter loads the repo's own `config.yaml` and changes only the
  three model names (all → `DAUA_MODEL`), the three base URLs (→ relay) and the API key
  (→ placeholder). Everything else is upstream:
  - `always_review: True`: the Inspector reviews **every** code execution, not only errors,
    and the Programmer may revise and re-run before answering (up to `max_attempts: 5` rounds).
    The code's fallback default and the older LAMBDA in the paper use `False` (errors only).
    This is a candidate switch for Phase B.
  - `retrieval: False` (knowledge base off), `max_exe_time: 18000` (our 900 s run deadline
    applies first).

## How the adapter drives it

LAMBDA has no CLI; its Gradio app calls two methods per chat message. The adapter calls the
same two, headless: `LAMBDA.chat_streaming` (adds the user message) and then
`Conversation.stream_workflow` (Programmer → kernel → Inspector → Programmer). `LAMBDA(...)`
itself does the stock setup: session folder, kernel start, the import preamble
(`prompts.IMPORT`), and the Programmer system prompt with that folder as its working path.
The task prompt gives the DB path, as for every agent. We do not use LAMBDA's file upload,
which only understands CSV/Excel.

**Follow-up turns work.** Unlike DataInterpreter, LAMBDA keeps the Programmer's message
history, so turn 2 of a task really answers turn 2 (V6 is still sent as one message to all
agents, see `configs/experiment.yaml`).

`stream_workflow` catches its own exceptions and only reports them in the chat text, so
`transcript.json` flags each turn with `workflow_error`; the traceback is in `logs/agent.log`.

## Build and check

```powershell
docker build -f agents/lambda/Dockerfile -t daua/lambda:base agents
```

```powershell
python scripts/smoke_test_agent.py --agent lambda --instance 002 --offline sheet1 42816
```

```powershell
python scripts/smoke_test_agent.py --agent lambda --instance 002 --prompt "Count the rows in sheet1."
```

Image changes from a plain `pip install -r requirements.txt`, each needed or neutral:
- `torch==2.4.1` from the **CPU** wheel index (same version; avoids several GB of CUDA libs).
- `matplotlib==3.8.4`, `seaborn==0.13.2`: same plotting set as every agent image.
- `beautifulsoup4==4.12.3`: the kernel preamble imports `bs4`, which `requirements.txt` omits.
  Without it every import after that line (json, math, joblib, scipy, statsmodels) is skipped.
- The full resolved environment is saved in the image at `/opt/lambda-pip-freeze.txt`.

`patches/` (Phase B/C) is still to come.
