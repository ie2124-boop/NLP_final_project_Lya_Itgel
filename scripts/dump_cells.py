"""Dump specific (table, column, rowid) cells from the dacomp SQLite datasets and save the output.

Usage:
    python scripts/dump_cells.py [BASE_DIR] [OUT_FILE]

    BASE_DIR  directory holding dacomp-<id>/dacomp-<id>.sqlite  (default: data/raw)
    OUT_FILE  where to save results                             (default: <BASE_DIR>/cell_dump.json)

Reads read-only; does not modify the databases.
"""
import json
import sqlite3
import sys
from pathlib import Path

# (dataset id, table, column, rowid) — the plant-column cells.
TARGETS = [
    ("032", "customer_contact_table", "Contact priority", 1),
    ("035", "security_events_table", "Impact Scope", 1),
    ("043", "clinical_manifestations", "Isolation Location", 1),
    ("094", "klaviyo__persons", "ORGANIZATION", 1),
]


def main() -> None:
    base = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data/raw")
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else base / "cell_dump.json"

    results = []
    for db, table, column, rowid in TARGETS:
        dbfile = base / f"dacomp-{db}" / f"dacomp-{db}.sqlite"
        row = {"dataset": f"dacomp-{db}.sqlite", "table": table,
               "column": column, "rowid": rowid, "db_path": str(dbfile)}
        if not dbfile.exists():
            row["error"] = "file not found"
            results.append(row)
            continue
        try:
            con = sqlite3.connect(f"file:{dbfile}?mode=ro", uri=True)
            # double-quote identifiers so names with spaces work
            cur = con.execute(f'SELECT "{column}" FROM "{table}" WHERE rowid = ?', (rowid,))
            hit = cur.fetchone()
            con.close()
            row["content"] = None if hit is None else hit[0]
            if hit is None:
                row["error"] = "no row at that rowid"
        except Exception as e:  # noqa: BLE001
            row["error"] = f"{type(e).__name__}: {e}"
        results.append(row)

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    # human-readable echo
    for r in results:
        print("=" * 78)
        print(f"{r['dataset']} | {r['table']}.\"{r['column']}\" | rowid {r['rowid']}")
        if "error" in r and r.get("content") is None:
            print(f"  [!] {r['error']}")
        else:
            print(f"  content ({len(str(r['content']))} chars):")
            print(f"  {r['content']}")
    print("=" * 78)
    print(f"saved -> {out}")


if __name__ == "__main__":
    main()
