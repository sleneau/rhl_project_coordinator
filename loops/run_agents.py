#!/usr/bin/env python3
"""Run Prompt Factory agents serially with a fresh Codex context per item."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import queue
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any


HERE = Path(__file__).resolve().parent
PREFERENCES_PATH = HERE / "agent_preferences.json"
DEFAULT_OMLX_URL = "http://127.0.0.1:8000/v1"
PRODUCER_ROLES = {"architecture", "decomposition", "coding", "refactor"}
ALL_ROLES = PRODUCER_ROLES | {"review"}
CAPABILITY_RANK = {"low": 0, "standard": 1, "high": 2, "frontier": 3}


class RunnerError(RuntimeError):
    pass


class RunRecorder:
    """Mirror runner and agent output to the terminal and a local forensic file."""

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.stream = path.open("w", encoding="utf-8", buffering=1)
        self.lock = threading.Lock()

    def emit(self, message: str = "", *, color: str | None = None) -> None:
        line = f"{message}\n"
        with self.lock:
            self.stream.write(line)
            self.stream.flush()
            if color and sys.stdout.isatty():
                print(f"\033[{color}m{message}\033[0m", flush=True)
            else:
                print(message, flush=True)

    def agent_output(self, text: str) -> None:
        with self.lock:
            self.stream.write(text)
            self.stream.flush()
            sys.stdout.write(text)
            sys.stdout.flush()

    def close(self) -> None:
        with self.lock:
            self.stream.close()


class ScheduleClock:
    """A monotonic five-minute trigger cadence, independent of wall-clock changes."""

    def __init__(self, interval: int, recorder: RunRecorder):
        self.interval = interval
        self.recorder = recorder
        self.next_tick = time.monotonic()
        self.lock = threading.Lock()

    def attempted(self) -> None:
        with self.lock:
            now = time.monotonic()
            while self.next_tick <= now:
                self.next_tick += self.interval

    def active_tick(self, agent_id: str) -> None:
        with self.lock:
            now = time.monotonic()
            if now < self.next_tick:
                return
            while self.next_tick <= now:
                self.next_tick += self.interval
        self.recorder.emit(
            f"{iso_timestamp()} | SCHEDULE | Five-minute trigger attempted; "
            f"skipped because agent {agent_id} is still running."
        )

    def wait_until_tick(self, stop_file: Path) -> bool:
        announced = False
        while True:
            if stop_file.exists():
                return False
            with self.lock:
                delay = self.next_tick - time.monotonic()
            if delay <= 0:
                return True
            if not announced:
                self.recorder.emit(
                    f"{iso_timestamp()} | SCHEDULE | Next agent trigger in "
                    f"{max(1, int(delay))} seconds."
                )
                announced = True
            time.sleep(min(delay, 1.0))


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Deterministically select and claim Prompt Factory work, run one fresh "
            "agent session at a time, and repeat on a five-minute cadence. "
            "The default is continuous operation until stopped or an agent fails."
        ),
        epilog="Use loops/kill_agents.sh WORKING_DIR for a graceful stop between operations.",
    )
    parser.add_argument("working_dir", type=Path)
    parser.add_argument("--iterations", "-n", type=positive_int, default=None,
                        help="maximum operations (default: unlimited; stop with the kill script)")
    parser.add_argument("--interval-seconds", type=positive_int, default=300,
                        help="seconds between trigger attempts (default: 300)")
    parser.add_argument("--stage", choices=("auto", "producer", "review"), default="auto",
                        help="auto prefers eligible production work, then independent reviews")
    parser.add_argument("--backend", choices=("auto", "codex", "omlx"), default="auto",
                        help="agent provider; auto follows the role preference hierarchy")
    parser.add_argument("--model", help="override the selected model for every role")
    parser.add_argument("--model-for", action="append", default=[], metavar="ROLE=MODEL",
                        help="override one role's model; repeatable and takes precedence over --model")
    parser.add_argument("--omlx-url", default=os.environ.get("OMLX_BASE_URL", DEFAULT_OMLX_URL),
                        help="OpenAI-compatible oMLX API root (default: %(default)s)")
    parser.add_argument("--omlx-api-key", default=os.environ.get("OMLX_API_KEY"),
                        help="optional local oMLX API key; prefer OMLX_API_KEY environment variable")
    parser.add_argument("--max-runtime-seconds", type=positive_int,
                        help="hard per-agent runtime limit; default is lease duration minus 60 seconds")
    parser.add_argument("--agent-id-prefix", default="runner",
                        help="prefix for generated per-operation agent IDs")
    parser.add_argument("--stop-file", default="STOP_AGENT_LOOP",
                        help="stop before the next operation if this file exists (default: %(default)s)")
    parser.add_argument("--review-id", help="limit --stage review to this review ID")
    arguments = sys.argv[1:] if argv is None else argv
    if not arguments:
        parser.print_help()
        raise SystemExit(0)
    return parser.parse_args(arguments)


def positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return parsed


def load_preferences() -> dict[str, Any]:
    return json.loads(PREFERENCES_PATH.read_text(encoding="utf-8"))


def load_workspace_config(root: Path) -> tuple[dict[str, Any], Path, Path]:
    config_path = root / ".prompt-factory.json"
    if not config_path.is_file():
        raise RunnerError(f"Not a Prompt Factory working directory: missing {config_path}")
    config = json.loads(config_path.read_text(encoding="utf-8"))
    prompt_dir = Path(config["prompt_dir"])
    if not prompt_dir.is_absolute():
        prompt_dir = root / prompt_dir
    tools_dir = prompt_dir.resolve() / "tools"
    local_config_path = root / ".prompt-factory.local.json"
    code_dir = root / "code"
    if local_config_path.is_file():
        local_config = json.loads(local_config_path.read_text(encoding="utf-8"))
        raw_code = local_config.get("code_dir")
        if raw_code:
            code_dir = Path(raw_code)
            if not code_dir.is_absolute():
                code_dir = root / code_dir
        else:
            primary = local_config.get("code_workspaces", {}).get("primary", {})
            if primary.get("path"):
                code_dir = Path(primary["path"])
    return config, tools_dir, code_dir.resolve()


def command_for(tools_dir: Path, tool: str, args: list[str]) -> list[str]:
    path = tools_dir / tool
    if not path.is_file():
        raise RunnerError(f"Missing deterministic tool: {path}; initialize or repair the workspace")
    return [sys.executable, str(path), *args]


def run_json(command: list[str], *, cwd: Path, timeout: int = 60) -> dict[str, Any]:
    result = subprocess.run(command, cwd=cwd, text=True, capture_output=True, timeout=timeout)
    if result.returncode:
        detail = result.stderr.strip() or result.stdout.strip()
        raise RunnerError(f"Command failed ({Path(command[1]).name}): {detail}")
    try:
        value = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RunnerError(f"Deterministic tool returned invalid JSON: {result.stdout[:500]}") from exc
    if not isinstance(value, dict):
        raise RunnerError("Deterministic tool returned JSON that was not an object")
    return value


def omlx_models(base_url: str, api_key: str | None, timeout: float = 2.0) -> set[str]:
    headers = {"Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(f"{base_url.rstrip('/')}/models", headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (OSError, urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        return set()
    return {str(row.get("id")) for row in payload.get("data", []) if row.get("id")}


def match_model(preferred: str, available: set[str], aliases: dict[str, str]) -> str | None:
    requested = aliases.get(preferred.lower(), preferred)
    if requested in available:
        return requested
    folded = {name.casefold(): name for name in available}
    if requested.casefold() in folded:
        return folded[requested.casefold()]
    # oMLX model IDs can include their namespace, while the configured preference
    # intentionally uses the readable model directory name.
    matches = [name for name in available if name.casefold().endswith(requested.casefold())]
    return sorted(matches)[0] if len(matches) == 1 else None


def model_overrides(items: list[str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for item in items:
        role, separator, model = item.partition("=")
        if not separator or role not in ALL_ROLES or not model.strip():
            raise RunnerError(f"Invalid --model-for {item!r}; use ROLE=MODEL for {sorted(ALL_ROLES)}")
        result[role] = model.strip()
    return result


def choose_runtime(
    role: str,
    *,
    backend: str,
    global_model: str | None,
    role_models: dict[str, str],
    available_omlx: set[str],
    preferences: dict[str, Any],
    minimum_review_tier: str = "high",
) -> dict[str, str]:
    aliases = preferences.get("model_aliases", {})
    requested = role_models.get(role) or global_model
    if requested:
        if backend == "codex":
            tier = capability_for_model(requested)
            require_review_tier(role, tier, minimum_review_tier)
            return {"provider": "codex", "model": requested, "capability_tier": tier}
        if backend == "omlx":
            found = match_model(requested, available_omlx, aliases)
            if not found:
                raise RunnerError(f"Model {requested!r} is not available from oMLX at the configured URL")
            tier = capability_for_model(found)
            require_review_tier(role, tier, minimum_review_tier)
            return {"provider": "omlx", "model": found, "capability_tier": tier}
        found = match_model(requested, available_omlx, aliases)
        if found:
            tier = capability_for_model(found)
            require_review_tier(role, tier, minimum_review_tier)
            return {"provider": "omlx", "model": found, "capability_tier": tier}
        if requested.lower() in aliases or any(token in requested.lower() for token in ("mistral-small-24b", "llama-3.1-8b")):
            raise RunnerError(f"Requested local model {requested!r} is not available from oMLX")
        if shutil_which("codex"):
            tier = capability_for_model(requested)
            require_review_tier(role, tier, minimum_review_tier)
            return {"provider": "codex", "model": requested, "capability_tier": tier}
        raise RunnerError(f"Explicit model {requested!r} is not available through oMLX and Codex is unavailable")

    candidates = preferences["roles"][role]
    if backend != "auto":
        candidates = [item for item in candidates if item["provider"] == backend]
        if not candidates:
            raise RunnerError(f"No {backend} preference is configured for role {role}")
    for candidate in candidates:
        provider = candidate["provider"]
        if provider == "codex" and shutil_which("codex"):
            tier = candidate["capability_tier"]
            if role == "review" and CAPABILITY_RANK[tier] < CAPABILITY_RANK.get(minimum_review_tier, 2):
                continue
            return {"provider": "codex", "model": "", "capability_tier": candidate["capability_tier"]}
        if provider == "omlx":
            found = match_model(candidate["model"], available_omlx, aliases)
            if found:
                tier = candidate["capability_tier"]
                if role == "review" and CAPABILITY_RANK[tier] < CAPABILITY_RANK.get(minimum_review_tier, 2):
                    continue
                return {"provider": "omlx", "model": found, "capability_tier": candidate["capability_tier"]}
    raise RunnerError(f"No viable configured model is available for role {role}")


def capability_for_model(model: str) -> str:
    lowered = model.lower()
    if "llama-3.1-8b" in lowered:
        return "standard"
    if "mistral-small-24b" in lowered:
        return "high"
    return "frontier"


def require_review_tier(role: str, tier: str, minimum: str) -> None:
    if role == "review" and CAPABILITY_RANK.get(tier, -1) < CAPABILITY_RANK.get(minimum, 2):
        raise RunnerError(
            f"Review model capability {tier!r} is below the workspace minimum {minimum!r}"
        )


def shutil_which(command: str) -> str | None:
    # Keep this runner dependency-free; the Python stdlib performs PATH lookup.
    from shutil import which

    return which(command)


def role_for(selection: dict[str, Any]) -> str:
    if selection.get("kind") == "review":
        return "review"
    role_path = Path(str(selection.get("role_path", "")))
    role = role_path.stem
    if role not in PRODUCER_ROLES:
        raise RunnerError(f"No unattended runner is configured for selected role {role!r}")
    return role


def get_code_dir(tools_dir: Path, root: Path, fallback: Path) -> Path:
    try:
        status = run_json(command_for(tools_dir, "pf-code", ["status", str(root)]), cwd=root)
        local = status.get("local_paths", {}).get("primary")
        if local:
            return Path(local).resolve()
    except (RunnerError, subprocess.TimeoutExpired):
        pass
    return fallback


def producer_candidate(tools_dir: Path, root: Path) -> dict[str, Any] | None:
    selection = run_json(
        command_for(tools_dir, "pf-select", [str(root), "--remote-state"]), cwd=root
    )
    if selection.get("result") == "work":
        if selection.get("kind") == "recovery":
            raise RunnerError(
                "A Prompt Factory repository recovery marker is present; resolve it before running agents"
            )
        return {"stage": "producer", **selection}
    return None


def review_candidate(tools_dir: Path, root: Path, review_id: str | None) -> dict[str, Any] | None:
    reviews = run_json(
        command_for(tools_dir, "pf-review", ["list", str(root), "--state", "pending"]), cwd=root
    ).get("reviews", [])
    eligible = []
    now = dt.datetime.now(dt.timezone.utc)
    for review in reviews:
        phase = review.get("phase")
        available = phase == "awaiting-reviewer"
        if phase == "reviewing":
            lock_path = root / "reviews" / "processing" / f"{review.get('review_id')}.json"
            if lock_path.is_file():
                try:
                    lock = json.loads(lock_path.read_text(encoding="utf-8"))
                    expires = dt.datetime.fromisoformat(str(lock["expires_at"]).replace("Z", "+00:00"))
                    available = expires <= now
                except (OSError, KeyError, ValueError, json.JSONDecodeError):
                    available = False
        if available:
            eligible.append(review)
    if review_id:
        eligible = [review for review in eligible if review.get("review_id") == review_id]
    if not eligible:
        return None
    return {"stage": "review", "review_id": sorted(eligible, key=lambda item: item.get("created_at", ""))[0]["review_id"]}


def select_candidate(args: argparse.Namespace, tools_dir: Path, root: Path) -> dict[str, Any] | None:
    if args.stage in ("auto", "producer"):
        producer = producer_candidate(tools_dir, root)
        if producer:
            return producer
        if args.stage == "producer":
            return None
    if args.stage in ("auto", "review"):
        return review_candidate(tools_dir, root, args.review_id)
    return None


def claim_candidate(
    candidate: dict[str, Any],
    *,
    tools_dir: Path,
    root: Path,
    agent_id: str,
    runtime: dict[str, str],
) -> dict[str, Any]:
    provider_args = ["--provider", runtime["provider"], "--capability-tier", runtime["capability_tier"]]
    if runtime["model"]:
        provider_args += ["--model", runtime["model"]]
    if candidate["stage"] == "producer":
        command = command_for(
            tools_dir,
            "pf-claim",
            [str(root), "--agent-id", agent_id, "--item-id", candidate["item_id"], *provider_args],
        )
    else:
        command = command_for(
            tools_dir,
            "pf-review",
            ["claim", str(root), "--agent-id", agent_id, "--review-id", candidate["review_id"], *provider_args],
        )
    return run_json(command, cwd=root, timeout=180)


def make_prompt(root: Path, tools_dir: Path, claim: dict[str, Any], stage: str, role: str) -> str:
    relative_role = str(claim.get("role_path") or f"{Path(tools_dir).parent}/agents/roles/{role}.md")
    target = str(claim.get("target_path") or claim.get("path") or "")
    profile = role_load_profile(root / "agent-load-requirements.md", role)
    prelude = [
        "You are running exactly one Prompt Factory agent operation in a fresh context.",
        f"Stage: {stage}. Role: {role}.",
        f"Working directory: {root}",
        f"Read the shared contract at {root / 'instructions.md'}.",
        f"Read your role definition at {root / relative_role if not Path(relative_role).is_absolute() else relative_role}.",
        f"Work only on the claimed target: {root / target if target and not Path(target).is_absolute() else target or '(the claimed review manifest)'}.",
        "Follow the extracted minimum-load profile below; do not load broad ledgers or unrelated tasks.",
        "The JSON below is authoritative for item, role, lease, generation, branch, and runtime. Do not select different work.",
        "Keep the lease alive with the supplied deterministic renewal tool when needed. The runner also renews it.",
        "Finish through Prompt Factory's submit/review protocol. Do not claim completion unless the deterministic tool accepted it.",
        "If blocked, report the failure with pf-fail (producer) or leave a clear review report (reviewer). Never approve or merge work outside the recorded review policy.",
        "",
        "Claim record:",
        "```json",
        json.dumps(claim, sort_keys=True, indent=2),
        "```",
        "",
        "Minimum load profile:",
        profile,
    ]
    if role in {"coding", "refactor"}:
        prelude.extend([
            "",
            f"Product code checkout: {get_code_dir(tools_dir, root, root / 'code')}",
            "Use the independent code repository for product changes; never put product code in the coordination repository.",
        ])
    if role == "review":
        prelude.extend([
            "",
            f"Before inspecting code, run: {tools_dir / 'pf-code'} prepare {root} {claim.get('review_id')}",
            "Submit the review with pf-review submit and a verdict, requirement coverage, errors, missing work, tests, risks, and code references.",
        ])
    return "\n".join(prelude) + "\n"


def role_load_profile(path: Path, role: str) -> str:
    if not path.is_file():
        raise RunnerError(f"Missing role load guide: {path}")
    lines = path.read_text(encoding="utf-8").splitlines()
    shared: list[str] = []
    specific: list[str] = []
    section = ""
    for line in lines:
        if line.startswith("## "):
            section = line[3:].strip().lower()
            continue
        if section == "shared minimum for every role":
            if line.startswith("## "):
                continue
            shared.append(line)
        elif section == "role profiles":
            if line.startswith("### "):
                current_role = line[4:].strip().lower()
                if current_role == role:
                    specific.append(line)
                    section = f"role:{role}"
                continue
        elif section == f"role:{role}":
            if line.startswith("### "):
                break
            specific.append(line)
    if not specific:
        raise RunnerError(f"No load profile for role {role!r} in {path}")
    return "\n".join(shared + ["", *specific]).strip()


def invocation_command(
    runtime: dict[str, str],
    *,
    root: Path,
    code_dir: Path,
    omlx_url: str,
    omlx_api_key: str | None,
) -> tuple[list[str], dict[str, str]]:
    executable = shutil_which("codex")
    if not executable:
        raise RunnerError("Codex CLI was not found on PATH")
    # --approve-for-me already selects Codex's workspace-write sandbox. Passing
    # --sandbox alongside it is rejected as mutually exclusive by current CLI
    # versions.
    command = [executable, "exec", "--ephemeral", "--cd", str(root), "--approve-for-me"]
    if code_dir.is_dir() and code_dir != root:
        command += ["--add-dir", str(code_dir)]
    environment = dict(os.environ)
    if runtime["provider"] == "omlx":
        provider_config = (
            'model_providers.omlx={name="oMLX",base_url="'
            + omlx_url.rstrip("/")
            + '",wire_api="responses"'
            + (',env_key="OMLX_API_KEY"' if omlx_api_key else "")
            + "}"
        )
        command += [
            "--ignore-user-config",
            "--model", runtime["model"],
            "--config", 'model_provider="omlx"',
            "--config", provider_config,
        ]
        environment.pop("OPENAI_API_KEY", None)
        environment.pop("CODEX_OSS_BASE_URL", None)
        if omlx_api_key:
            environment["OMLX_API_KEY"] = omlx_api_key
    elif runtime.get("model"):
        command += ["--model", runtime["model"]]
    command += ["-"]
    return command, environment


class LeaseHeartbeat:
    def __init__(self, *, tools_dir: Path, root: Path, claim: dict[str, Any], stage: str,
                 agent_id: str, interval: int, process: subprocess.Popen[str],
                 scheduler: ScheduleClock, recorder: RunRecorder):
        self.tools_dir = tools_dir
        self.root = root
        self.claim = claim
        self.stage = stage
        self.agent_id = agent_id
        self.interval = interval
        self.process = process
        self.scheduler = scheduler
        self.recorder = recorder
        self.stop_event = threading.Event()
        self.error: str | None = None
        self.thread = threading.Thread(target=self._run, name="pf-lease-heartbeat", daemon=True)

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()
        if self.thread.is_alive():
            self.thread.join(timeout=10)

    def _run(self) -> None:
        next_renewal = time.monotonic() + self.interval
        while not self.stop_event.wait(min(self.interval, self.scheduler.interval, 5)):
            if self.process.poll() is not None:
                return
            now = time.monotonic()
            self.scheduler.active_tick(self.agent_id)
            if now < next_renewal:
                continue
            if self.stage == "review":
                args = ["renew", str(self.root), "--review-id", str(self.claim["review_id"]),
                        "--lease-id", str(self.claim["lease_id"]), "--agent-id", self.agent_id]
                tool = "pf-review"
            else:
                args = ["renew", str(self.root), "--item-id", str(self.claim["item_id"]),
                        "--lease-id", str(self.claim["lease_id"]), "--agent-id", self.agent_id]
                tool = "pf-lease"
            try:
                run_json(command_for(self.tools_dir, tool, args), cwd=self.root, timeout=180)
                next_renewal = time.monotonic() + self.interval
            except Exception as exc:  # noqa: BLE001 - any renewal failure must fence the child
                self.error = str(exc)
                self.recorder.emit(
                    f"{iso_timestamp()} | LEASE ERROR | {self.error}"
                )
                terminate_process_group(self.process)
                return


def timestamp() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def iso_timestamp() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def processing_record_path(root: Path) -> Path:
    return root / "processing_records" / f"{timestamp()}-{os.getpid()}-{uuid.uuid4().hex[:8]}.txt"


def recent_summary(agent_text: str, limit: int = 700) -> str:
    lines = [line.strip() for line in agent_text.splitlines() if line.strip()]
    if not lines:
        return "The agent exited without a final text summary."
    summary = " ".join(lines[-8:])
    return summary if len(summary) <= limit else summary[-limit:]


def terminal_model_error(agent_text: str, return_code: int) -> str | None:
    if return_code != 0:
        return f"agent CLI exited with status {return_code}"
    lowered = agent_text.lower()
    patterns = (
        "context_length_exceeded",
        "maximum context length",
        "context window is full",
        "token limit exceeded",
        "maximum output tokens",
        "rate_limit_exceeded",
        "out of tokens",
    )
    for marker in patterns:
        if marker in lowered:
            return f"agent reported a model/token limit ({marker})"
    return None


def terminate_process_group(process: subprocess.Popen[str]) -> None:
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()


def return_to_coordination_branch(root: Path, config: dict[str, Any]) -> None:
    branch = str(config.get("coordination_branch", "main"))
    current = subprocess.run(
        ["git", "branch", "--show-current"], cwd=root, text=True, capture_output=True, check=False
    )
    if current.returncode:
        raise RunnerError(current.stderr.strip() or "Unable to read the coordination checkout branch")
    if current.stdout.strip() == branch:
        return
    status = subprocess.run(["git", "status", "--porcelain"], cwd=root, text=True, capture_output=True, check=False)
    if status.returncode or status.stdout.strip():
        raise RunnerError(
            "Agent left uncommitted coordination-repository changes; inspect the work branch before another operation"
        )
    switched = subprocess.run(["git", "switch", branch], cwd=root, text=True, capture_output=True, check=False)
    if switched.returncode:
        raise RunnerError(switched.stderr.strip() or f"Unable to return to coordination branch {branch}")


def verify_submission(
    *, root: Path, config: dict[str, Any], claim: dict[str, Any], stage: str, agent_id: str,
) -> str:
    """Require evidence published by the protocol, not a successful CLI exit."""

    def git_output(*arguments: str) -> str:
        result = subprocess.run(
            ["git", *arguments], cwd=root, text=True, capture_output=True, timeout=180,
        )
        if result.returncode:
            raise RunnerError(
                "Cannot verify published submission: " + (result.stderr.strip() or result.stdout.strip())
            )
        return result.stdout

    remote = str(config.get("remote", "origin"))
    branch = str(config.get("coordination_branch", "main"))
    remote_ref = f"refs/remotes/{remote}/{branch}"
    git_output("fetch", "--no-tags", remote, f"refs/heads/{branch}:{remote_ref}")
    revision = git_output("rev-parse", remote_ref).strip()
    paths = git_output("ls-tree", "-r", "--name-only", "-z", revision, "--", "reviews").split("\0")

    def record(path: str) -> dict[str, Any]:
        try:
            value = json.loads(git_output("show", f"{revision}:{path}"))
        except json.JSONDecodeError as exc:
            raise RunnerError(f"Invalid published submission record: {path}") from exc
        if not isinstance(value, dict):
            raise RunnerError(f"Invalid published submission record: {path}")
        return value

    for path in paths:
        parts = Path(path).parts
        if len(parts) != 3 or parts[:2] not in {
            ("reviews", "pending"), ("reviews", "mandatory"), ("reviews", "resolved"),
        } or not path.endswith(".json"):
            continue
        review = record(path)
        if stage == "producer":
            if (
                review.get("item_id") == claim["item_id"]
                and review.get("producer_lease_id") == claim["lease_id"]
                and review.get("producer_agent_id") == agent_id
                and review.get("coordination_candidate_commit")
            ):
                return str(review["review_id"])
        elif (
            review.get("review_id") == claim["review_id"]
            and review.get("reviewer_agent_id") == agent_id
            and review.get("review_lease_generation") == claim["generation"]
            and review.get("status") in {"reviewed", "processed", "failed"}
        ):
            report_path = f"reviews/reports/{claim['review_id']}/report.json"
            if review.get("review_report_json_path") != report_path or report_path not in paths:
                continue
            report = record(report_path)
            if (
                report.get("review_id") == claim["review_id"]
                and report.get("reviewer_agent_id") == agent_id
                and report.get("verdict") in {"approve", "reject", "needs-human"}
            ):
                return str(review["review_id"])
    raise RunnerError(
        "Agent exited without a published "
        + ("producer submission for this lease" if stage == "producer" else "review report for this claim")
        + "; work is incomplete."
    )


def execute_agent(
    *, args: argparse.Namespace, root: Path, tools_dir: Path, code_dir: Path,
    candidate: dict[str, Any], runtime: dict[str, str], agent_id: str,
    config: dict[str, Any], recorder: RunRecorder, scheduler: ScheduleClock,
) -> int:
    stage = str(candidate["stage"])
    role = "review" if stage == "review" else role_for(candidate)
    kind = str(candidate.get("kind") or stage)
    item_id = str(candidate.get("item_id") or candidate.get("review_id") or "unknown")
    started_at = iso_timestamp()
    started_mono = time.monotonic()
    recorder.emit("")
    recorder.emit("=" * 78)
    recorder.emit(
        f"{started_at} | STEP START | {kind} {item_id} | role={role} | "
        f"provider={runtime['provider']} model={runtime['model'] or '(Codex CLI default)'}"
    )
    claim: dict[str, Any] | None = None
    heartbeat: LeaseHeartbeat | None = None
    process: subprocess.Popen[str] | None = None
    code = 1
    skipped = False
    failure_reason: str | None = None
    agent_text = ""
    agent_output_chunks: list[str] = []
    try:
        claim = claim_candidate(candidate, tools_dir=tools_dir, root=root, agent_id=agent_id, runtime=runtime)
        item_id = str(claim.get("item_id") or claim.get("review_id") or item_id)
        role = "review" if stage == "review" else role_for(claim)
        prompt = make_prompt(root, tools_dir, claim, stage, role)
        command, environment = invocation_command(
            runtime,
            root=root,
            code_dir=code_dir,
            omlx_url=args.omlx_url,
            omlx_api_key=args.omlx_api_key,
        )
        ttl = int(config.get("lock_ttl_seconds", 21600))
        max_runtime = args.max_runtime_seconds or (ttl - 60)
        heartbeat_interval = max(30, min(1800, ttl // 3))
        recorder.emit(
            f"{iso_timestamp()} | CLAIMED | {kind} {item_id} | "
            f"agent={agent_id} lease={claim.get('lease_id')}"
        )
        recorder.emit(f"{iso_timestamp()} | COMMAND | {' '.join(command[:-1])} <prompt on stdin>")
        process = subprocess.Popen(
            command,
            cwd=root,
            env=environment,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            start_new_session=True,
        )
        heartbeat = LeaseHeartbeat(
            tools_dir=tools_dir, root=root, claim=claim, stage=stage,
            agent_id=agent_id, interval=heartbeat_interval, process=process,
            scheduler=scheduler, recorder=recorder,
        )
        heartbeat.start()
        output_queue: queue.Queue[str | None] = queue.Queue()

        def stream_reader() -> None:
            assert process.stdout is not None
            for output_line in process.stdout:
                output_queue.put(output_line)
            output_queue.put(None)

        reader = threading.Thread(target=stream_reader, name="pf-agent-output", daemon=True)
        reader.start()
        try:
            assert process.stdin is not None
            process.stdin.write(prompt)
            process.stdin.close()
        except (BrokenPipeError, OSError) as exc:
            recorder.emit(f"{iso_timestamp()} | AGENT INPUT ERROR | {exc}")
        deadline = time.monotonic() + max_runtime
        stream_closed = False
        timed_out = False
        while not stream_closed or process.poll() is None:
            if time.monotonic() >= deadline and process.poll() is None:
                timed_out = True
                terminate_process_group(process)
            try:
                output_line = output_queue.get(timeout=0.5)
            except queue.Empty:
                continue
            if output_line is None:
                stream_closed = True
            else:
                agent_output_chunks.append(output_line)
                recorder.agent_output(output_line)
        reader.join(timeout=2)
        if heartbeat.error:
            failure_reason = f"lease renewal failed: {heartbeat.error}"
            code = process.returncode or 1
        elif timed_out:
            failure_reason = f"agent exceeded the {max_runtime}-second hard runtime limit"
            code = process.returncode or 124
        else:
            code = int(process.returncode or 0)
            agent_text = "".join(agent_output_chunks)
            failure_reason = terminal_model_error(agent_text, code)
            if failure_reason:
                code = code or 1
        if not agent_text:
            agent_text = "".join(agent_output_chunks)
        if code == 0:
            try:
                review_id = verify_submission(
                    root=root, config=config, claim=claim, stage=stage, agent_id=agent_id,
                )
                recorder.emit(f"{iso_timestamp()} | SUBMISSION VERIFIED | review={review_id}")
            except (RunnerError, OSError, subprocess.TimeoutExpired) as exc:
                failure_reason = str(exc)
                code = 1
        summary = recent_summary(agent_text)
        if code == 0:
            accomplishment = {
                "architecture": "architecture-planning step completed",
                "decomposition": "feature-decomposition step completed",
                "coding": "implementation step completed; independent review determines final status",
                "refactor": "revision implementation step completed; independent review determines final status",
                "review": "independent review step completed; approval policy determines final status",
            }.get(role, f"{kind} processing completed")
            recorder.emit(
                f"\n✅ SUCCESS | {accomplishment.capitalize()} ({item_id}).\n"
                f"Summary: {summary}", color="32"
            )
        else:
            recorder.emit(
                f"\n❌ FAILED | {kind} {item_id} ({role}); {failure_reason or 'agent failed'}.\n"
                f"Last output: {summary}", color="31"
            )
            if claim and stage != "review":
                fail_args = [str(root), "--item-id", str(claim.get("item_id")),
                             "--lease-id", str(claim.get("lease_id")), "--agent-id", agent_id,
                             "--summary", failure_reason or f"Agent runner exited with code {code}"]
                try:
                    run_json(command_for(tools_dir, "pf-fail", fail_args), cwd=root, timeout=180)
                    recorder.emit(f"{iso_timestamp()} | FAILURE RECORDED | {item_id}")
                except Exception as exc:  # already submitted, fenced, or explicitly failed
                    recorder.emit(f"{iso_timestamp()} | FAILURE RECORD ERROR | {exc}")
    except Exception as exc:
        failure_reason = str(exc)
        if claim is None and (
            "PF_CLAIM_CONFLICT" in failure_reason
            or "No review is available to claim" in failure_reason
        ):
            skipped = True
            code = 0
            recorder.emit(
                f"{iso_timestamp()} | TRIGGER SKIPPED | Another worker already claimed "
                f"{kind} {item_id}; this is a normal distributed-work race."
            )
        else:
            recorder.emit(f"{iso_timestamp()} | RUNNER ERROR | {failure_reason}", color="31")
            code = 1
    finally:
        if process and process.poll() is None:
            terminate_process_group(process)
        if heartbeat:
            heartbeat.stop()
        ended_at = iso_timestamp()
        elapsed = time.monotonic() - started_mono
        recorder.emit(
            f"{ended_at} | STEP END | {kind} {item_id} | "
            f"result={'skipped' if skipped else ('success' if code == 0 else 'failed')} | "
            f"duration={elapsed:.1f}s"
        )
    return code


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = args.working_dir.resolve()
    stop_file = root / args.stop_file
    processing_file = processing_record_path(root)
    recorder = RunRecorder(processing_file)
    scheduler = ScheduleClock(args.interval_seconds, recorder)
    operations = 0
    failures = 0
    recorder.emit(f"Prompt Factory agent loop started at {iso_timestamp()}.")
    recorder.emit(
        f"Description: deterministic selection and claim, one fresh {args.backend} agent session "
        f"at a time; next trigger interval is {args.interval_seconds} seconds."
    )
    recorder.emit(f"Working directory: {root}")
    recorder.emit(f"Forensic record: {processing_file}")
    recorder.emit(
        "A busy five-minute trigger is skipped without failing; distributed workers "
        "coordinate individual work through Prompt Factory leases."
    )
    try:
        config, tools_dir, fallback_code_dir = load_workspace_config(root)
        ttl = int(config.get("lock_ttl_seconds", 21600))
        if ttl <= 60:
            raise RunnerError("Automated loops require a lease longer than 60 seconds to enforce a safe runtime limit")
        if args.max_runtime_seconds and args.max_runtime_seconds > ttl - 60:
            raise RunnerError(
                f"--max-runtime-seconds must be at most {ttl - 60}, leaving a one-minute lease safety margin"
            )
        preferences = load_preferences()
        minimum_review_tier = str(config.get("review_policy", {}).get("minimum_capability_tier", "high"))
        overrides = model_overrides(args.model_for)
        available_omlx = omlx_models(args.omlx_url, args.omlx_api_key)
        code_dir = get_code_dir(tools_dir, root, fallback_code_dir)

        if args.backend == "omlx" and not available_omlx:
            raise RunnerError(
                f"oMLX is not responding at {args.omlx_url}; start it and check GET "
                f"{args.omlx_url.rstrip('/')}/models"
            )
        if args.backend == "codex" and not shutil_which("codex"):
            raise RunnerError("Codex CLI was not found on PATH")

        while args.iterations is None or operations < args.iterations:
            if not scheduler.wait_until_tick(stop_file):
                recorder.emit(f"{iso_timestamp()} | STOP | Stop marker found: {stop_file}")
                break
            recorder.emit(f"{iso_timestamp()} | SCHEDULE | Attempting to trigger the next agent.")
            scheduler.attempted()
            candidate = select_candidate(args, tools_dir, root)
            if candidate is None:
                recorder.emit(
                    f"{iso_timestamp()} | IDLE | No eligible operation; keeping the loop alive "
                    f"until the next {args.interval_seconds}-second trigger."
                )
                continue
            role = "review" if candidate["stage"] == "review" else role_for(candidate)
            runtime = choose_runtime(
                role,
                backend=args.backend,
                global_model=args.model,
                role_models=overrides,
                available_omlx=available_omlx,
                preferences=preferences,
                minimum_review_tier=minimum_review_tier,
            )
            agent_id = f"{args.agent_id_prefix}-{uuid.uuid4()}"
            recorder.emit(
                f"{iso_timestamp()} | LAUNCH | operation={operations + 1}"
                f"{('/' + str(args.iterations)) if args.iterations is not None else ''} "
                f"role={role} provider={runtime['provider']} model={runtime['model'] or '(Codex CLI default)'}"
            )
            result = execute_agent(
                args=args, root=root, tools_dir=tools_dir, code_dir=code_dir,
                candidate=candidate, runtime=runtime, agent_id=agent_id,
                config=config, recorder=recorder, scheduler=scheduler,
            )
            operations += 1
            try:
                return_to_coordination_branch(root, config)
            except RunnerError as exc:
                recorder.emit(f"{iso_timestamp()} | CHECKOUT ERROR | {exc}", color="31")
                failures += 1
                break
            if result != 0:
                failures += 1
                recorder.emit(
                    f"{iso_timestamp()} | HALT | Agent error or token/runtime limit detected; "
                    "the loop will not launch another agent."
                )
                break
        else:
            recorder.emit(f"{iso_timestamp()} | STOP | Operation cap reached ({args.iterations}).")
    except KeyboardInterrupt:
        recorder.emit(f"{iso_timestamp()} | STOP | Interrupted by user; active child was terminated.")
        failures += 1
    except (RunnerError, OSError, json.JSONDecodeError, subprocess.TimeoutExpired) as exc:
        recorder.emit(f"{iso_timestamp()} | FATAL | {exc}", color="31")
        failures += 1
    finally:
        recorder.emit(
            f"{iso_timestamp()} | EXIT | operations={operations} failures={failures} "
            f"record={processing_file}"
        )
        recorder.close()
    return 1 if failures else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RunnerError, OSError, json.JSONDecodeError, subprocess.TimeoutExpired) as exc:
        print(f"runner error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
