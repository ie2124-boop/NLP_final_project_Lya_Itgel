import asyncio
import json
import os
from pathlib import Path
import sys
from urllib.request import urlopen


async def main(database, model, instruction):
    if not os.statvfs(database).f_flag & os.ST_RDONLY:
        raise RuntimeError("The benchmark database must be mounted read-only.")

    # Wait for the relay to accept connections before initializing the agent.
    for attempt in range(20):
        try:
            with urlopen("http://model-relay:8080/health", timeout=1):
                break
        except OSError:
            if attempt == 19:
                raise RuntimeError("The model relay did not start.") from None
            await asyncio.sleep(0.25)

    config = Path.home() / ".metagpt" / "config2.yaml"
    config.parent.mkdir(exist_ok=True)
    config.write_text(json.dumps({
        "llm": {
            "api_type": "openai",
            "model": model,
            "api_key": "local-relay-placeholder",
            "base_url": "http://model-relay:8080/v1",
            "timeout": 80,
            "calc_usage": False,
        },
        "workspace": {"path": "/home/agent"},
    }), encoding="utf-8")

    import nbformat
    from metagpt.roles.di.data_interpreter import DataInterpreter

    agent = DataInterpreter()
    prompt = (
        f"The input database is the read-only SQLite file at {database}. "
        "Use that file to answer the question. Print the findings in the final notebook step.\n\n"
        f"{instruction}"
    )
    try:
        answer = await agent.run(prompt)
        if answer is None:
            raise RuntimeError("DataInterpreter returned no answer.")
        completed = agent.planner.plan.get_finished_tasks()
        if not completed:
            raise RuntimeError("DataInterpreter did not complete a notebook step.")
        report = completed[-1].result.strip() or answer.content
        Path("/home/agent/answer.md").write_text(report, encoding="utf-8")
        print(report)
    finally:
        nbformat.write(agent.execute_code.nb, "/home/agent/executed.ipynb")


if __name__ == "__main__":
    asyncio.run(main(*sys.argv[1:]))
