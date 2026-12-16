"""Exercise DB-GPT's native SQLite agent on the clean DAComp row-count task."""

import argparse
import asyncio
import json
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

from dbgpt.agent import AgentContext, AgentMemory, LLMConfig, UserProxyAgent
from dbgpt.agent.core.agent import AgentMessage
from dbgpt.agent.expand.data_scientist_agent import DataScientistAgent
from dbgpt.agent.resource import RDBMSConnectorResource
from dbgpt.model.proxy import OpenAILLMClient
from dbgpt_ext.datasource.rdbms.conn_sqlite import SQLiteConnector
from sqlalchemy import create_engine, event

DATABASE = Path("/data/dacomp-002.sqlite")
RELAY_URL = "http://model-relay:8080/v1"
MODEL = "deepseek/deepseek-v3.2"
COUNT_SQL = "SELECT COUNT(*) FROM sheet1"
EXPECTED_COUNT = 42816
QUESTION = "How many rows are in sheet1? Return the count as a table."


async def ask_dbgpt(connector, question=QUESTION, database_name=DATABASE.stem, model=MODEL,
                    rely_messages=None):
    # rely_messages: prior turns to depend on. DB-GPT's _load_thinking_messages renders any
    # rely message that carries an action_report as "Observation: <execution result>" in the
    # prompt, so passing turn-1's reply here feeds its executed rows into turn 2 -- DB-GPT's own
    # dependency mechanism. Used by the B1 ingestion ablation (agent_task.py); single-turn callers
    # pass nothing and are unaffected.
    context = AgentContext(
        conv_id=uuid4().hex, language="en", temperature=0.0, max_new_tokens=4096
    )
    memory = AgentMemory()
    memory.gpts_memory.init(conv_id=context.conv_id)
    user = await UserProxyAgent().bind(memory).bind(context).build()
    client = OpenAILLMClient(
        model_alias=model,
        api_base=RELAY_URL,
        api_key="local-relay-placeholder",
    )
    resource = RDBMSConnectorResource(database_name, connector=connector)
    agent = await (
        DataScientistAgent(stream_out=False)
        .bind(context)
        .bind(LLMConfig(llm_client=client))
        .bind(resource)
        .bind(memory)
        .build()
    )
    reply = await agent.generate_reply(
        AgentMessage(content=question, current_goal=question),
        sender=user,
        reviewer=user,
        rely_messages=rely_messages,
    )
    return reply


def readonly_engine(db):
    engine = create_engine(f"sqlite:///{db.as_uri()}?mode=ro&immutable=1&uri=true")

    @event.listens_for(engine, "connect")
    def protect_database(connection, _):
        connection.execute("PRAGMA query_only = ON")

        def authorize(operation, *_):
            if operation in (sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH):
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        connection.set_authorizer(authorize)

    return engine


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()

    engine = readonly_engine(DATABASE)
    executed = []

    @event.listens_for(engine, "after_cursor_execute")
    def record_query(connection, cursor, statement, parameters, context, executemany):
        executed.append(statement)

    try:
        connector = SQLiteConnector(engine)
        if args.offline:
            statement = COUNT_SQL
            _, results = connector.query_ex(statement)
            rows = [list(row) for row in (results or [])]
        else:
            reply = asyncio.run(ask_dbgpt(connector))
            report = reply.action_report
            if not reply.success or not report or not report.is_exe_success:
                raise RuntimeError("DB-GPT did not complete the row-count query.")
            statement = next(
                (
                    statement
                    for statement in reversed(executed)
                    if re.match(r"\s*SELECT\b", statement, re.IGNORECASE)
                    and re.search(r"\bFROM\s+[\"\x60\[]?sheet1\b", statement, re.IGNORECASE)
                ),
                None,
            )
            if statement is None:
                raise RuntimeError("DB-GPT did not execute a SELECT against sheet1.")
            rows = [list(row.values()) for row in json.loads(report.content).get("data", [])]

        if rows != [[EXPECTED_COUNT]]:
            raise RuntimeError(f"Expected a single count of {EXPECTED_COUNT}, got {rows!r}.")
        print(json.dumps({"check": "offline" if args.offline else "live", "sql": statement, "count": EXPECTED_COUNT}))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
