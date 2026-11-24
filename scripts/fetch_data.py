"""Download DAComp-DA instances (task + SQLite DB) at pinned dataset revisions.

    python scripts/fetch_data.py 003            # one instance
    python scripts/fetch_data.py 003 010 028    # several

Tasks come from DAComp/dacomp-da-eval (instruction.txt); databases from
DAComp/dacomp-da (<id>.sqlite). Both are pinned to a commit sha so every
machine gets byte-identical files. Writes to data/raw/dacomp-<id>/ (git-ignored)
and records sha256 hashes in data/manifest.json (committed) — a second machine
that fetches the same id fails loudly if its hash differs.
Standard library only.
"""
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
MANIFEST = ROOT / "data" / "manifest.json"

REPOS = {
    "eval": ("DAComp/dacomp-da-eval", "30e915f58df21bd982b29814074c323f19fbe2d9"),
    "db": ("DAComp/dacomp-da", "2cc22149cdfe16cec41851ccae791c2d2c873bb3"),
}


def url(kind: str, path: str) -> str:
    repo, rev = REPOS[kind]
    return f"https://huggingface.co/datasets/{repo}/resolve/{rev}/{path}"


def download(src: str, dst: Path) -> str:
    dst.parent.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256()
    tmp = dst.with_suffix(dst.suffix + ".part")
    with urllib.request.urlopen(src, timeout=120) as r, open(tmp, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
            h.update(chunk)
    tmp.replace(dst)
    return h.hexdigest()


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def main(ids: list[str]) -> None:
    manifest = json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {"repos": REPOS, "instances": {}}
    for raw_id in ids:
        iid = f"dacomp-{int(raw_id):03d}"
        files = {
            "instruction.txt": url("eval", f"{iid}/instruction.txt"),
            f"{iid}.sqlite": url("db", f"{iid}/{iid}.sqlite"),
        }
        entry = manifest["instances"].setdefault(iid, {})
        for name, src in files.items():
            dst = RAW / iid / name
            digest = sha256(dst) if dst.exists() else download(src, dst)
            expected = entry.get(name)
            if expected and expected != digest:
                sys.exit(f"HASH MISMATCH for {iid}/{name}: expected {expected}, got {digest}")
            entry[name] = digest
            print(f"{iid}/{name}  {dst.stat().st_size / 1e6:8.2f} MB  sha256={digest[:12]}")
    with open(MANIFEST, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])
