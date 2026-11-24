"""Phase 0 step 2: one test call to the shared LLM endpoint.

Confirms the key works and that the endpoint really serves DeepSeek-V3.2
(not V4). Standard library only, so it runs before any env is set up:

    python scripts/test_llm.py

Reads OPENROUTER_API_KEY / LLM_BASE_URL / LLM_MODEL from .env at the repo root.
Never prints the key.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_env(path: Path) -> dict:
    env = {}
    if not path.exists():
        sys.exit(f"Missing {path}. Run: copy .env.example .env  and paste your key into it.")
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def main() -> None:
    env = {**load_env(ROOT / ".env"), **{k: v for k, v in os.environ.items() if k.startswith(("LLM_", "OPENROUTER_"))}}
    key = env.get("OPENROUTER_API_KEY", "")
    base_url = env.get("LLM_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/")
    model = env.get("LLM_MODEL", "deepseek/deepseek-v3.2")
    if not key or key.startswith("sk-or-..."):
        sys.exit("OPENROUTER_API_KEY in .env is empty or still the placeholder.")

    body = {
        "model": model,
        "messages": [{"role": "user", "content": "Reply with exactly: OK"}],
        "max_tokens": 10,
        "temperature": 0,
    }
    req = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            resp = json.load(r)
    except urllib.error.HTTPError as e:
        sys.exit(f"HTTP {e.code}: {e.read().decode(errors='replace')[:500]}")
    except urllib.error.URLError as e:
        sys.exit(f"Network error: {e.reason}")

    served = resp.get("model")
    print(f"requested model : {model}")
    print(f"served model    : {served}")
    print(f"provider        : {resp.get('provider', '(not reported)')}")
    print(f"reply           : {resp['choices'][0]['message']['content']!r}")
    print(f"usage           : {resp.get('usage')}")
    print(f"latency         : {time.time() - t0:.1f}s")
    if served and "v3.2" not in served.lower():
        sys.exit("WARNING: served model is not V3.2 — do not run experiments on this endpoint.")
    print("PASS")


if __name__ == "__main__":
    main()
