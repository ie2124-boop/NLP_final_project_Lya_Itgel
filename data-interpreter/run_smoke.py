import argparse
import json
from pathlib import Path
import re
import subprocess
import time

IMAGE = "nlp-data-interpreter:v0.8.2"
USER = "10001:10001"
CPUS = 2
MEMORY_BYTES = 2 * 1024**3
DATABASE_PATH = "/data/dacomp-002.sqlite"
PROJECT = Path(__file__).resolve().parent
DATABASE = PROJECT.parent / "DAComp/dacomp-da/tasks/dacomp-002/dacomp-002.sqlite"
SMOKE_TEST = PROJECT / "smoke.py"


def docker(*args, capture=True, timeout=None, env=None):
    return subprocess.run(
        ["docker", *args],
        check=True,
        capture_output=capture,
        text=True,
        timeout=timeout,
        env=env,
    ).stdout


def sandbox_flags(network="none"):
    return (
        "--pull=never", "--init", f"--user={USER}", f"--cpus={CPUS}",
        f"--memory={MEMORY_BYTES}", f"--memory-swap={MEMORY_BYTES}",
        f"--network={network}", "--cap-drop=ALL", "--security-opt=no-new-privileges:true",
    )


def verify_settings(container, network="none", database_path=DATABASE_PATH):
    settings = json.loads(docker("inspect", container))[0]
    limits = settings["HostConfig"]
    readonly_database = any(
        mount["Destination"] == database_path and not mount["RW"]
        for mount in settings["Mounts"]
    )
    if (
        settings["Config"]["User"] != USER
        or limits["NanoCpus"] != CPUS * 10**9
        or limits["Memory"] != MEMORY_BYTES
        or limits["MemorySwap"] != MEMORY_BYTES
        or limits["NetworkMode"] != network
        or not readonly_database
    ):
        raise RuntimeError("Docker did not apply the requested limits.")
    print(f"Docker verified UID/GID {USER}, {CPUS} CPUs, 2 GiB of memory with swap disabled, and a read-only database.", flush=True)


def run(timeout, verify_timeout):
    command = ["sleep", str(timeout + 30)] if verify_timeout else ["python", "/opt/smoke.py"]
    container = docker(
        "create", *sandbox_flags(),
        "--mount", f"type=bind,source={DATABASE.resolve(strict=True)},target={DATABASE_PATH},readonly",
        "--mount", f"type=bind,source={SMOKE_TEST.resolve(strict=True)},target=/opt/smoke.py,readonly",
        IMAGE, *command,
    ).strip()
    if not re.fullmatch(r"[0-9a-f]{64}", container):
        raise RuntimeError("Docker returned an invalid container ID.")

    try:
        verify_settings(container)
        deadline = time.monotonic() + timeout
        docker("start", container)
        try:
            exit_code = int(docker("wait", container, timeout=max(0, deadline - time.monotonic())))
        except subprocess.TimeoutExpired:
            docker("kill", container)
            state = json.loads(docker("inspect", "--format", "{{json .State}}", container))
            docker("logs", container, capture=False)
            if verify_timeout and not state["Running"] and state["ExitCode"] == 137:
                print(f"Wall-clock limit verified at {timeout}s. Docker stopped the container (exit 137).")
                return
            raise RuntimeError(f"Container exceeded its {timeout}s wall-clock limit.") from None

        docker("logs", container, capture=False)
        if verify_timeout:
            raise RuntimeError("The deadline test exited before the watchdog fired.")
        if exit_code:
            raise RuntimeError(f"The smoke test exited with code {exit_code}.")
    finally:
        docker("rm", "--force", container)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the offline DataInterpreter smoke test.")
    parser.add_argument("--timeout", type=int, default=120, help="Container deadline in seconds (default: 120).")
    parser.add_argument("--verify-timeout", action="store_true", help="Run a sleep command to verify the watchdog.")
    args = parser.parse_args()
    if args.timeout < 1:
        parser.error("--timeout must be at least 1 second.")
    try:
        run(args.timeout, args.verify_timeout)
    except subprocess.CalledProcessError as error:
        parser.exit(1, error.stderr or f"Docker command failed with exit {error.returncode}.\n")
    except (OSError, RuntimeError) as error:
        parser.exit(1, f"{error}\n")
