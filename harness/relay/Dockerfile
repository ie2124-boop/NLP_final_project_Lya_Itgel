# Model relay image (shared by all agents). Standard library only.
#   docker build -t daua/relay:1 harness/relay
FROM python:3.11.11-slim-bookworm@sha256:081075da77b2b55c23c088251026fb69a7b2bf92471e491ff5fd75c192fd38e5
RUN useradd --create-home --uid 10001 --user-group relay && mkdir /logs && chown relay /logs
COPY relay.py /opt/relay.py
ENV PYTHONUNBUFFERED=1
USER 10001:10001
ENTRYPOINT ["python", "/opt/relay.py"]
