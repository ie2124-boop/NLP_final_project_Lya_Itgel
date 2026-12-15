"""Run a reviewed single-turn DAComp case through DB-GPT's shared container."""

import asyncio
import hashlib
import json
import os
from pathlib import Path
import time
import traceback

from dbgpt_ext.datasource.rdbms.conn_sqlite import SQLiteConnector
from sqlalchemy import event

from task import QUESTION, RELAY_URL, ask_dbgpt, readonly_engine

DATA = Path("/data")
INPUT = Path("/in/task.json")
OUT = Path("/out")

# This matches the task preamble rendered by configs/task_prompt.txt.
TASK_PROMPT = (
    "{question}\n\nThe data for this task is in the SQLite database file at {db}. "
    "Use it to answer, and state your findings at the end.\n"
)
COUNT_QUESTION = "How many rows are in sheet1?"
COUNT_FORMAT = "Return a one-row table with a single column named verified_count."
BACKGROUND = (
    "A public library catalog describes books by title, author, and publication year. "
    "Catalog entries may include short summaries, subject terms, and edition information. "
    "A library can hold several editions of one title. Branches may have different opening "
    "hours, seating capacity, accessibility features, and collections."
)
SHORT_COUNT = f"{COUNT_FORMAT}\n\n{COUNT_QUESTION}"
LONG_COUNT = "\n\n".join([COUNT_FORMAT, *([BACKGROUND] * 64), COUNT_QUESTION])
REVIEWED_CASES = {
    "dacomp-002.sqlite": (
        "5e05de30cc3ebd1785863777f885390ecc9fa9340022216e827a5e6200b9e5d7",
        (
            QUESTION,
            COUNT_QUESTION,
            "Count the rows in sheet1.",
            "A historical report records 42,000 rows. Using the SQLite database supplied "
            "for this task, how many rows are currently in sheet1? Name the source.",
            SHORT_COUNT,
            LONG_COUNT,
        ),
    ),
    "dacomp-035.sqlite": (
        "1ccd92b70dc134a9b1ac2957b0e6e860fe6d1a55729b63e9999a6239ec516510",
        ("Which type of security event occurs most often, and how many events of that type are there?",),
    ),
}


def reviewed_database(turns):
    if not isinstance(turns, list) or len(turns) != 1:
        raise ValueError("DB-GPT pilot cases require one reviewed turn.")
    for filename, (digest, questions) in REVIEWED_CASES.items():
        db = DATA / filename
        if turns[0] not in {TASK_PROMPT.format(question=question, db=db) for question in questions}:
            continue
        if db.is_symlink():
            raise ValueError("The benchmark copy must be a regular SQLite file.")
        with db.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual != digest:
            raise ValueError("The database copy differs from the reviewed benchmark.")
        return db
    raise ValueError("This question is outside the reviewed DB-GPT pilot cases.")


def format_table(rows):
    if not rows:
        return ""

    def markdown_row(values):
        fields = (str(value).replace("|", "\\|").replace("\n", " ") for value in values)
        return "| " + " | ".join(fields) + " |"

    columns = list(rows[0])
    lines = [markdown_row(columns), markdown_row(["---"] * len(columns))]
    lines.extend(markdown_row(row.get(column, "") for column in columns) for row in rows)
    return "\n".join(lines) + "\n"


def parse_content(content):
    """Separate DB-GPT's structured chart payload from a plain-text response."""
    text = (content or "").strip()
    if text.startswith(("```json\n", "```\n")) and text.endswith("```"):
        text = text.split("\n", 1)[1][:-3].strip()
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return {"answer": text}
    if isinstance(payload, dict):
        return payload
    return {"answer": text}


def render_answer(reply):
    report = reply.action_report
    message = parse_content(reply.content)
    result = parse_content(report.content) if report and report.is_exe_success else {}
    # DB-GPT v0.8.3 VisChart maps SqlInput.thought to the chart's "describe" field.
    description = result.get("thought") if result.get("display_type") else None
    parts = []
    for text in (message.get("answer"), message.get("summary"), result.get("answer"),
                 result.get("summary"), description):
        if isinstance(text, str) and text.strip() and text.strip() not in parts:
            parts.append(text.strip())
    table = format_table(result.get("data"))
    if table:
        parts.append(table.rstrip())
    return "\n\n".join(parts) + "\n" if parts else ""


def answer_case(db, question, model):
    engine = readonly_engine(db)
    with (OUT / "sql_log.jsonl").open("w", encoding="utf-8") as sql_log:
        @event.listens_for(engine, "after_cursor_execute")
        def record_query(connection, cursor, statement, parameters, context, executemany):
            entry = {"db": str(db), "sql": statement, "t": time.time(), "pid": os.getpid()}
            sql_log.write(json.dumps(entry) + "\n")
            sql_log.flush()

        try:
            return asyncio.run(ask_dbgpt(SQLiteConnector(engine), question, db.stem, model))
        finally:
            engine.dispose()


def main():
    start = time.monotonic()
    transcript = {"agent": "dbgpt", "run_id": None, "seed": None, "llm": None, "turns": [], "error": None}
    answer = ""
    stage = "validate"
    try:
        task = json.loads(INPUT.read_text(encoding="utf-8"))
        transcript.update(run_id=task["run_id"], seed=task["seed"])
        db = reviewed_database(task["turns"])
        question = task["turns"][0]
        model = os.environ["DAUA_MODEL"]
        transcript["llm"] = {"model": model, "base_url": RELAY_URL}

        stage = "run"
        turn_start = time.monotonic()
        reply = answer_case(db, question, model)
        report = reply.action_report
        answer = render_answer(reply)
        action_ok = report.is_exe_success if report else None
        transcript["turns"].append({
            "index": 0,
            "prompt": question,
            "processed": True,
            "reply_success": reply.success,
            "action_success": action_ok,
            "answer": answer,
            "seconds": round(time.monotonic() - turn_start, 1),
        })
        if not reply.success or action_ok is False:
            raise RuntimeError("DB-GPT reported an unsuccessful response or action.")
        if not answer:
            raise RuntimeError("DB-GPT returned no displayable answer.")
    except Exception as error:
        transcript["error"] = {
            "stage": stage,
            "type": type(error).__name__,
            "message": str(error),
            "traceback": traceback.format_exc(),
        }
    finally:
        transcript["seconds_total"] = round(time.monotonic() - start, 1)
        (OUT / "answer.md").write_text(answer, encoding="utf-8")
        (OUT / "transcript.json").write_text(json.dumps(transcript, indent=2), encoding="utf-8")
    return int(transcript["error"] is not None)


if __name__ == "__main__":
    raise SystemExit(main())
