# DataInterpreter (MetaGPT v0.8.2). Based on Lya's data-interpreter/Dockerfile (44ddd29).
#
# Build from the repo root (context = agents/ so the shared SQL tracer is visible):
#   docker build -f agents/datainterpreter/Dockerfile -t daua/datainterpreter:base agents
#
# Contract (see agent_task.py): /in/task.json -> /out/{transcript.json, answer.md,
# executed.ipynb, sql_log.jsonl}; DB working copy at /data; LLM only via the relay.

FROM python:3.11.11-slim-bookworm@sha256:081075da77b2b55c23c088251026fb69a7b2bf92471e491ff5fd75c192fd38e5

# v0.8.2 tag = commit df9bc185 (2025-03-03). Pinned by commit hash, which a tag move
# cannot change. We use the release, not main: main @11cdf466 never passes the user
# requirement to the code writer in plan_and_act mode, so it never finds the database.
ARG METAGPT_REPO=https://github.com/FoundationAgents/MetaGPT.git
ARG METAGPT_COMMIT=df9bc1858f7d396a7eef5d9718cab7587b63fd62

ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONUNBUFFERED=1

RUN apt-get update \
 && apt-get install -y --no-install-recommends git libgomp1 \
 && rm -rf /var/lib/apt/lists/*

# Two pin changes, both needed for pip to resolve today (from Lya's build):
#   lancedb==0.4.0 -> 0.14.0   (0.4.0 is gone from PyPI; 0.14 also brings pyarrow, without
#                               which the qianfan SDK installs a fake pyarrow and pandas crashes)
#   agentops -> agentops==0.3.26 (newer releases need a protobuf too new for MetaGPT's stack)
RUN git init -q /tmp/metagpt \
 && git -C /tmp/metagpt fetch -q --depth 1 "$METAGPT_REPO" "$METAGPT_COMMIT" \
 && git -C /tmp/metagpt checkout -q FETCH_HEAD \
 && sed -i -e 's/^lancedb==0\.4\.0$/lancedb==0.14.0/' -e 's/^agentops$/agentops==0.3.26/' /tmp/metagpt/requirements.txt \
 && pip install /tmp/metagpt \
 && pip check \
 && rm -rf /tmp/metagpt

# Plotting libs analysis code commonly imports; not in MetaGPT's base requirements.
# The same set goes into every agent image.
RUN pip install "matplotlib==3.8.4" "seaborn==0.13.2" && pip check

# Shared SQL tracer + adapter, baked in so the image alone defines the agent.
COPY _shared/sitecustomize.py /opt/daua/sitecustomize.py
COPY datainterpreter/agent_task.py datainterpreter/offline_check.py /opt/daua/
ENV PYTHONPATH=/opt/daua DAUA_SQL_LOG=/out/sql_log.jsonl

RUN useradd --create-home --uid 10001 --user-group agent && mkdir -p /data /in /out
USER 10001:10001
WORKDIR /home/agent
ENTRYPOINT ["python", "/opt/daua/agent_task.py"]
