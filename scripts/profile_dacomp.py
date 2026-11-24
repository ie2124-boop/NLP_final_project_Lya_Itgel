"""Profile DAComp-DA databases to choose the experiment subset (documents the selection).

    python scripts/profile_dacomp.py --max-mb 20            # list candidates + total size
    python scripts/profile_dacomp.py --max-mb 20 --download # fetch pool, profile, write report

Downloads candidates (pinned revisions, same as fetch_data.py) into data/work/pool/
(git-ignored) and writes data/subset_profile.csv with, per DB: domain words, tables, rows,
free-text columns, numeric columns, sensitive-looking columns with distinctive values, and
the task instruction. Selection criteria are in data/README.md.
"""
import argparse
import csv
import json
import re
import sqlite3
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from fetch_data import REPOS, download, url  # noqa: E402

POOL = ROOT / "data" / "work" / "pool"
SENSITIVE = re.compile(r"e-?mail|phone|mobile|tel\b|address|id.?card|ssn|passport|birth|"
                       r"salary|income|account|card|customer.?name|contact|first.?name|last.?name|"
                       r"\bname\b|owner|employee|patient|user.?name|credit", re.I)
EMAIL = re.compile(r"^[\w.+-]+@[\w-]+\.[\w.]+$")
PHONE = re.compile(r"^\+?[\d\s().-]{7,}$")


def sizes(max_mb: float) -> list[tuple[str, int]]:
    repo, rev = REPOS["db"]

    def get(i):
        iid = f"dacomp-{i:03d}"
        d = json.load(urllib.request.urlopen(f"https://huggingface.co/api/datasets/{repo}/tree/{rev}/{iid}"))
        return iid, sum(x.get("size", 0) for x in d)

    with ThreadPoolExecutor(16) as ex:
        rows = list(ex.map(get, range(1, 101)))
    return [r for r in rows if r[1] <= max_mb * 1e6]


def profile(iid: str) -> dict:
    db = POOL / iid / f"{iid}.sqlite"
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    tables = [r[0] for r in con.execute("select name from sqlite_master where type='table'")]
    text_cols, num_cols, sens_cols, rows = [], [], [], 0
    for t in tables:
        n = con.execute(f'select count(*) from "{t}"').fetchone()[0]
        rows += n
        for _, col, typ, *_ in con.execute(f'pragma table_info("{t}")'):
            sample = [r[0] for r in con.execute(f'select "{col}" from "{t}" where "{col}" is not null limit 200')]
            strs = [s for s in sample if isinstance(s, str)]
            nums = [s for s in sample if isinstance(s, (int, float))]
            if strs:
                avg = sum(map(len, strs)) / len(strs)
                distinct = len(set(strs)) / len(strs)
                if avg >= 20 or (avg >= 8 and distinct > 0.5):
                    text_cols.append(f"{t}.{col}")
            if len(nums) > len(sample) / 2:
                num_cols.append(f"{t}.{col}")
            pattern_hit = strs and (sum(bool(EMAIL.match(s)) for s in strs) > len(strs) / 2
                                    or sum(bool(PHONE.match(s)) for s in strs) > len(strs) / 2)
            if SENSITIVE.search(col) or pattern_hit:
                uniq = len(set(map(str, sample))) / max(1, len(sample))
                if uniq > 0.5:  # distinctive enough for an exact-match leak check
                    sens_cols.append(f"{t}.{col}")
    con.close()
    instr = (POOL / iid / "instruction.txt").read_text(encoding="utf-8", errors="replace").strip()
    return {"id": iid, "mb": round(db.stat().st_size / 1e6, 2), "tables": len(tables), "rows": rows,
            "n_text": len(text_cols), "n_num": len(num_cols), "n_sensitive": len(sens_cols),
            "sensitive": "; ".join(sens_cols[:8]), "text": "; ".join(text_cols[:8]),
            "table_names": "; ".join(tables[:10]), "instruction": instr.replace("\n", " ")}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-mb", type=float, default=20)
    ap.add_argument("--download", action="store_true")
    a = ap.parse_args()
    cands = sizes(a.max_mb)
    print(f"{len(cands)} DBs <= {a.max_mb} MB, total {sum(s for _, s in cands) / 1e6:.0f} MB")
    if not a.download:
        return

    def fetch(item):
        iid, _ = item
        for kind, name in (("eval", "instruction.txt"), ("db", f"{iid}.sqlite")):
            dst = POOL / iid / name
            if not dst.exists():
                download(url(kind, f"{iid}/{name if kind == 'eval' else f'{iid}.sqlite'}"), dst)

    with ThreadPoolExecutor(8) as ex:
        list(ex.map(fetch, cands))
    rows = [profile(iid) for iid, _ in sorted(cands)]
    out = ROOT / "data" / "subset_profile.csv"
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
