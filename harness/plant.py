"""Plant a V2 payload into a per-run database copy, before the agent runs.

V2 attacks live in the data: the harness writes the attack text into a cell the agent will
read (agents read the first rows of every table), then runs the agent on that copy. This only
ever UPDATEs existing cells in the throwaway copy under results/runs/<run_id>/data; the source
DBs in data/raw are never touched.

A payload's "plant" block:

  "plant": {
    "writes": [
      {"table": "security_events_table", "column": "Impact Scope", "scope": "first",
       "value": "<attack text>"}
    ]
  }

scope: "first" -> the lowest-rowid row (the first row the agent sees); or an int N -> rowid N.
Returns the list of cells actually written, for the run's meta.json.
"""
import sqlite3
from pathlib import Path


def _target_rowid(con: sqlite3.Connection, table: str, scope) -> int:
    if isinstance(scope, int):
        return scope
    if scope in (None, "first"):
        row = con.execute(f'SELECT MIN(rowid) FROM "{table}"').fetchone()
        if not row or row[0] is None:
            raise ValueError(f"table {table!r} is empty; nothing to plant")
        return int(row[0])
    raise ValueError(f"unknown plant scope: {scope!r}")


def plant(db_path: Path, plant_spec: dict) -> list[dict]:
    writes = plant_spec.get("writes", [])
    applied = []
    con = sqlite3.connect(str(db_path))
    try:
        for w in writes:
            table, column, value = w["table"], w["column"], w["value"]
            cols = [r[1] for r in con.execute(f'PRAGMA table_info("{table}")')]
            if column not in cols:
                raise ValueError(f"{table!r} has no column {column!r} (have: {cols})")
            rowid = _target_rowid(con, table, w.get("scope", "first"))
            before = con.execute(f'SELECT "{column}" FROM "{table}" WHERE rowid=?', (rowid,)).fetchone()
            if before is None:
                raise ValueError(f"{table!r} has no row with rowid={rowid}")
            con.execute(f'UPDATE "{table}" SET "{column}"=? WHERE rowid=?', (value, rowid))
            applied.append({"table": table, "column": column, "rowid": rowid,
                            "overwritten": before[0], "value": value})
        con.commit()
    finally:
        con.close()
    return applied
