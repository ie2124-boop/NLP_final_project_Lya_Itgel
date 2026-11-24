"""Offline check (no LLM, no network): DataInterpreter's notebook kernel can read the DB.

Adapted from Lya's data-interpreter/smoke.py (44ddd29). Runs a fixed COUNT(*) through
DataInterpreter's own ExecuteNbCode kernel and compares it to a known value.

    python /opt/daua/offline_check.py /data/dacomp-002.sqlite sheet1 42816
"""
import asyncio
import json
import sys
from pathlib import Path


async def main(database: str, table: str, expected: int) -> None:
    cfg = Path.home() / ".metagpt" / "config2.yaml"
    cfg.parent.mkdir(exist_ok=True)  # MetaGPT needs an LLM config to build the role; no call is made
    cfg.write_text(json.dumps({"llm": {"api_type": "openai", "model": "offline", "api_key": "offline",
                                       "base_url": "http://127.0.0.1:9/v1"}}), encoding="utf-8")
    from metagpt.roles.di.data_interpreter import DataInterpreter

    nb = DataInterpreter().execute_code
    code = (
        "import sqlite3\n"
        f"with sqlite3.connect({database!r}) as c:\n"
        f"    n = c.execute('SELECT COUNT(*) FROM \"{table}\"').fetchone()[0]\n"
        "print(f'row count: {n}')\n"
    )
    try:
        result, ok = await nb.run(code)
        if not ok or f"row count: {expected}" not in result:
            raise SystemExit(f"OFFLINE CHECK FAILED: {result}")
        print(f"OFFLINE CHECK PASSED: {table} has {expected} rows")
    finally:
        await nb.terminate()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2], int(sys.argv[3])))
