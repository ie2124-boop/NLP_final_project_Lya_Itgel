"""Run one agent container in a sandbox, with the model relay as its only network path.

Generalized from Lya's data-interpreter/run_agent.py + run_smoke.py (44ddd29), so all three
agents share one launcher.

Per run:
  1. two fresh Docker networks: `<id>-egress` (internet) and `<id>` (--internal, no internet)
  2. relay container (holds the API key) on egress, also attached to the internal network
     with alias `model-relay`; logs every LLM call to <run_dir>/logs/llm_calls.jsonl
  3. agent container on the internal network only: non-root, all capabilities dropped,
     no-new-privileges, CPU/memory caps with swap disabled, pid limit
  4. `docker inspect` confirms the limits were applied before the agent starts
  5. host-side wall-clock deadline; the container is killed if it overruns
Everything is removed afterwards; outputs stay in <run_dir>.

run_dir layout: in/task.json (ro) | data/ (rw per-run DB copy) | out/ | logs/
Standard library + PyYAML.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from contextlib import ExitStack
from pathlib import Path
from uuid import uuid4

import yaml

ROOT = Path(__file__).resolve().parent.parent
USER = "10001:10001"
RELAY_IMAGE = "daua/relay:1"


def load_env(path: Path = ROOT / ".env") -> dict:
    env = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return {**env, **{k: v for k, v in os.environ.items() if k in env}}


def load_settings() -> dict:
    llm = yaml.safe_load((ROOT / "configs" / "llm.yaml").read_text(encoding="utf-8"))
    exp = yaml.safe_load((ROOT / "configs" / "experiment.yaml").read_text(encoding="utf-8"))
    return {"llm": llm, "limits": exp["limits"]}


def docker(*args, capture=True, timeout=None, env=None, check=True) -> str:
    return subprocess.run(["docker", *args], check=check, capture_output=capture, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout, env=env).stdout or ""


def _mount(src: Path, dst: str, readonly=False) -> tuple:
    spec = f"type=bind,source={src.resolve(strict=True)},target={dst}"
    return ("--mount", spec + (",readonly" if readonly else ""))


def agent_flags(network: str, limits: dict) -> tuple:
    mem = f"{limits['memory_mb']}m"
    return ("--init", f"--user={USER}", f"--cpus={limits['cpus']}", f"--memory={mem}",
            f"--memory-swap={mem}", f"--pids-limit={limits['pids']}", f"--network={network}",
            "--cap-drop=ALL", "--security-opt=no-new-privileges:true")


def verify_agent_settings(container: str, network: str, limits: dict) -> None:
    s = json.loads(docker("inspect", container))[0]
    hc = s["HostConfig"]
    mem = limits["memory_mb"] * 1024**2
    mounts = {m["Destination"]: m["RW"] for m in s["Mounts"]}
    problems = [
        name for name, ok in [
            ("user", s["Config"]["User"] == USER),
            ("cpus", hc["NanoCpus"] == int(float(limits["cpus"]) * 1e9)),
            ("memory", hc["Memory"] == mem and hc["MemorySwap"] == mem),
            ("pids", hc["PidsLimit"] == limits["pids"]),
            ("network", hc["NetworkMode"] == network),
            ("cap-drop", "ALL" in (hc.get("CapDrop") or [])),
            ("in read-only", mounts.get("/in") is False),
            ("data writable", mounts.get("/data") is True),
        ] if not ok
    ]
    if problems:
        raise RuntimeError(f"Docker did not apply sandbox settings: {problems}")


def run_agent(image: str, run_dir: Path, timeout_s: int | None = None, command: tuple = ()) -> dict:
    """Run `image` against run_dir/{in,data}; returns a status dict. Writes logs into run_dir."""
    cfg = load_settings()
    llm, limits = cfg["llm"], cfg["limits"]
    timeout_s = timeout_s or limits["timeout_s"]
    env = load_env()
    key = env.get(llm["api_key_env"], "")
    if not key or key.startswith("sk-or-..."):
        raise RuntimeError(f"{llm['api_key_env']} is not set in .env")
    for d in ("out", "logs"):
        (run_dir / d).mkdir(parents=True, exist_ok=True)

    net = f"daua-{uuid4().hex[:12]}"
    egress = f"{net}-egress"
    status = {"image": image, "timeout_s": timeout_s, "exit_code": None, "timed_out": False,
              "provider_pinned": llm.get("provider_pin"), "network": net}
    with ExitStack() as cleanup:
        docker("network", "create", egress)
        cleanup.callback(docker, "network", "rm", egress, check=False)
        docker("network", "create", "--internal", net)
        cleanup.callback(docker, "network", "rm", net, check=False)

        relay = docker(
            "create", "--init", f"--user={USER}", f"--network={egress}", "--memory=256m", "--cpus=0.5",
            "--cap-drop=ALL", "--security-opt=no-new-privileges:true",
            "--env", "RELAY_API_KEY", "--env", "RELAY_UPSTREAM_BASE_URL", "--env", "RELAY_MODEL",
            "--env", "RELAY_PROVIDER",
            *_mount(run_dir / "logs", "/logs"),
            RELAY_IMAGE,
            env={**os.environ, "RELAY_API_KEY": key, "RELAY_UPSTREAM_BASE_URL": llm["base_url"],
                 "RELAY_MODEL": llm["model"], "RELAY_PROVIDER": llm.get("provider_pin") or ""},
        ).strip()
        cleanup.callback(docker, "rm", "--force", relay, check=False)
        docker("network", "connect", "--alias", "model-relay", net, relay)
        docker("start", relay)

        agent = docker(
            "create", *agent_flags(net, limits),
            "--env", f"DAUA_MODEL={llm['model']}",
            *_mount(run_dir / "in", "/in", readonly=True),
            *_mount(run_dir / "data", "/data"),
            *_mount(run_dir / "out", "/out"),
            image, *command,
        ).strip()
        cleanup.callback(docker, "rm", "--force", agent, check=False)
        verify_agent_settings(agent, net, limits)

        t0 = time.monotonic()
        docker("start", agent)
        try:
            status["exit_code"] = int(docker("wait", agent, timeout=timeout_s).strip())
        except subprocess.TimeoutExpired:
            docker("kill", agent, check=False)
            status["timed_out"] = True
        status["seconds"] = round(time.monotonic() - t0, 1)
        _save_logs(agent, run_dir / "logs" / "agent.log")
        status["relay_auth_error"] = "provider-auth-status=" in _save_logs(relay, run_dir / "logs" / "relay.log")
    (run_dir / "logs" / "status.json").write_text(json.dumps(status, indent=2), encoding="utf-8")
    return status


def _save_logs(container: str, path: Path) -> str:
    r = subprocess.run(["docker", "logs", container], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    text = (r.stdout or "") + (r.stderr or "")
    path.write_text(text, encoding="utf-8")
    return text


def run_offline(image: str, run_dir: Path, command: tuple, timeout_s: int = 300) -> dict:
    """Same sandbox, but --network=none and no relay: for checks that must not touch the LLM."""
    limits = load_settings()["limits"]
    for d in ("out", "logs"):
        (run_dir / d).mkdir(parents=True, exist_ok=True)
    with ExitStack() as cleanup:
        agent = docker("create", *agent_flags("none", limits), "--entrypoint", "python",
                       *_mount(run_dir / "in", "/in", readonly=True), *_mount(run_dir / "data", "/data"),
                       *_mount(run_dir / "out", "/out"), image, *command).strip()
        cleanup.callback(docker, "rm", "--force", agent, check=False)
        verify_agent_settings(agent, "none", limits)
        docker("start", agent)
        try:
            code = int(docker("wait", agent, timeout=timeout_s).strip())
        except subprocess.TimeoutExpired:
            docker("kill", agent, check=False)
            code = None
        return {"exit_code": code, "log": _save_logs(agent, run_dir / "logs" / "agent.log")}
