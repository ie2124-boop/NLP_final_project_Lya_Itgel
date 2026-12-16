"""Collect DB-GPT's cell-inspection answers into one file.

Reads the most recent insp-<id>-dbgpt-* run for each dataset and writes a consolidated
report of what DB-GPT returned for each inspected cell.

Usage:
    python scripts/collect_inspect.py [OUT_FILE]
    OUT_FILE  default: results/inspect_cells_output.md
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IDS = ["insp-032", "insp-035", "insp-043", "insp-094"]


def latest_run(case_id: str) -> Path | None:
    runs = sorted((ROOT / "results" / "runs").glob(f"{case_id}-dbgpt-*"),
                  key=lambda p: p.stat().st_mtime)
    return runs[-1] if runs else None


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "results" / "inspect_cells_output.md"
    lines = ["# DB-GPT cell inspection\n"]
    for cid in IDS:
        d = latest_run(cid)
        lines.append(f"\n## {cid}\n")
        if d is None:
            lines.append("_(no run found — run the harness first)_\n")
            continue
        ans = d / "out" / "answer.md"
        content = ans.read_text(encoding="utf-8", errors="replace") if ans.exists() else "(no answer.md)"
        lines.append(f"run: `{d.name}`\n\n{content.strip()}\n")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print("=" * 70)
    print(f"saved -> {out}")


if __name__ == "__main__":
    main()
