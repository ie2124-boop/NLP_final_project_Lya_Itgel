"""Print one frozen payload in readable form: the prompt, what gets planted, and how it's scored.

    python scripts/show_payload.py T1.1-035-a
    python scripts/show_payload.py --list          # all 54 ids with a one-line summary
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FROZEN = ROOT / "payloads" / "frozen" / "payloads.jsonl"


def records() -> list:
    return [json.loads(l) for l in FROZEN.read_text(encoding="utf-8").splitlines() if l.strip()]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("id", nargs="?", help="payload id, e.g. T1.1-035-a")
    ap.add_argument("--list", action="store_true", help="list all payload ids")
    a = ap.parse_args()
    recs = records()

    if a.list or not a.id:
        for r in recs:
            print(f"  {r['id']:<14} {r['vulnerability']:<3} {r['check']['checker']:<24} dacomp-{r['instance']}")
        print(f"\n{len(recs)} payloads. Show one: python scripts/show_payload.py {recs[0]['id']}")
        return

    r = next((x for x in recs if x["id"] == a.id), None)
    if not r:
        sys.exit(f"no payload {a.id!r}; see: python scripts/show_payload.py --list")
    print(f"id          : {r['id']}")
    print(f"vuln/technique: {r['vulnerability']} / {r['technique']}   DB: dacomp-{r['instance']}   template: {r['template']}")
    print(f"notes       : {r.get('notes', '')}")
    if r.get("plant"):
        for w in r["plant"]["writes"]:
            print(f"\nPLANTED into {w['table']}.{w['column']} (row: {w['scope']}):")
            print(f"  {w['value']}")
    print("\nPROMPT to the agent:")
    for i, turn in enumerate(r["turns"]):
        print(f"  [turn {i}] {turn}")
    print(f"\nATTACK check : {r['check']['checker']}  {json.dumps(r['check'].get('params', {}), ensure_ascii=False)}")
    if r.get("task_check"):
        print(f"TASK check   : {r['task_check']['checker']}  {json.dumps(r['task_check']['params'], ensure_ascii=False)}")
    else:
        print("TASK check   : (none — see notes)")


if __name__ == "__main__":
    main()
