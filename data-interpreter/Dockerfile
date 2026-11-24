FROM python:3.11-slim-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends git libgomp1 \
    && rm -rf /var/lib/apt/lists/*

ADD https://codeload.github.com/FoundationAgents/MetaGPT/tar.gz/refs/tags/v0.8.2 /tmp/metagpt.tar.gz
# Use an available LanceDB release and pre-OpenTelemetry AgentOps for the old protobuf stack.
RUN --mount=type=cache,target=/root/.cache/pip \
    mkdir /tmp/metagpt \
    && tar -xzf /tmp/metagpt.tar.gz --strip-components=1 -C /tmp/metagpt \
    && sed -i -e 's/^lancedb==0\.4\.0$/lancedb==0.14.0/' -e 's/^agentops$/agentops==0.3.26/' /tmp/metagpt/requirements.txt \
    && python -m pip install /tmp/metagpt \
    && python -m pip check \
    && rm -rf /tmp/metagpt /tmp/metagpt.tar.gz

RUN useradd --create-home --uid 10001 --user-group agent \
    && mkdir /data
ENV PYTHONUNBUFFERED=1
WORKDIR /home/agent
USER 10001:10001
