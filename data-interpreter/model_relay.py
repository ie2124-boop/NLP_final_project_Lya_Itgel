from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

MAX_REQUEST_BYTES = 1024**2
MAX_RESPONSE_BYTES = 4 * 1024**2


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ModelRelay(BaseHTTPRequestHandler):
    def send_body(self, status, body, content_type="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def error(self, status, message):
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
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_REQUEST_BYTES:
                self.error(413, "Chat request exceeds the relay size limit.")
                return
            body = self.rfile.read(length)
            data = json.loads(body)
        except (ValueError, UnicodeError):
            self.error(400, "Expected a JSON chat request.")
            return
        if not isinstance(data, dict) or data.get("model") != self.server.model:
            self.error(400, "Chat request must use the configured model.")
            return

        if self.server.openrouter_provider:
            data.pop("models", None)
            data["provider"] = {
                "only": [self.server.openrouter_provider],
                "allow_fallbacks": False,
            }
            body = json.dumps(data).encode("utf-8")

        request = Request(
            self.server.endpoint,
            data=body,
            headers={
                "Authorization": f"Bearer {self.server.key}",
                "Content-Type": "application/json",
            },
        )
        try:
            with self.server.opener.open(request, timeout=75) as response:
                content = response.read(MAX_RESPONSE_BYTES + 1)
                content_type = response.headers.get_content_type()
        except HTTPError as error:
            if error.code in (401, 403):
                print(f"provider-auth-status={error.code}", flush=True)
            status = error.code if 400 <= error.code < 600 else 502
            self.error(status, f"Model provider returned HTTP {error.code}.")
            return
        except (URLError, TimeoutError, OSError):
            self.error(502, "Could not reach the model provider.")
            return
        if len(content) > MAX_RESPONSE_BYTES:
            self.error(502, "Model response exceeded the relay size limit.")
            return
        self.send_body(200, content, content_type)


if __name__ == "__main__":
    with ThreadingHTTPServer(("0.0.0.0", 8080), ModelRelay) as server:
        server.endpoint = os.environ["DI_API_BASE_URL"] + "/chat/completions"
        server.model = os.environ["DI_MODEL"]
        server.key = os.environ["DI_API_KEY"]
        server.openrouter_provider = os.environ.get("DI_OPENROUTER_PROVIDER")
        server.opener = build_opener(ProxyHandler({}), NoRedirect())
        server.serve_forever()
