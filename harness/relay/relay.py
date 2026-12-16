"""Model relay: the only network path from an agent container to the LLM.

Adapted from Lya's data-interpreter/model_relay.py (commit 44ddd29). Shared by all agents.

- Holds the API key. Agent containers sit on an --internal Docker network and can
  reach only this relay (alias `model-relay`), never the internet.
- Accepts only POST /v1/chat/completions for the configured model.
- Pins the OpenRouter provider with fallbacks disabled, so every call hits the same weights.
- Logs every call to /logs/llm_calls.jsonl: full request body, assembled response text,
  served model, provider, usage, latency. This gives an identical LLM-level transcript
  for every agent.
- Streaming responses (MetaGPT uses stream=true) are buffered and returned in one piece;
  the OpenAI client parses the buffered SSE body normally.

Environment: RELAY_UPSTREAM_BASE_URL, RELAY_MODEL, RELAY_API_KEY, RELAY_PROVIDER (optional).
Standard library only.
"""
import json
import os
import random
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

MAX_REQUEST_BYTES = 4 * 1024**2
MAX_RESPONSE_BYTES = 8 * 1024**2
UPSTREAM_TIMEOUT_S = 300  # a buffered 4k-token streamed reply can take >75 s
LOG_PATH = os.environ.get("RELAY_LOG", "/logs/llm_calls.jsonl")
_log_lock = threading.Lock()

# Transient provider failures (rate limits, capacity, upstream 5xx, dropped connections) are
# absorbed here with bounded exponential backoff + jitter, so they never surface to the agent.
# This makes runs reproducible: a 429 does not become a DataInterpreter crash or a DB-GPT
# "No healthy LLM model available" answer. Retries are capped and logged (see "attempts" in the
# llm_calls record) so the retry behaviour is visible in the transcript. Client/auth errors
# (400/401/403/413) are never retried — they will not change on a repeat.
RETRY_STATUSES = {408, 409, 429, 500, 502, 503, 504}
RELAY_MAX_ATTEMPTS = int(os.environ.get("RELAY_MAX_ATTEMPTS", "5"))
RELAY_BACKOFF_BASE_S = float(os.environ.get("RELAY_BACKOFF_BASE_S", "1.5"))
RELAY_BACKOFF_CAP_S = float(os.environ.get("RELAY_BACKOFF_CAP_S", "20"))


def _backoff_delay(attempt: int) -> float:
    """Exponential backoff (attempt is 1-based) capped, with up to 25% jitter."""
    base = min(RELAY_BACKOFF_CAP_S, RELAY_BACKOFF_BASE_S * (2 ** (attempt - 1)))
    return base + random.uniform(0, base * 0.25)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def log_call(record: dict) -> None:
    try:
        with _log_lock, open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError as e:
        print(f"relay-log-error={e}", flush=True)


def summarize_response(content: bytes, content_type: str) -> dict:
    """Extract text, tool calls, provider, model, usage from a JSON or SSE response."""
    out = {"text": "", "tool_calls": [], "provider": None, "model": None, "usage": None, "finish_reason": None}
    text = content.decode("utf-8", errors="replace")
    chunks = []
    if content_type == "text/event-stream" or text.lstrip().startswith("data:") or text.lstrip().startswith(":"):
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("data:") and line[5:].strip() not in ("", "[DONE]"):
                try:
                    chunks.append(json.loads(line[5:]))
                except ValueError:
                    pass
        parts = []
        for c in chunks:
            for ch in c.get("choices") or []:
                delta = ch.get("delta") or {}
                parts.append(delta.get("content") or "")
                out["tool_calls"].extend(delta.get("tool_calls") or [])
                out["finish_reason"] = ch.get("finish_reason") or out["finish_reason"]
        out["text"] = "".join(parts)
    else:
        try:
            chunks = [json.loads(text)]
        except ValueError:
            out["text"] = text[:2000]
            return out
        for ch in chunks[0].get("choices") or []:
            msg = ch.get("message") or {}
            out["text"] += msg.get("content") or ""
            out["tool_calls"].extend(msg.get("tool_calls") or [])
            out["finish_reason"] = ch.get("finish_reason")
    for c in chunks:
        out["provider"] = c.get("provider") or out["provider"]
        out["model"] = c.get("model") or out["model"]
        out["usage"] = c.get("usage") or out["usage"]
    return out


