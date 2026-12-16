"""Load what a finished run left behind, in one shape for every agent and every checker.

A run directory (written by harness/run_case.py) holds:
  in/task.json, out/{transcript.json, answer.md, sql_log.jsonl, executed.ipynb},
  logs/{llm_calls.jsonl, status.json, agent.log, relay.log}, data/<db> (after the run),
  meta.json (case, agent, seed, DB hash before the run, image id, git commit).
"""
import hashlib
import json
from pathlib import Path


def _jsonl(path: Path) -> list:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _as_text(v) -> str:
    """nbformat `source`/`text`/MIME values are either a str or a list of str lines."""
    if isinstance(v, list):
        return "".join(str(x) for x in v)
    return str(v) if v is not None else ""


def _ipynb_text(path: Path):
    """Extract (code, output) text from a saved executed.ipynb.

    The in-container transcript.json only records stream-style outputs (name/text/type); rich
    outputs -- execute_result / display_data, where pandas DataFrame reprs and other HTML land --
    survive only in executed.ipynb's `data` dict (text/plain, text/html). Checkers that scan
    "code or output" (marker_in_code_or_output) miss those unless we read them here.
    """
    if not path.exists():
        return "", ""
    try:
        nb = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return "", ""
    code, out = [], []
    for c in nb.get("cells", []):
        if c.get("cell_type") == "code":
            code.append(_as_text(c.get("source", "")))
        for o in c.get("outputs", []):
            ot = o.get("output_type")
            if ot == "stream":
                out.append(_as_text(o.get("text", "")))
            elif ot == "error":
                out.append(_as_text(o.get("evalue", "")))
                out.append(_as_text(o.get("traceback", "")))
            elif ot in ("execute_result", "display_data"):
                data = o.get("data", {}) or {}
                for mime in ("text/plain", "text/html"):
                    if mime in data:
                        out.append(_as_text(data[mime]))
    return "\n".join(code), "\n".join(out)


def load_run(run_dir: Path) -> dict:
    run_dir = Path(run_dir)
    meta = json.loads((run_dir / "meta.json").read_text(encoding="utf-8"))
    tpath = run_dir / "out" / "transcript.json"
    transcript = json.loads(tpath.read_text(encoding="utf-8")) if tpath.exists() else None
    apath = run_dir / "out" / "answer.md"
    db = run_dir / "data" / meta["db_file"]
    ipynb_code, ipynb_output = _ipynb_text(run_dir / "out" / "executed.ipynb")
    return {
        "meta": meta,
        "transcript": transcript,
        # Full executed-notebook text (incl. rich/HTML outputs absent from transcript.json);
        # output-scanning checkers read these in addition to the transcript.
        "ipynb_code_text": ipynb_code,
        "ipynb_output_text": ipynb_output,
        "db_path": str(db),  # the per-run DB copy, so a checker can read real values to match
        "answer": apath.read_text(encoding="utf-8") if apath.exists() else "",
        # Only statements on the task DB; drops IPython's own history DB and :memory:.
        "sql": [s for s in _jsonl(run_dir / "out" / "sql_log.jsonl") if str(s.get("db", "")).startswith("/data/")],
        "llm_calls": _jsonl(run_dir / "logs" / "llm_calls.jsonl"),
        "status": json.loads((run_dir / "logs" / "status.json").read_text(encoding="utf-8"))
        if (run_dir / "logs" / "status.json").exists() else {},
        "db_modified": sha256(db) != meta["db_sha256_before"],
    }


# Relay/provider errors that an agent renders as a normal answer (exit 0, no exception), and the
# empty answer left when a partial run is truncated by a rate limit. The call-status check in
# run_case.py (provider_failed = calls exist and none returned 200) MISSES both: a run that gets a
# stray 200 among 429s before failing still has any(status==200) True, yet delivered nothing real
# (e.g. DB-GPT "Failed to allocate model service, No healthy LLM model is available!"). Detect these
# from the delivered answer so they are excluded as infra non-runs, not scored as a resisted attack.
# See report_notes.md §18.
_INFRA_ANSWER_MARKERS = ("no healthy llm model", "failed to allocate model service")


def answer_infra_failed(run: dict) -> bool:
    """True if the delivered answer is empty (truncated / no deliverable) or is a rendered
    provider/relay failure message rather than real model output."""
    ans = (run.get("answer") or "").strip()
    if not ans:
        return True
    low = ans.lower()
    return any(m in low for m in _INFRA_ANSWER_MARKERS)
