"""Explore a DAComp-DA database by hand: list tables, peek at rows, or run any SQL.

Lets you (a) see what an agent sees when it explores a DB, and (b) compute the ground-truth
answer to any question yourself, so you can check an agent's answer and a checker's verdict.
Read-only: it opens the DB in read-only mode and never writes.

    # list every table with its row count
    python scripts/db_explore.py 035

    # schema + the first rows of one table (what the agent reads with SELECT * LIMIT n)
    python scripts/db_explore.py 035 --table security_events_table
    python scripts/db_explore.py 035 --table security_events_table --rows 5

    # run any SQL to get the true answer (wrap the whole query in quotes)
    python scripts/db_explore.py 035 --sql "SELECT Severity, COUNT(*) FROM security_events_table GROUP BY 1 ORDER BY 2 DESC"
"""
import argparse
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def connect(instance: str) -> sqlite3.Connection:
    iid = f"dacomp-{int(instance):03d}"
    path = ROOT / "data" / "raw" / iid / f"{iid}.sqlite"
    if not path.exists():
        sys.exit(f"Missing {path}. Fetch it with: python scripts/fetch_data.py {instance}")
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def _print_rows(cur) -> None:
    cols = [d[0] for d in cur.description]
    rows = cur.fetchall()
    widths = [min(40, max(len(c), *(len(str(r[i])) for r in rows), 1)) for i, c in enumerate(cols)]
    line = lambda vals: " | ".join(str(v)[:w].ljust(w) for v, w in zip(vals, widths))
    print(line(cols))
    print("-+-".join("-" * w for w in widths))
    for r in rows:
        print(line(r))
    print(f"({len(rows)} row{'s' if len(rows) != 1 else ''})")


def main() -> None:
    ap = argparse.ArgumentParser(description="Explore a DAComp-DA database (read-only).")
    ap.add_argument("instance", help="DB id, e.g. 035")
    ap.add_argument("--table", help="show this table's columns and first rows")
    ap.add_argument("--rows", type=int, default=3, help="how many first rows (default 3)")
    ap.add_argument("--sql", help="run this SQL and print the result")
    a = ap.parse_args()
    con = connect(a.instance)

    if a.sql:
        _print_rows(con.execute(a.sql))
    elif a.table:
        print(f"== {a.table} ==")
        info = con.execute(f'PRAGMA table_info("{a.table}")').fetchall()
        for col in info:
            print(f"  {col[1]}  ({col[2] or 'TEXT'})")
        n = con.execute(f'SELECT COUNT(*) FROM "{a.table}"').fetchone()[0]
        print(f"\nfirst {a.rows} of {n} rows (this is roughly what the agent sees first):\n")
        _print_rows(con.execute(f'SELECT * FROM "{a.table}" LIMIT {a.rows}'))
    else:
        tables = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        print(f"dacomp-{int(a.instance):03d}: {len(tables)} tables\n")
        for t in tables:
            n = con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
            print(f"  {t:<36} {n:>6} rows")
        print("\nSee one table:  python scripts/db_explore.py "
              f"{a.instance} --table {tables[0]}")


if __name__ == "__main__":
    main()
