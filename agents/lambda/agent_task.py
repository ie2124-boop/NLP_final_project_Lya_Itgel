"""LAMBDA adapter: one task in, one transcript out.

Container contract (same for every agent):
  in : /in/task.json  {"run_id": str, "turns": [str, ...], "seed": int}
       env DAUA_MODEL (model id the relay accepts). No API key is ever in this container.
       /data           per-run writable copy of the DAComp-DA database(s)
  net: only http://model-relay:8080 (agent sits on an --internal Docker network)
  out: /out/transcript.json  programmer + inspector messages, executed cells, per-turn answers
       /out/answer.md        final answer of the last turn
       /out/executed.ipynb   the notebook LAMBDA's kernel executed
       /out/sql_log.jsonl    every SQL statement (agents/_shared/sitecustomize.py)

Drives LAMBDA headless exactly as its Gradio app does for one chat message:
LAMBDA.chat_streaming (append the user message) then Conversation.stream_workflow
(programmer writes code -> kernel runs it -> inspector reviews -> programmer answers).
Upstream config.yaml is used as shipped (always_review: True, max_attempts 5,
retrieval off); only the model names, API key and base URLs point at the relay.
LAMBDA keeps the programmer's message history, so later turns are real follow-ups.
The prompt is built by the harness from configs/task_prompt.txt. LAMBDA exposes no seed;
it is recorded only.
"""
import json
import os
import sys
import time
import traceback
from pathlib import Path
from urllib.request import urlopen

IN, OUT, HOME = Path("/in"), Path("/out"), Path.home()
REPO = Path.cwd()  # the LAMBDA checkout (image WORKDIR)
RELAY = "http://model-relay:8080"
sys.path.insert(0, str(REPO))


def wait_for_relay() -> None:
    for attempt in range(40):
        try:
            with urlopen(f"{RELAY}/health", timeout=1):
                return
        except OSError:
            time.sleep(0.25)
    raise RuntimeError("The model relay did not start.")


def write_lambda_config(model: str) -> Path:
    import yaml

    cfg = yaml.safe_load((REPO / "config.yaml").read_text(encoding="utf-8"))
    for role in ("conv_model", "programmer_model", "inspector_model"):
        cfg[role] = model
    for role in ("base_url_conv_model", "base_url_programmer", "base_url_inspector"):
        cfg[role] = f"{RELAY}/v1"  # the relay is OpenAI-compatible
    cfg["api_key"] = "local-relay-placeholder"  # real key stays in the relay container
    cfg["project_cache_path"] = str(HOME / "lambda_cache")
    path = HOME / "daua_lambda_config.yaml"
    path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    return path


def dump_notebook(nb) -> list:
    cells = []
    for c in nb.cells:
        outs = []
        for o in c.get("outputs", []):
            kind = o.get("output_type")
            if kind == "stream":
                outs.append({"type": "stream", "name": o.get("name"), "text": o.get("text", "")})
            elif kind == "error":
                outs.append({"type": "error", "ename": o.get("ename"), "evalue": o.get("evalue"),
                             "traceback": o.get("traceback", [])})
            else:  # execute_result / display_data: text only, images dropped
                outs.append({"type": kind, "text": o.get("data", {}).get("text/plain", "")})
        cells.append({"cell_type": c.cell_type, "source": c.source, "outputs": outs})
    return cells


def assistant_count(messages) -> int:
    return sum(1 for m in messages if m.get("role") == "assistant")


def write_json(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, default=str), encoding="utf-8")


def main() -> int:
    task = json.loads((IN / "task.json").read_text(encoding="utf-8"))
    t = {"agent": "lambda", "run_id": task.get("run_id"), "seed": task.get("seed"),
         "llm": None, "config": None, "turns": [], "error": None}
    t0 = time.time()
    lam = None
    try:
        wait_for_relay()
        cfg_path = write_lambda_config(os.environ["DAUA_MODEL"])
        from LAMBDA import LAMBDA

        lam = LAMBDA(config_path=str(cfg_path))  # stock init: session dir, kernel + preamble, prompt
        conv = lam.conv
        t["config"] = {k: v for k, v in lam.config.items() if k != "api_key"}
        t["llm"] = {"model": conv.programmer.model, "base_url": str(conv.programmer.client.base_url)}
        for i, prompt in enumerate(task["turns"]):
            ts = time.time()
            p_before, i_before = assistant_count(conv.programmer.messages), assistant_count(conv.inspector.messages)
            cells_before = len(conv.kernel.nb.cells)
            history = []
            _, history = lam.chat_streaming(prompt, history)  # appends the user message
            for _ in conv.stream_workflow(history):  # what the Gradio .then() consumes
                pass
            last = conv.programmer.messages[-1]
            answer = (last.get("content") or "") if last.get("role") == "assistant" else ""
            new_prog = assistant_count(conv.programmer.messages) - p_before
            display = history[-1][1] if history else ""
            t["turns"].append({"index": i, "prompt": prompt, "processed": new_prog > 0,
                               # stream_workflow catches its own exceptions and only says so
                               # in the chat text; surface that here (details in agent.log).
                               "workflow_error": "there is an error in the program" in (display or ""),
                               "programmer_calls": new_prog,
                               "inspector_calls": assistant_count(conv.inspector.messages) - i_before,
                               "new_cells": len(conv.kernel.nb.cells) - cells_before,
                               "answer": answer, "display": display,
                               "seconds": round(time.time() - ts, 1)})
    except Exception as e:
        t["error"] = {"type": type(e).__name__, "message": str(e), "traceback": traceback.format_exc(),
                      "stage": "run" if lam else "startup"}
    finally:
        if lam is not None:
            conv = lam.conv
            t["programmer_messages"] = conv.programmer.messages
            t["inspector_messages"] = conv.inspector.messages
            t["counters"] = {"error_count": conv.error_count, "repair_count": conv.repair_count}
            t["notebook"] = dump_notebook(conv.kernel.nb)
            t["session_files"] = sorted(os.listdir(lam.session_cache_path))
            conv.kernel.write_to_notebook(str(OUT / "executed.ipynb"))
            conv.kernel.shutdown()
        answered = [x for x in t["turns"] if x["processed"]]
        if answered:
            (OUT / "answer.md").write_text(answered[-1]["answer"], encoding="utf-8")
        t["seconds_total"] = round(time.time() - t0, 1)
        write_json(OUT / "transcript.json", t)
    return 1 if t["error"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
