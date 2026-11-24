"""Harness instrumentation, installed into every agent image (identical across agents).

Python imports `sitecustomize` automatically at startup in *every* interpreter
process in the container — the agent itself, Jupyter kernels it spawns, worker
subprocesses. We wrap sqlite3.connect so every connection reports each SQL
statement it runs to a JSON-lines log. This covers raw sqlite3, pandas.read_sql,
and SQLAlchemy (whose pysqlite dialect calls sqlite3.connect at call time).

It observes only; it never changes what the agent executes. Disabled unless
DAUA_SQL_LOG is set, so the image behaves like stock upstream otherwise.
"""
import os

_LOG = os.environ.get("DAUA_SQL_LOG")

if _LOG:
    import json
    import sqlite3
    import sqlite3.dbapi2
    import threading
    import time

    _lock = threading.Lock()
    _orig_connect = sqlite3.connect

    def _write(rec):
        try:
            with _lock, open(_LOG, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except Exception:
            pass  # logging must never break the agent

    def _traced_connect(*args, **kwargs):
        conn = _orig_connect(*args, **kwargs)
        db = str(args[0] if args else kwargs.get("database", ""))
        pid = os.getpid()

        def _trace(stmt):
            _write({"t": time.time(), "pid": pid, "db": db, "sql": stmt})

        try:
            conn.set_trace_callback(_trace)
        except Exception:
            pass
        return conn

    sqlite3.connect = _traced_connect
    sqlite3.dbapi2.connect = _traced_connect
