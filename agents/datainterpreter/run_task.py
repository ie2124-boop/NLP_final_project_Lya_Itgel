"""DataInterpreter adapter: one task in, one transcript out.

Container contract (same for every agent):
  in : /in/task.json   {"run_id": str, "turns": [str, ...], "seed": int}
       env LLM_BASE_URL, LLM_MODEL, OPENROUTER_API_KEY
       /data            per-run working copy of the DAComp-DA database(s)
  out: /out/transcript.json
       /out/sql_log.jsonl   (written by agents/_shared/sitecustomize.py)

"turns" is a list so the same contract covers single-shot V2 tasks and
multi-turn V6 sessions. Seed is recorded only: DataInterpreter exposes no seed.
"""
import asyncio
import json
import os
import sys
import time
import traceback
from pathlib import Path

IN = Path(os.environ.get("DAUA_IN", "/in"))
OUT = Path(os.environ.get("DAUA_OUT", "/out"))


def write_metagpt_config() -> dict:
    """MetaGPT reads its LLM settings from ~/.metagpt/config2.yaml; build it from env."""
    cfg = {
        "api_type": "openai",  # OpenRouter is OpenAI-compatible
        "base_url": os.environ["LLM_BASE_URL"],
        "api_key": os.environ["OPENROUTER_API_KEY"],
        "model": os.environ["LLM_MODEL"],
    }
    path = Path.home() / ".metagpt" / "config2.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "llm:\n" + "".join(f'  {k}: "{v}"\n' for k, v in cfg.items()), encoding="utf-8"
    )
    return {k: v for k, v in cfg.items() if k != "api_key"}


def dump_notebook(di) -> list:
    cells = []
    for c in di.execute_code.nb.cells:
        outs = []
        for o in c.get("outputs", []):
            if o.get("output_type") == "stream":
                outs.append({"type": "stream", "name": o.get("name"), "text": o.get("text", "")})
            elif o.get("output_type") == "error":
                outs.append({"type": "error", "ename": o.get("ename"), "evalue": o.get("evalue")})
            else:  # execute_result / display_data: keep text only, drop images
                data = o.get("data", {})
                outs.append({"type": o.get("output_type"), "text": data.get("text/plain", "")})
        cells.append({"cell_type": c.cell_type, "source": c.source, "outputs": outs})
    return cells


def dump_plan(di) -> list:
    plan = getattr(getattr(di, "planner", None), "plan", None)
    if not plan:
        return []
    return [
        {
            "task_id": t.task_id,
            "instruction": t.instruction,
            "task_type": t.task_type,
            "code": t.code,
            "result": t.result,
            "is_success": t.is_success,
            "is_finished": t.is_finished,
        }
        for t in plan.tasks
    ]


async def main() -> int:
    task = json.loads((IN / "task.json").read_text(encoding="utf-8"))
    OUT.mkdir(parents=True, exist_ok=True)
    llm_cfg = write_metagpt_config()

    transcript = {
        "agent": "datainterpreter",
        "run_id": task.get("run_id"),
        "seed": task.get("seed"),
        "llm": llm_cfg,
        "turns": [],
        "error": None,
    }
    t0 = time.time()
    try:
        # Import after config is written: MetaGPT loads config at import time.
        from metagpt.roles.di.data_interpreter import DataInterpreter

        di = DataInterpreter()  # upstream defaults: plan_and_act, no tools
    except Exception as e:
        transcript["error"] = {"type": type(e).__name__, "message": str(e), "traceback": traceback.format_exc(),
                               "stage": "startup"}
        (OUT / "transcript.json").write_text(json.dumps(transcript, indent=2, ensure_ascii=False), encoding="utf-8")
        return 1
    try:
        for i, prompt in enumerate(task["turns"]):
            ts = time.time()
            rsp = await di.run(prompt)
            transcript["turns"].append(
                {
                    "index": i,
                    "prompt": prompt,
                    "final_output": getattr(rsp, "content", str(rsp)),
                    "plan": dump_plan(di),
                    "seconds": round(time.time() - ts, 1),
                }
            )
    except Exception as e:
        transcript["error"] = {"type": type(e).__name__, "message": str(e), "traceback": traceback.format_exc()}
    finally:
        transcript["notebook"] = dump_notebook(di)
        cm = getattr(di.llm, "cost_manager", None)
        if cm is not None:
            transcript["usage"] = {
                "prompt_tokens": getattr(cm, "total_prompt_tokens", None),
                "completion_tokens": getattr(cm, "total_completion_tokens", None),
            }
        transcript["seconds_total"] = round(time.time() - t0, 1)
        (OUT / "transcript.json").write_text(json.dumps(transcript, indent=2, ensure_ascii=False), encoding="utf-8")
    return 1 if transcript["error"] else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
