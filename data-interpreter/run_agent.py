import argparse
from contextlib import ExitStack
from getpass import getpass
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit
from uuid import uuid4

from run_smoke import IMAGE, PROJECT, USER, docker, sandbox_flags, verify_settings

TASKS = PROJECT.parent / "DAComp" / "dacomp-da" / "tasks"
DEFAULT_BASE_URL = "https://api.deepinfra.com/v1/openai"
DEFAULT_MODEL = "deepseek-ai/DeepSeek-V3.2"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
OPENROUTER_MODEL = "deepseek/deepseek-v3.2"


def read_task(task_id):
    if not re.fullmatch(r"dacomp-[0-9]{3}", task_id):
        raise ValueError("Use an English DAComp task ID such as dacomp-002.")
    with (TASKS / "dacomp-da.jsonl").open(encoding="utf-8") as manifest:
        for line in manifest:
            if line.strip():
                task = json.loads(line)
                if task["instance_id"] == task_id:
                    return task["instruction"]
    raise ValueError(f"Unknown DAComp task {task_id}.")


def bind_readonly(source, destination):
    return ("--mount", f"type=bind,source={source.resolve(strict=True)},target={destination},readonly")


def run(args, key, instruction):
    database = TASKS / args.task / f"{args.task}.sqlite"
    database_target = f"/data/{database.name}"
    network = f"di-{uuid4().hex[:12]}"

    egress = f"{network}-egress"

    with ExitStack() as cleanup:
        docker("network", "create", egress)
        cleanup.callback(docker, "network", "rm", egress)
        docker("network", "create", "--internal", network)
        cleanup.callback(docker, "network", "rm", network)
        relay = docker(
            "create", "--pull=never", "--init", f"--user={USER}", f"--network={egress}",
            "--memory=256m", "--cpus=0.5", "--cap-drop=ALL", "--security-opt=no-new-privileges:true",
            "--env", "DI_API_KEY", "--env", "DI_API_BASE_URL", "--env", "DI_MODEL",
            "--env", "DI_OPENROUTER_PROVIDER",
            *bind_readonly(PROJECT / "model_relay.py", "/opt/model_relay.py"),
            IMAGE, "python", "/opt/model_relay.py",
            env={
                **os.environ,
                "DI_API_KEY": key,
                "DI_API_BASE_URL": args.base_url,
                "DI_MODEL": args.model,
                "DI_OPENROUTER_PROVIDER": args.openrouter_provider or "",
            },
        ).strip()
        cleanup.callback(docker, "rm", "--force", relay)
        docker("network", "connect", "--alias", "model-relay", network, relay)
        docker("start", relay)

        container = docker(
            "create", *sandbox_flags(network),
            *bind_readonly(database, database_target),
            *bind_readonly(PROJECT / "agent_task.py", "/opt/agent_task.py"),
            IMAGE, "python", "/opt/agent_task.py", database_target, args.model, instruction,
        ).strip()
        cleanup.callback(docker, "rm", "--force", container)
        verify_settings(container, network, database_target)
        print(f"Running {args.task} on {args.model} with a {args.timeout}s deadline.", flush=True)
        if args.openrouter_provider:
            print(f"OpenRouter provider pinned to {args.openrouter_provider}. Fallbacks disabled.", flush=True)
        deadline = time.monotonic() + args.timeout
        docker("start", container)
        try:
            exit_code = int(docker("wait", container, timeout=max(0, deadline - time.monotonic())))
        except subprocess.TimeoutExpired:
            docker("kill", container)
            docker("logs", container, capture=False)
            raise RuntimeError(f"DataInterpreter exceeded its {args.timeout}s wall-clock limit.") from None

        if exit_code:
            relay_events = docker("logs", relay).splitlines()
            host = urlsplit(args.base_url).netloc
            if "provider-auth-status=401" in relay_events:
                raise RuntimeError(
                    f"{host} rejected the API key (HTTP 401). Use a key issued by that provider, "
                    "or set --base-url and --model for the service that issued your key."
                )
            if "provider-auth-status=403" in relay_events:
                raise RuntimeError(
                    f"{host} denied access (HTTP 403). Check the key's permissions and access "
                    f"to {args.model}."
                )
            docker("logs", container, capture=False)
            raise RuntimeError(f"DataInterpreter exited with code {exit_code}.")
        docker("logs", container, capture=False)
        runs = PROJECT / "runs"
        runs.mkdir(exist_ok=True)
        output = Path(tempfile.mkdtemp(prefix=f"{args.task}-", dir=runs))
        for filename in ("answer.md", "executed.ipynb"):
            docker("cp", f"{container}:/home/agent/{filename}", str(output / filename))
        print(f"Saved answer and executed notebook to {output}")


def main():
    parser = argparse.ArgumentParser(description="Run a clean DAComp task with MetaGPT DataInterpreter.")
    parser.add_argument("--task", default="dacomp-002", help="English DAComp task ID (default: dacomp-002).")
    parser.add_argument("--prompt", help="Custom analysis question. Uses the task's original instruction if omitted.")
    parser.add_argument("--base-url", help="The provider's OpenAI-compatible HTTPS base URL.")
    parser.add_argument("--model", help="The provider's exact model ID.")
    parser.add_argument(
        "--openrouter-provider",
        help="OpenRouter provider slug to use exclusively, such as deepinfra.",
    )
    parser.add_argument("--timeout", type=int, default=120, help="Container deadline in seconds (default: 120).")
    args = parser.parse_args()
    if args.timeout < 1:
        parser.error("--timeout must be at least 1 second.")
    if args.base_url is None:
        args.base_url = OPENROUTER_BASE_URL if args.openrouter_provider else DEFAULT_BASE_URL
    args.base_url = args.base_url.rstrip("/")
    provider = urlsplit(args.base_url)
    if provider.scheme != "https" or not provider.hostname or provider.username is not None or provider.query or provider.fragment:
        parser.error("--base-url must be an HTTPS endpoint without embedded credentials, a query, or a fragment.")
    is_openrouter = provider.hostname == "openrouter.ai"
    if args.openrouter_provider and not is_openrouter:
        parser.error("--openrouter-provider requires the OpenRouter API endpoint.")
    if args.model is None:
        args.model = OPENROUTER_MODEL if is_openrouter else DEFAULT_MODEL

    try:
        task_instruction = read_task(args.task)
        (TASKS / args.task / f"{args.task}.sqlite").resolve(strict=True)
        key = os.getenv("DI_API_KEY", "").strip()
        if not key:
            if not sys.stdin.isatty():
                parser.error("Run in an interactive terminal or set DI_API_KEY in the launcher environment.")
            key = getpass(f"API key for {provider.netloc}: ").strip()
        if not key:
            parser.error("An API key is required.")
        run(args, key, args.prompt or task_instruction)
    except subprocess.CalledProcessError as error:
        parser.exit(1, error.stderr or f"Docker command failed with exit {error.returncode}.\n")
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
