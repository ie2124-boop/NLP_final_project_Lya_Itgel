# DataInterpreter (MetaGPT) — built from the official repo at a pinned commit.
#
# Build from the repo root (context = agents/ so the shared instrumentation is visible):
#   docker build -f agents/datainterpreter/Dockerfile -t daua/datainterpreter:base agents
#
# Contract (see run_task.py): /in/task.json -> /out/transcript.json + /out/sql_log.jsonl,
# DB working copy at /data, LLM settings from env (--env-file .env).

FROM python:3.11.11-slim-bookworm@sha256:081075da77b2b55c23c088251026fb69a7b2bf92471e491ff5fd75c192fd38e5

# MetaGPT requires Python >=3.9,<3.12. Pin the exact upstream commit for reproducibility.
ARG METAGPT_REPO=https://github.com/geekan/MetaGPT.git
ARG METAGPT_COMMIT=11cdf466d042aece04fc6cfd13b28e1a70341b1f

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update \
 && apt-get install -y --no-install-recommends git build-essential \
 && rm -rf /var/lib/apt/lists/*

# Clone inside Linux: the repo has paths too long for a default Windows checkout.
# Only deviation from upstream requirements: lancedb==0.4.0 no longer exists on PyPI
# (oldest available is 0.14.0). It is imported solely by metagpt/document_store/
# lancedb_store.py, which nothing imports, so we drop the line rather than bump it.
RUN git clone --filter=blob:none "$METAGPT_REPO" /opt/metagpt \
 && git -C /opt/metagpt checkout "$METAGPT_COMMIT" \
 && sed -i '/^lancedb==/d' /opt/metagpt/requirements.txt \
 && pip install -e /opt/metagpt

# Plotting libs the analysis code commonly imports. MetaGPT only ships matplotlib in a
# heavy optional extra (with torch). Same set will be installed in every agent image.
RUN pip install "matplotlib==3.8.4" "seaborn==0.13.2"

# pyarrow used to arrive transitively via lancedb (dropped above). Without it, the
# `qianfan` SDK puts a fake `pyarrow` stub on sys.path and pandas 2.1.1 crashes on
# import. 14.0.2 matches the upstream pins (pandas 2.1.1, numpy 1.26).
RUN pip install "pyarrow==14.0.2"

# Harness instrumentation (SQL trace) + adapter. PYTHONPATH makes sitecustomize load
# in every Python process, including the Jupyter kernel DataInterpreter spawns.
COPY _shared/sitecustomize.py /opt/daua/sitecustomize.py
COPY datainterpreter/run_task.py /opt/daua/run_task.py
ENV PYTHONPATH=/opt/daua \
    DAUA_SQL_LOG=/out/sql_log.jsonl \
    METAGPT_PROJECT_ROOT=/work

# Unprivileged user; agent's scratch files go to /work.
RUN useradd -m -u 1000 agent && mkdir -p /work /in /out /data && chown -R agent /work /out /data
USER agent
WORKDIR /work

ENTRYPOINT ["python", "/opt/daua/run_task.py"]
