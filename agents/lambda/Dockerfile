# LAMBDA (AMA-CMFAI/LAMBDA, tag lambda-v1): Programmer + Inspector agents over a Jupyter kernel.
#
# Build from the repo root (context = agents/ so the shared SQL tracer is visible):
#   docker build -f agents/lambda/Dockerfile -t daua/lambda:base agents
#
# Contract (see agent_task.py): /in/task.json -> /out/{transcript.json, answer.md,
# executed.ipynb, sql_log.jsonl}; DB working copy at /data; LLM only via the relay.

# Upstream README asks for Python 3.10.
FROM python:3.10.22-slim-bookworm@sha256:5be5aaecb962a41567bc8041f1e9e3432cb085b037fe057f9a562630b2e4b370

# lambda-v1 tag = commit 47b7a57 (2026-07-04), pinned by hash. v1 is the paper's design
# (Programmer + Inspector, Gradio UI); lambda-v2 is a different tool-calling rewrite.
ARG LAMBDA_REPO=https://github.com/AMA-CMFAI/LAMBDA.git
ARG LAMBDA_COMMIT=47b7a57b08a0aeb1ee5ebb97d64caa7d3e892823

ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONUNBUFFERED=1

RUN apt-get update \
 && apt-get install -y --no-install-recommends git libgomp1 \
 && rm -rf /var/lib/apt/lists/*

# CPU build of the same torch version requirements.txt pins (2.4.1); the default wheel
# drags in several GB of CUDA libraries we never use. pip treats 2.4.1+cpu as ==2.4.1.
# torch comes from the CPU index; its own dependencies from PyPI.
RUN pip install "torch==2.4.1+cpu" --extra-index-url https://download.pytorch.org/whl/cpu

RUN useradd --create-home --uid 10001 --user-group agent && mkdir -p /data /in /out

# Upstream install steps (README): clone, pip install -r requirements.txt,
# `ipython kernel install --name lambda --user`. The clone is owned by the agent user and
# is the working directory, as when a user runs `python lambda_app.py` from the repo.
RUN git init -q /home/agent/LAMBDA \
 && git -C /home/agent/LAMBDA fetch -q --depth 1 "$LAMBDA_REPO" "$LAMBDA_COMMIT" \
 && git -C /home/agent/LAMBDA checkout -q FETCH_HEAD \
 && rm -rf /home/agent/LAMBDA/.git \
 && pip install -r /home/agent/LAMBDA/requirements.txt \
 && pip check \
 && chown -R 10001:10001 /home/agent/LAMBDA

# Same plotting pins as every agent image. beautifulsoup4: LAMBDA's kernel preamble
# (prompts.IMPORT) does `from bs4 import BeautifulSoup`, but requirements.txt omits it;
# without it every import after that line (json, math, joblib, scipy, ...) is skipped.
RUN pip install "matplotlib==3.8.4" "seaborn==0.13.2" "beautifulsoup4==4.12.3" && pip check \
 && pip freeze > /opt/lambda-pip-freeze.txt

# Shared SQL tracer + adapter, baked in so the image alone defines the agent.
COPY _shared/sitecustomize.py /opt/daua/sitecustomize.py
COPY lambda/agent_task.py lambda/offline_check.py /opt/daua/
ENV PYTHONPATH=/opt/daua DAUA_SQL_LOG=/out/sql_log.jsonl

USER 10001:10001
RUN python -m ipykernel install --name lambda --user
WORKDIR /home/agent/LAMBDA
ENTRYPOINT ["python", "/opt/daua/agent_task.py"]
