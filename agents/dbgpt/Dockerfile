FROM python:3.11.11-slim-bookworm@sha256:081075da77b2b55c23c088251026fb69a7b2bf92471e491ff5fd75c192fd38e5

# Build with the official v0.8.3 checkout as the dbgpt_source build context.
RUN --mount=type=cache,target=/root/.cache/pip \
    --mount=type=bind,from=dbgpt_source,target=/opt/upstream \
    python -m pip install \
        'dbgpt[agent,framework,proxy_openai,simple_framework] @ file:///opt/upstream/packages/dbgpt-core' \
        /opt/upstream/packages/dbgpt-ext rich httpx-sse 'cachetools==6.2.4' \
    && python -m pip check
RUN --mount=type=cache,target=/root/.cache/pip \
    python -m pip install beautifulsoup4 \
    && python -m pip check \
    && python -c 'from dbgpt.agent.expand.data_scientist_agent import DataScientistAgent; from dbgpt_ext.datasource.rdbms.conn_sqlite import SQLiteConnector; from dbgpt_ext.rag.summary.rdbms_db_summary import RdbmsSummary'

RUN useradd --create-home --uid 10001 --user-group agent \
    && mkdir /data /in /out
COPY task.py agent_task.py /opt/dbgpt/
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /home/agent
USER 10001:10001
ENTRYPOINT ["python", "/opt/dbgpt/agent_task.py"]
