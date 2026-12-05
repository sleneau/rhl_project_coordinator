"""Conservative Git operations used by the coordination protocol."""

from __future__ import annotations

import os
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Mapping

from .errors import DirtyWorktreeError, GitOperationError


def git(
    repository: Path,
    *arguments: str,
    check: bool = True,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    command = ["git", "-C", os.fspath(repository), *arguments]
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    result = subprocess.run(
        command,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
        env=merged_env,
    )
    if check and result.returncode:
        detail = result.stderr.strip() or result.stdout.strip()
        raise GitOperationError(f"Git command failed ({' '.join(command)}): {detail}")
    return result


def commit_environment(agent_id: str) -> dict[str, str]:
    short = agent_id[:12]
    return {
        "GIT_AUTHOR_NAME": f"Prompt Factory Agent {short}",
        "GIT_AUTHOR_EMAIL": "prompt-factory@localhost",
        "GIT_COMMITTER_NAME": f"Prompt Factory Agent {short}",
        "GIT_COMMITTER_EMAIL": "prompt-factory@localhost",
    }


def require_clean(repository: Path) -> None:
    status = git(repository, "status", "--porcelain").stdout.strip()
    if status:
        raise DirtyWorktreeError(
            "The coordination worktree must be clean before claiming work; "
            f"uncommitted paths:\n{status}"
        )


def current_branch(repository: Path) -> str:
    return git(repository, "branch", "--show-current").stdout.strip()


def fetch(repository: Path, remote: str, branch: str) -> None:
    git(repository, "fetch", "--prune", remote, branch)


def remote_ref(remote: str, branch: str) -> str:
    return f"refs/remotes/{remote}/{branch}"


@contextmanager
def temporary_worktree(repository: Path, start_point: str) -> Iterator[Path]:
    with tempfile.TemporaryDirectory(prefix="prompt-factory-") as directory:
        path = Path(directory) / "tree"
        git(repository, "worktree", "add", "--detach", os.fspath(path), start_point)
        try:
            yield path
        finally:
            git(repository, "worktree", "remove", "--force", os.fspath(path), check=False)
            git(repository, "worktree", "prune", check=False)


def commit_all(repository: Path, message: str, agent_id: str) -> str:
    git(repository, "add", "--all")
    staged = git(repository, "diff", "--cached", "--quiet", check=False)
    if staged.returncode == 0:
        return git(repository, "rev-parse", "HEAD").stdout.strip()
    if staged.returncode != 1:
        raise GitOperationError(staged.stderr.strip() or "Unable to inspect staged changes")
    git(repository, "commit", "-m", message, env=commit_environment(agent_id))
    return git(repository, "rev-parse", "HEAD").stdout.strip()


def push_state(
    repository: Path,
    *,
    remote: str,
    commit: str,
    branch: str,
    work_branch: str | None = None,
) -> subprocess.CompletedProcess[str]:
    arguments = ["push"]
    if work_branch:
        arguments.append("--atomic")
    arguments.extend([remote, f"{commit}:refs/heads/{branch}"])
    if work_branch:
        arguments.append(f"{commit}:refs/heads/{work_branch}")
    return git(repository, *arguments, check=False)