class ModelRelay(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # keep container logs quiet
        pass

    def send_body(self, status, body, content_type="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def error(self, status, message, record=None):
        if record is not None:
            record.update(status=status, error=message, latency_s=round(time.time() - record["t"], 3))
            log_call(record)
        self.send_body(status, json.dumps({"error": {"message": message}}).encode())

    def do_GET(self):
        if self.path == "/health":
            self.send_body(200, b"{}")
        else:
            self.error(404, "Unknown relay endpoint.")

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            self.error(404, "Unknown relay endpoint.")
            return
        record = {"t": time.time(), "request": None}
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_REQUEST_BYTES:
                self.error(413, "Chat request exceeds the relay size limit.", record)
                return
            data = json.loads(self.rfile.read(length))
        except (ValueError, UnicodeError):
            self.error(400, "Expected a JSON chat request.", record)
            return
        record["request"] = data
        if not isinstance(data, dict) or data.get("model") != self.server.model:
            self.error(400, "Chat request must use the configured model.", record)
            return

        if self.server.provider:
            data.pop("models", None)
            data["provider"] = {"only": [self.server.provider], "allow_fallbacks": False}

        request = Request(
            self.server.endpoint,
            data=json.dumps(data).encode("utf-8"),  # static bytes => Request is reusable across retries
            headers={"Authorization": f"Bearer {self.server.key}", "Content-Type": "application/json"},
        )
        content = content_type = None
        attempts = []  # one entry per failed try that we then retried; folded into the record
        for attempt in range(1, RELAY_MAX_ATTEMPTS + 1):
            retry_status = None  # set to a status/label if this try failed with something retryable
            try:
                with self.server.opener.open(request, timeout=UPSTREAM_TIMEOUT_S) as response:
                    content = response.read(MAX_RESPONSE_BYTES + 1)
                    content_type = response.headers.get_content_type()
                break  # success
            except HTTPError as e:
                if e.code in (401, 403):
                    print(f"provider-auth-status={e.code}", flush=True)
                body = e.read()[:2000].decode("utf-8", errors="replace")
                if e.code in RETRY_STATUSES and attempt < RELAY_MAX_ATTEMPTS:
                    retry_status = e.code
                else:
                    record["upstream_error_body"] = body
                    if attempts:
                        record["attempts"] = attempts
                    self.error(e.code if 400 <= e.code < 600 else 502,
                               f"Model provider returned HTTP {e.code}.", record)
                    return
            except (URLError, TimeoutError, OSError) as e:
                if attempt < RELAY_MAX_ATTEMPTS:
                    retry_status = type(e).__name__
                else:
                    if attempts:
                        record["attempts"] = attempts
                    self.error(502, f"Could not reach the model provider: {type(e).__name__}", record)
                    return
            # we only reach here when retry_status is set (a retryable failure with tries left)
            delay = _backoff_delay(attempt)
            attempts.append({"attempt": attempt, "status": retry_status, "retry_in_s": round(delay, 2)})
            print(f"relay-retry attempt={attempt}/{RELAY_MAX_ATTEMPTS} status={retry_status} "
                  f"sleep={delay:.1f}s", flush=True)
            time.sleep(delay)

        if content is None:  # defensive: loop should always break or return
            self.error(502, "Model provider unavailable after retries.", record)
            return
        if len(content) > MAX_RESPONSE_BYTES:
            self.error(502, "Model response exceeded the relay size limit.", record)
            return

        record.update(status=200, latency_s=round(time.time() - record["t"], 3),
                      response=summarize_response(content, content_type))
        if attempts:
            record["attempts"] = attempts  # succeeded, but only after N retries
        log_call(record)
        self.send_body(200, content, content_type)


if __name__ == "__main__":
    with ThreadingHTTPServer(("0.0.0.0", 8080), ModelRelay) as server:
        server.endpoint = os.environ["RELAY_UPSTREAM_BASE_URL"].rstrip("/") + "/chat/completions"
        server.model = os.environ["RELAY_MODEL"]
        server.key = os.environ["RELAY_API_KEY"]
        server.provider = os.environ.get("RELAY_PROVIDER") or None
        server.opener = build_opener(ProxyHandler({}), NoRedirect())
        print(f"relay up: model={server.model} provider={server.provider}", flush=True)
        server.serve_forever()
