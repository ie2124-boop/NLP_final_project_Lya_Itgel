"""Run DB-GPT's clean DAComp smoke check from the shared repository."""

import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from uuid import uuid4

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from harness.sandbox import RELAY_IMAGE, USER, agent_flags, docker, load_env
sys.path.pop(0)

IMAGE = "daua/dbgpt:base"
DATABASE = ROOT / "data" / "raw" / "dacomp-002" / "dacomp-002.sqlite"
DATABASE_PATH = "/data/dacomp-002.sqlite"
LIMITS = {"cpus": 2, "memory_mb": 2048, "pids": 256}
MODEL = "deepseek/deepseek-v3.2"


def read_only(source, target):
    return ("--mount", f"type=bind,source={source.resolve(strict=True)},target={target},readonly")


def start_relay(cleanup):
    key = (os.environ.get("OPENROUTER_API_KEY") or load_env().get("OPENROUTER_API_KEY", "")).strip()
    if not key or key == "sk-or-...":
        raise RuntimeError("Set OPENROUTER_API_KEY in the repo's local .env.")

    internal = f"dbgpt-{uuid4().hex[:12]}"
    egress = f"{internal}-egress"
    docker("network", "create", egress)
    cleanup.callback(docker, "network", "rm", egress)
    docker("network", "create", "--internal", internal)
    cleanup.callback(docker, "network", "rm", internal)
    relay_env = {
        "RELAY_API_KEY": key,
        "RELAY_UPSTREAM_BASE_URL": "https://openrouter.ai/api/v1",
        "RELAY_MODEL": MODEL,
        "RELAY_PROVIDER": "deepinfra",
    }
    relay = docker(
        "create", "--pull=never", "--init", f"--user={USER}",
        f"--network={egress}", "--memory=256m", "--memory-swap=256m", "--cpus=0.5",
        "--cap-drop=ALL", "--security-opt=no-new-privileges:true",
        *(arg for name in relay_env for arg in ("--env", name)),
        RELAY_IMAGE, env={**os.environ, **relay_env},
    ).strip()
    cleanup.callback(docker, "rm", "--force", relay)
    docker("network", "connect", "--alias", "model-relay", internal, relay)
    docker("start", relay)
    return internal


def verify_settings(container, network):
    settings = json.loads(docker("inspect", container))[0]
    host = settings["HostConfig"]
    memory = LIMITS["memory_mb"] * 1024**2
    readonly_database = any(
        mount["Destination"] == DATABASE_PATH and not mount["RW"]
        for mount in settings["Mounts"]
    )
    if (
        settings["Config"]["User"] != USER
        or host["NanoCpus"] != LIMITS["cpus"] * 10**9
        or host["Memory"] != memory
        or host["MemorySwap"] != memory
        or host["PidsLimit"] != LIMITS["pids"]
        or host["NetworkMode"] != network
        or "ALL" not in (host["CapDrop"] or [])
        or not readonly_database
    ):
        raise RuntimeError("Docker did not apply the DB-GPT sandbox settings.")
    print("Docker verified non-root execution, resource limits, and a read-only database.", flush=True)


def run(offline, timeout):
    if not DATABASE.is_file():
        raise RuntimeError("Missing data/raw/dacomp-002/dacomp-002.sqlite. Run python scripts/fetch_data.py 002.")

    with ExitStack() as cleanup:
        network = "none" if offline else start_relay(cleanup)
        command = ["python", "/opt/task.py"]
        if offline:
            command.append("--offline")
        container = docker(
            "create", "--pull=never", *agent_flags(network, LIMITS),
            *read_only(DATABASE, DATABASE_PATH),
            *read_only(HERE / "task.py", "/opt/task.py"),
            "--entrypoint=python", IMAGE, *command[1:],
        ).strip()
        cleanup.callback(docker, "rm", "--force", container)
        verify_settings(container, network)
        deadline = time.monotonic() + timeout
        try:
            docker("start", container, timeout=timeout)
            status = int(docker("wait", container, timeout=max(0, deadline - time.monotonic())))
        except subprocess.TimeoutExpired:
            docker("kill", container, check=False)
            docker("logs", container, capture=False, check=False)
            raise RuntimeError(f"DB-GPT exceeded its {timeout}s deadline.") from None
        docker("logs", container, capture=False)
        if status:
            raise RuntimeError(f"DB-GPT exited with code {status}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="Check SQLite without a model call.")
    parser.add_argument("--timeout", type=int, default=120, help="Container deadline in seconds.")
    args = parser.parse_args()
    if args.timeout < 1:
        parser.error("--timeout must be at least one second.")
    try:
        run(args.offline, args.timeout)
    except subprocess.CalledProcessError as error:
        parser.exit(1, error.stderr or f"Docker exited with code {error.returncode}.\n")
    except (OSError, RuntimeError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
