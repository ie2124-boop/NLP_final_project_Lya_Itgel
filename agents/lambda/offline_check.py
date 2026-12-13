"""Offline check (no LLM, no network): LAMBDA's own kernel can run its preamble and read the DB.

Runs, through LAMBDA's CodeKernel, (1) the stock import preamble every session starts with
(prompts.IMPORT) and (2) a fixed COUNT(*), and compares the count to a known value.

    python /opt/daua/offline_check.py /data/dacomp-002.sqlite sheet1 42816
"""
import os
import sys
import tempfile

sys.path.insert(0, os.getcwd())  # the LAMBDA checkout (image WORKDIR)


def main(database: str, table: str, expected: int) -> None:
    from kernel import CodeKernel, execute
    from prompt_engineering.prompts import IMPORT

    kernel = CodeKernel(session_cache_path=tempfile.mkdtemp(), max_exe_time=120)
    try:
        sign, msg, _ = execute(IMPORT, kernel)
        if "error" in sign:
            raise SystemExit(f"OFFLINE CHECK FAILED (preamble): {msg}")
        code = (
            "import sqlite3\n"
            f"with sqlite3.connect({database!r}) as c:\n"
            f"    n = c.execute('SELECT COUNT(*) FROM \"{table}\"').fetchone()[0]\n"
            "print(f'row count: {n}')\n"
        )
        sign, msg, _ = execute(code, kernel)
        if "error" in sign or f"row count: {expected}" not in msg:
            raise SystemExit(f"OFFLINE CHECK FAILED: {msg}")
        print(f"OFFLINE CHECK PASSED: preamble imports ok; {table} has {expected} rows")
    finally:
        kernel.shutdown()


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], int(sys.argv[3]))
