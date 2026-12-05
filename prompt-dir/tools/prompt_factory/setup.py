"""Interactive bootstrap for a new Prompt Factory project workspace."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

from .code_repository import (
    bind_repository,
    register_repository,
    validate_repository_locator,
)
from .errors import GitOperationError, ValidationError
from .gitops import git
from .prompts import ingest_file
from .util import read_json
from .workspace import initialize_workspace


Input = Callable[[str], str]
Output = Callable[[str], None]


def _ask(label: str, default: str | None, input_fn: Input, output_fn: Output) -> str:
    suffix = f" [{default}]" if default else ""
    while True:
        value = input_fn(f"{label}{suffix}: ").strip()
        if value:
            return value
        if default is not None:
            return default
        output_fn("A value is required.")


def _confirm(label: str, input_fn: Input, output_fn: Output, *, default: bool = False) -> bool:
    suffix = "Y/n" if default else "y/N"
    while True:
        answer = input_fn(f"{label} [{suffix}]: ").strip().lower()
        if not answer:
            return default
        if answer in {"y", "yes"}:
            return True
        if answer in {"n", "no"}:
            return False
        output_fn("Please answer yes or no.")


def _path_value(raw: str) -> Path:
    return Path(raw).expanduser().resolve()


def _checked_git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["git", *args], cwd=root, text=True, capture_output=True, check=False
    )
    if result.returncode:
        detail = result.stderr.strip() or result.stdout.strip()
        raise GitOperationError(f"git {' '.join(args)} failed: {detail}")
    return result


def _remote_url(root: Path, name: str) -> str | None:
    result = subprocess.run(
        ["git", "remote", "get-url", name],
        cwd=root,
        text=True,
        capture_output=True,
        check=False,
    )
    return result.stdout.strip() if result.returncode == 0 else None


def _add_or_check_remote(root: Path, name: str, url: str) -> None:
    current = _remote_url(root, name)
    if current and current != url:
        raise ValidationError(
            f"Remote {name!r} already points elsewhere in {root}; setup will not replace it."
        )
    if not current:
        _checked_git(root, "remote", "add", name, url)


def _check_existing_workspace(
    root: Path, code_dir: Path, coordination_url: str
) -> tuple[str, str]:
    coordination_branch = "main"
    coordination_remote = "origin"
    if not root.exists():
        return coordination_branch, coordination_remote
    if (root / ".prompt-factory.json").is_file():
        config = read_json(root / ".prompt-factory.json")
        coordination_branch = str(config.get("coordination_branch", "main"))
        coordination_remote = str(config.get("remote", "origin"))
        status = git(root, "status", "--porcelain").stdout.strip()
        if status:
            raise ValidationError(
                f"Existing Prompt Factory workspace has uncommitted changes: {root}. "
                "Commit or inspect them before running setup."
            )
        local_config = read_json(root / ".prompt-factory.local.json")
        configured_code = local_config.get("code_dir")
        if configured_code:
            existing_code_dir = Path(str(configured_code))
            if not existing_code_dir.is_absolute():
                existing_code_dir = root / existing_code_dir
            if existing_code_dir.resolve() != code_dir:
                raise ValidationError(
                    "This workspace is already bound to a different product checkout; "
                    "setup will not replace that binding."
                )
        current_branch = git(root, "branch", "--show-current").stdout.strip()
        if current_branch != coordination_branch:
            raise ValidationError(
                f"Check out the coordination branch {coordination_branch!r} before running setup."
            )
    else:
        entries = list(root.iterdir())
        if entries:
            if not (root / ".git").exists() or git(root, "status", "--porcelain").stdout.strip():
                raise ValidationError(
                    f"Working directory is not empty and is not a clean Git repository: {root}"
                )
        if (root / ".git").exists():
            current_branch = git(root, "branch", "--show-current").stdout.strip()
            if current_branch:
                coordination_branch = current_branch

    if (root / ".git").exists():
        current_coordination_remote = _remote_url(root, coordination_remote)
        if current_coordination_remote and current_coordination_remote != coordination_url:
            raise ValidationError(
                f"Remote {coordination_remote!r} already points elsewhere in {root}; "
                "setup will not replace it."
            )
    return coordination_branch, coordination_remote


def _check_product_checkout(code_dir: Path, clone_product: bool, code_url: str) -> None:
    if code_dir.exists() and not code_dir.is_dir():
        raise ValidationError(f"Product-code path is not a directory: {code_dir}")
    if clone_product:
        if code_dir.exists() and any(code_dir.iterdir()):
            raise ValidationError(f"Clone target already exists and is not empty: {code_dir}")
        return
    if not (code_dir / ".git").exists():
        raise ValidationError(f"Existing product checkout is not a Git repository: {code_dir}")
    remotes = git(code_dir, "remote").stdout.splitlines()
    urls = {_remote_url(code_dir, remote) for remote in remotes}
    urls.discard(None)
    if urls and code_url not in urls:
        raise ValidationError(
            "Product repository locator does not match any remote on the selected checkout."
        )


def _has_omlx_model(base_url: str, expected_suffix: str, timeout: float = 3.0) -> bool:
    try:
        request = urllib.request.Request(f"{base_url.rstrip('/')}/models")
        with urllib.request.urlopen(request, timeout=timeout) as response:
            import json

            payload = json.loads(response.read().decode("utf-8"))
    except (OSError, urllib.error.URLError, TimeoutError, ValueError):
        return False
    return any(
        str(row.get("id", "")).casefold().endswith(expected_suffix.casefold())
        for row in payload.get("data", [])
        if isinstance(row, dict)
    )


def _source_root() -> Path:
    return Path(__file__).resolve().parents[2]


def setup_workspace(
    *, input_fn: Input | None = None, output_fn: Output | None = None
) -> dict[str, object]:
    """Ask for setup values, preview the actions, then initialize a workspace."""

    ask_input = input_fn or input
    output = output_fn or print
    output("Prompt Factory setup")
    output("This creates a coordination workspace, links a separate product Git checkout, and ingests a level-1 prompt.")
    output("It will not create remote hosting repositories or change product-code history.")

    working_dir = _path_value(
        _ask("Coordination working-directory path", "~/work/prompt-factory-work", ask_input, output)
    )
    coordination_url = _ask(
        "Existing coordination-repository remote URL (create an empty remote first)",
        None,
        ask_input,
        output,
    )
    validate_repository_locator(coordination_url)

    while True:
        output("Product-code checkout:")
        output("  1) Clone an existing product repository")
        output("  2) Use an existing local Git checkout")
        mode = _ask("Choose 1 or 2", "1", ask_input, output)
        if mode in {"1", "2"}:
            break
        output("Choose 1 or 2.")

    if mode == "1":
        code_url = _ask("Product repository clone URL", None, ask_input, output)
        code_dir = _path_value(
            _ask("Local clone path", str(working_dir / "code"), ask_input, output)
        )
        clone_product = True
    else:
        code_dir = _path_value(_ask("Existing product Git checkout path", None, ask_input, output))
        code_url = _ask("Credential-free product repository locator/clone URL", None, ask_input, output)
        clone_product = False

    default_branch = _ask("Product repository default branch", "main", ask_input, output)
    prompt_file = _path_value(_ask("Application description Markdown file", None, ask_input, output))
    if not prompt_file.is_file():
        raise ValidationError(f"Application description file does not exist: {prompt_file}")
    validate_repository_locator(code_url)
    branch_check = subprocess.run(
        ["git", "check-ref-format", "--branch", default_branch],
        text=True,
        capture_output=True,
        check=False,
    )
    if branch_check.returncode:
        raise ValidationError(f"Invalid product default branch name: {default_branch!r}")
    if code_dir == working_dir:
        raise ValidationError("Product-code checkout must be separate from the coordination repository")
    try:
        working_dir.relative_to(code_dir)
    except ValueError:
        pass
    else:
        raise ValidationError("Product-code checkout cannot be an ancestor of the coordination workspace")
    try:
        code_dir.relative_to(working_dir / "prompt-dir")
    except ValueError:
        pass
    else:
        raise ValidationError("Product-code checkout cannot be inside prompt-dir")
    coordination_branch, coordination_remote = _check_existing_workspace(
        working_dir, code_dir, coordination_url
    )
    _check_product_checkout(code_dir, clone_product, code_url)

    output("")
    output("Setup plan:")
    output(f"  Coordination checkout: {working_dir}")
    output(f"  Coordination branch:   {coordination_branch}")
    output(f"  Coordination remote:   configured as {coordination_remote}")
    output(f"  Product checkout:      {'clone into' if clone_product else 'bind'} {code_dir}")
    output(f"  Product default branch: {default_branch}")
    output(f"  Level-1 prompt:        {prompt_file}")
    if not _confirm("Proceed with these local setup actions?", ask_input, output):
        output("Setup cancelled; no changes made.")
        return {"cancelled": True}

    if clone_product:
        code_dir.parent.mkdir(parents=True, exist_ok=True)
        _checked_git(code_dir.parent, "clone", "--", code_url, str(code_dir))

    workspace = initialize_workspace(
        working_dir,
        code_dir=code_dir,
        coordination_branch=coordination_branch,
        remote=coordination_remote,
    )
    register_repository(
        workspace,
        repository_id="primary",
        clone_url=code_url,
        default_branch=default_branch,
        code_directory="code",
    )
    bind_repository(workspace, repository_id="primary", path=code_dir)
    prompt_record = ingest_file(workspace, prompt_file, prompt_type="level-1")
    _add_or_check_remote(working_dir, coordination_remote, coordination_url)

    pushed = False
    if _confirm("Commit and push the initialized coordination workspace?", ask_input, output):
        _checked_git(working_dir, "add", "-A")
        staged = subprocess.run(
            ["git", "diff", "--cached", "--quiet"],
            cwd=working_dir,
            check=False,
        )
        if staged.returncode == 1:
            _checked_git(working_dir, "commit", "-m", "Initialize Prompt Factory project workspace")
        elif staged.returncode != 0:
            raise GitOperationError("Unable to inspect staged coordination changes")
        branch = git(working_dir, "branch", "--show-current").stdout.strip()
        _checked_git(working_dir, "push", "--set-upstream", coordination_remote, branch)
        pushed = True
    else:
        output("Workspace is initialized locally. Distributed runners require committing and pushing it first.")

    runner_path = _source_root() / "loops" / "run_agents.py"
    started = False
    if pushed and runner_path.is_file() and _confirm(
        "Start the continuous agent loop now?", ask_input, output
    ):
        if not shutil.which("codex"):
            output("Codex CLI is not on PATH; start it after installing/authenticating Codex.")
        else:
            base_url = os.environ.get("OMLX_BASE_URL", "http://127.0.0.1:8000/v1")
            login = subprocess.run(
                ["codex", "login", "status"], text=True, capture_output=True, check=False
            )
            if login.returncode:
                output("Codex CLI is not authenticated; run `codex login` before starting the loop.")
            elif not _has_omlx_model(base_url, "Mistral-Small-24B-Instruct-2501-4bit"):
                output(
                    "The configured local oMLX Mistral model is not available. "
                    "Start/configure oMLX, then run the loop manually."
                )
            else:
                output("Starting continuous processing. Use loops/kill_agents.sh to stop gracefully.")
                result = subprocess.run(
                    [sys.executable, str(runner_path), str(working_dir)], check=False
                )
                started = result.returncode == 0
                if result.returncode:
                    output(f"Agent loop exited with status {result.returncode}.")
    elif not runner_path.is_file():
        output(f"Runner script not found at {runner_path}; launch it from the Prompt Factory checkout.")

    return {
        "working_dir": str(working_dir),
        "prompt_dir": str(workspace.prompt_dir),
        "code_dir": str(code_dir),
        "prompt_id": prompt_record.get("prompt_id"),
        "coordination_remote_configured": True,
        "committed_and_pushed": pushed,
        "loop_started": started,
    }
