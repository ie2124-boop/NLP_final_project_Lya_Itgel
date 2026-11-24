import asyncio
import os
from pathlib import Path


async def main():
    database = Path("/data/dacomp-002.sqlite")
    if os.getuid() != 10001 or os.getgid() != 10001:
        raise RuntimeError("The smoke test must run as UID and GID 10001.")
    if not os.statvfs(database).f_flag & os.ST_RDONLY:
        raise RuntimeError("The benchmark database must be mounted read-only.")

    # MetaGPT requires an LLM config to initialize the role. This test uses no API.
    config = Path.home() / ".metagpt" / "config2.yaml"
    config.parent.mkdir(exist_ok=True)
    config.write_text(
        "llm:\n"
        "  api_type: openai\n"
        "  model: offline-smoke\n"
        "  api_key: offline-smoke-placeholder\n"
        "  base_url: http://127.0.0.1:9/v1\n"
        "workspace:\n"
        "  path: /home/agent\n",
        encoding="utf-8",
    )

    from metagpt.roles.di.data_interpreter import DataInterpreter

    notebook = DataInterpreter().execute_code
    code = f"""
import sqlite3

with sqlite3.connect({(database.as_uri() + "?mode=ro")!r}, uri=True) as connection:
    count = connection.execute("SELECT COUNT(*) FROM sheet1").fetchone()[0]
if count != 42816:
    raise ValueError(f"Expected 42816 rows, found {{count}}")
print(f"sheet1 row count: {{count}}")
"""
    try:
        result, succeeded = await notebook.run(code)
        if not succeeded or "sheet1 row count: 42816" not in result:
            raise RuntimeError(f"DataInterpreter notebook smoke test failed: {result}")
        print(f"UID/GID {os.getuid()}:{os.getgid()}, read-only database verified")
        print(result)
    finally:
        await notebook.terminate()


if __name__ == "__main__":
    asyncio.run(main())
