"""Git-backed claims, renewable leases, fencing, and finalization."""

from __future__ import annotations

import json
import re
import shlex
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable, Iterable

from .errors import (
    ClaimConflictError,
    GitOperationError,
    LeaseExpiredError,
    LeaseMismatchError,
    MergeConflictError,
    NoWorkError,
    ReviewPolicyError,
    ValidationError,
)
from .environment import capture_environment
from .events import append_event
from .gitops import (
    commit_all,
    current_branch,
    fetch,
    git,
    push_state,
    remote_ref,
    require_clean,
    temporary_worktree,
)
from .selector import Selection, select_next
from .util import format_time, parse_time, read_json, utc_now, write_json
from .workspace import Workspace


def _branch_component(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip(".-")
    return (value or "item")[:48]


def _find_prompt_ledger(workspace: Workspace, prompt_id: str) -> Path:
    matches: list[Path] = []
    for path in sorted((workspace.prompt_dir / "ledger").glob("*.json")):
        if read_json(path).get("prompt_id") == prompt_id:
            matches.append(path)
    if len(matches) != 1:
        raise ValidationError(
            f"Expected exactly one prompt ledger for {prompt_id}; found {len(matches)}"
        )
    return matches[0]


def _set_prompt_status(workspace: Workspace, prompt_id: str, status: str) -> None:
    path = _find_prompt_ledger(workspace, prompt_id)
    raw = read_json(path)
    raw["status"] = status
    write_json(path, raw)


def _lock_path_for(workspace: Workspace, selection: Selection) -> Path:
    assert selection.item_id is not None
    if selection.kind == "task":
        return workspace.task_lock_path(selection.item_id)
    if selection.kind == "prompt":
        return workspace.prompt_lock_path(selection.item_id)
    return workspace.generic_lock_path(selection.item_id)


def _render_repo_status(workspace: Workspace) -> None:
    locks: dict[str, dict[str, object]] = {}
    directories = [
        workspace.root / "processing",
        workspace.prompt_dir / "processing",
        workspace.root / "reviews" / "processing",
    ]
    for directory in directories:
        if not directory.exists():
            continue
        for path in sorted(directory.glob("*.json")):
            lock = read_json(path)
            record_id = str(lock.get("review_id") or lock.get("item_id", path.stem))
            locks[record_id] = lock
    lines = [
        "# Repository Status",
        "",
        f"Coordination branch: `{workspace.coordination_branch}`",
        "",
        "## Active work branches",
        "",
    ]
    if not locks:
        lines.append("None.")
    else:
        for item_id, lock in sorted(locks.items()):
            lines.append(
                f"- `{lock.get('work_branch') or lock.get('review_branch', 'unknown')}` — `{item_id}` — "
                f"lease generation {lock.get('generation', 'unknown')} — "
                f"expires `{lock.get('expires_at', 'unknown')}`"
            )
    lines.append("")
    from .util import atomic_write_text

    atomic_write_text(workspace.prompt_dir / "repo-status.md", "\n".join(lines))


def _validate_lease(
    workspace: Workspace,
    *,
    item_id: str,
    lease_id: str,
    agent_id: str,
    now: datetime,
    work_branch: str | None = None,
) -> tuple[Path, dict[str, object]]:
    path = workspace.find_lock(item_id)
    if path is None:
        raise LeaseMismatchError(f"No active lease exists for {item_id}")
    lock = read_json(path)
    if lock.get("lease_id") != lease_id:
        raise LeaseMismatchError(
            f"Lease {lease_id} has been fenced off for {item_id}; "
            f"the active lease is {lock.get('lease_id')}"
        )
    if lock.get("agent_id") != agent_id:
        raise LeaseMismatchError(f"Lease {lease_id} belongs to a different agent")
    if work_branch is not None and lock.get("work_branch") != work_branch:
        raise LeaseMismatchError(
            f"Lease {lease_id} is bound to {lock.get('work_branch')}, not {work_branch}"
        )
    expires_at = parse_time(str(lock["expires_at"]))
    if now >= expires_at:
        raise LeaseExpiredError(
            f"Lease {lease_id} expired at {format_time(expires_at)} and is permanently fenced"
        )
    return path, lock


def _set_selection_status(workspace: Workspace, selection: Selection, status: str) -> None:
    assert selection.item_id is not None
    if selection.kind == "task":
        workspace.set_task_status(selection.item_id, status)
    elif selection.kind == "prompt":
        _set_prompt_status(workspace, selection.item_id, status)


class Coordinator:
    def __init__(self, workspace: Workspace, *, clock: Callable[[], datetime] = utc_now):
        self.workspace = workspace
        self.clock = clock

    def _now(self, supplied: datetime | None) -> datetime:
        return supplied if supplied is not None else self.clock()

    def _fetch_main(self) -> None:
        fetch(
            self.workspace.root,
            self.workspace.remote,
            self.workspace.coordination_branch,
        )

    def select(
        self,
        *,
        now: datetime | None = None,
        return_only_failed: bool = False,
        remote_state: bool = False,
    ) -> Selection:
        selected_at = self._now(now)
        if not remote_state:
            return select_next(
                self.workspace,
                now=selected_at,
                return_only_failed=return_only_failed,
            )
        self._fetch_main()
        start = remote_ref(self.workspace.remote, self.workspace.coordination_branch)
        with temporary_worktree(self.workspace.root, start) as tree:
            return select_next(
                Workspace(tree),
                now=selected_at,
                return_only_failed=return_only_failed,
            )

    def claim(
        self,
        *,
        agent_id: str,
        provider: str | None = None,
        model: str | None = None,
        capability_tier: str | None = None,
        item_id: str | None = None,
        return_only_failed: bool = False,
        checkout: bool = True,
        now: datetime | None = None,
        retries: int = 5,
    ) -> dict[str, object]:
        require_clean(self.workspace.root)
        if checkout and current_branch(self.workspace.root) != self.workspace.coordination_branch:
            raise ValidationError(
                f"Claim must start on {self.workspace.coordination_branch}; "
                f"current branch is {current_branch(self.workspace.root)}"
            )
        last_error = ""
        for _ in range(retries):
            claimed_at = self._now(now)
            self._fetch_main()
            start = remote_ref(self.workspace.remote, self.workspace.coordination_branch)
            with temporary_worktree(self.workspace.root, start) as tree:
                workspace = Workspace(tree)
                selection = select_next(
                    workspace,
                    now=claimed_at,
                    return_only_failed=return_only_failed,
                )
                if selection.result != "work":
                    raise NoWorkError(json.dumps(selection.as_dict(), sort_keys=True))
                if selection.kind == "recovery":
                    raise ValidationError(
                        "Repository recovery must be resolved before a new lease can be claimed"
                    )
                if item_id is not None and selection.item_id != item_id:
                    raise ClaimConflictError(
                        f"Requested item {item_id} is not the next eligible item; "
                        f"next is {selection.item_id}"
                    )
                assert selection.item_id is not None
                lease_id = str(uuid.uuid4())
                previous: dict[str, object] | None = None
                existing_lock = workspace.find_lock(selection.item_id)
                generation = 1
                if existing_lock is not None:
                    previous = read_json(existing_lock)
                    previous_expiry = parse_time(str(previous["expires_at"]))
                    if claimed_at < previous_expiry:
                        raise ClaimConflictError(
                            f"Item {selection.item_id} is leased until "
                            f"{format_time(previous_expiry)}"
                        )
                    generation = int(previous.get("generation", 0)) + 1
                    history = (
                        workspace.root
                        / "lock-history"
                        / selection.item_id
                        / f"{int(previous.get('generation', 0)):06d}.json"
                    )
                    write_json(history, previous)

                work_branch = (
                    f"work/{_branch_component(selection.kind or 'item')}-"
                    f"{_branch_component(selection.item_id)}/"
                    f"{_branch_component(agent_id)}-{lease_id[:8]}"
                )
                expires_at = claimed_at + timedelta(seconds=workspace.lock_ttl_seconds)
                lock = {
                    "schema_version": 1,
                    "item_id": selection.item_id,
                    "item_type": selection.kind,
                    "target_path": selection.path,
                    "role_path": selection.role_path,
                    "agent_id": agent_id,
                    "lease_id": lease_id,
                    "generation": generation,
                    "work_branch": work_branch,
                    "base_commit": git(tree, "rev-parse", "HEAD").stdout.strip(),
                    "claimed_at": format_time(claimed_at),
                    "renewed_at": format_time(claimed_at),
                    "renewal_count": 0,
                    "expires_at": format_time(expires_at),
                }
                environment_id, _ = capture_environment(
                    workspace,
                    phase="producer-claim",
                    captured_at=claimed_at,
                    coordination_commit=lock["base_commit"],
                    local_config_path=self.workspace.local_config_path,
                )
                lock["environment_snapshot_id"] = environment_id
                lock["producer_runtime"] = {
                    "provider": provider,
                    "model": model,
                    "capability_tier": capability_tier,
                }
                lock_path = _lock_path_for(workspace, selection)
                write_json(lock_path, lock)
                _set_selection_status(workspace, selection, "processing")
                workspace.create_agent_record(
                    agent_id,
                    selection.role_path or "unknown",
                    selection.item_id,
                    claimed_at,
                    environment_snapshot_id=environment_id,
                    runtime_metadata=lock["producer_runtime"],
                )
                append_event(
                    workspace,
                    "producer-claimed",
                    actor_id=agent_id,
                    item_id=selection.item_id,
                    environment_snapshot_id=environment_id,
                    details={
                        "lease_id": lease_id,
                        "generation": generation,
                        "work_branch": work_branch,
                    },
                    created_at=claimed_at,
                )
                _render_repo_status(workspace)
                commit = commit_all(
                    tree,
                    f"Claim {selection.kind} {selection.item_id} (lease {lease_id})",
                    agent_id,
                )
                pushed = push_state(
                    tree,
                    remote=workspace.remote,
                    commit=commit,
                    branch=workspace.coordination_branch,
                    work_branch=work_branch,
                )
                if pushed.returncode == 0:
                    result: dict[str, object] = {
                        **selection.as_dict(),
                        **lock,
                        "lock_path": workspace.relative(lock_path),
                        "claim_commit": commit,
                    }
                    if previous is not None:
                        result["replaced_lease_id"] = previous.get("lease_id")
                    if checkout:
                        git(
                            self.workspace.root,
                            "fetch",
                            self.workspace.remote,
                            f"refs/heads/{work_branch}:refs/remotes/{self.workspace.remote}/{work_branch}",
                        )
                        git(
                            self.workspace.root,
                            "switch",
                            "--create",
                            work_branch,
                            "--track",
                            f"{self.workspace.remote}/{work_branch}",
                        )
                    return result
                last_error = pushed.stderr.strip() or pushed.stdout.strip()
        raise ClaimConflictError(
            f"Unable to publish a claim after {retries} attempts: {last_error}"
        )

    def renew(
        self,
        *,
        item_id: str,
        lease_id: str,
        agent_id: str,
        now: datetime | None = None,
        retries: int = 5,
    ) -> dict[str, object]:
        last_error = ""
        for _ in range(retries):
            renewed_at = self._now(now)
            self._fetch_main()
            start = remote_ref(self.workspace.remote, self.workspace.coordination_branch)
            with temporary_worktree(self.workspace.root, start) as tree:
                workspace = Workspace(tree)
                path, lock = _validate_lease(
                    workspace,
                    item_id=item_id,
                    lease_id=lease_id,
                    agent_id=agent_id,
                    now=renewed_at,
                )
                original_expiry = parse_time(str(lock["expires_at"]))
                publish_time = self._now(now)
                if publish_time >= original_expiry:
                    raise LeaseExpiredError(
                        f"Lease {lease_id} expired during renewal and was not published"
                    )
                lock["renewed_at"] = format_time(publish_time)
                lock["renewal_count"] = int(lock.get("renewal_count", 0)) + 1
                lock["expires_at"] = format_time(
                    publish_time + timedelta(seconds=workspace.lock_ttl_seconds)
                )
                write_json(path, lock)
                append_event(
                    workspace,
                    "producer-lease-renewed",
                    actor_id=agent_id,
                    item_id=item_id,
                    environment_snapshot_id=str(lock.get("environment_snapshot_id") or "") or None,
                    details={
                        "lease_id": lease_id,
                        "generation": lock.get("generation"),
                        "renewal_count": lock["renewal_count"],
                    },
                    created_at=publish_time,
                )
                _render_repo_status(workspace)
                commit = commit_all(
                    tree,
                    f"Renew lease {lease_id} for {item_id}",
                    agent_id,
                )
                pushed = push_state(
                    tree,
                    remote=workspace.remote,
                    commit=commit,
                    branch=workspace.coordination_branch,
                )
                if pushed.returncode == 0:
                    return {**lock, "renewal_commit": commit}
                last_error = pushed.stderr.strip() or pushed.stdout.strip()
        raise ClaimConflictError(
            f"Unable to publish lease renewal after {retries} attempts: {last_error}"
        )

    def commit_work(
        self,
        *,
        item_id: str,
        lease_id: str,
        agent_id: str,
        message: str,
        files: Iterable[str],
        now: datetime | None = None,
    ) -> dict[str, str]:
        files = tuple(files)
        if not files:
            raise ValidationError("commit-work requires at least one --file")
        branch = current_branch(self.workspace.root)
        self._fetch_main()
        start = remote_ref(self.workspace.remote, self.workspace.coordination_branch)
        with temporary_worktree(self.workspace.root, start) as tree:
            _, lock = _validate_lease(
                Workspace(tree),
                item_id=item_id,
                lease_id=lease_id,
                agent_id=agent_id,
                work_branch=branch,
                now=self._now(now),
            )
        for filename in files:
            candidate = (self.workspace.root / filename).resolve()
            try:
                candidate.relative_to(self.workspace.root)
            except ValueError as exc:
                raise ValidationError(f"Cannot commit a path outside working-dir: {filename}") from exc
            git(self.workspace.root, "add", "--", filename)
        staged = git(self.workspace.root, "diff", "--cached", "--quiet", check=False)
        if staged.returncode == 0:
            raise ValidationError("None of the requested files contain changes")
        if staged.returncode != 1:
            raise GitOperationError(staged.stderr.strip() or "Unable to inspect staged changes")
        from .gitops import commit_environment

        git(
            self.workspace.root,
            "commit",
            "-m",
            message,
            env=commit_environment(agent_id),
        )
        commit = git(self.workspace.root, "rev-parse", "HEAD").stdout.strip()
        pushed = git(
            self.workspace.root,
            "push",
            self.workspace.remote,
            f"HEAD:refs/heads/{branch}",
            check=False,
        )
        if pushed.returncode:
            raise GitOperationError(pushed.stderr.strip() or pushed.stdout.strip())
        return {"work_branch": str(lock["work_branch"]), "work_commit": commit}

    def complete(
        self,
        *,
        item_id: str,
        lease_id: str,
        agent_id: str,
        message: str,
        now: datetime | None = None,
        retries: int = 5,
    ) -> dict[str, object]:
        raise ReviewPolicyError(
            "Direct completion is disabled. Use submit, independent review, and approval."
        )

    def fail(
        self,
        *,
        item_id: str,
        lease_id: str,
        agent_id: str,
        summary: str,
        now: datetime | None = None,
        retries: int = 5,
    ) -> dict[str, object]:
        return self._finalize(
            item_id=item_id,
            lease_id=lease_id,
            agent_id=agent_id,
            message=f"Record failure for {item_id}",
            status="failed",
            failure_summary=summary,
            now=now,
            retries=retries,
        )

    def _finalize(
        self,
        *,
        item_id: str,
        lease_id: str,
        agent_id: str,
        message: str,
        status: str,
        failure_summary: str | None,
        now: datetime | None,
        retries: int,
    ) -> dict[str, object]:
        last_error = ""
        for _ in range(retries):
            finalized_at = self._now(now)
            self._fetch_main()
            start = remote_ref(self.workspace.remote, self.workspace.coordination_branch)
            with temporary_worktree(self.workspace.root, start) as tree:
                workspace = Workspace(tree)
                lock_path, lock = _validate_lease(
                    workspace,
                    item_id=item_id,
                    lease_id=lease_id,
                    agent_id=agent_id,
                    now=finalized_at,
                )
                work_branch = str(lock["work_branch"])
                if status == "processed":
                    git(
                        self.workspace.root,
                        "fetch",
                        self.workspace.remote,
                        f"refs/heads/{work_branch}:refs/remotes/{self.workspace.remote}/{work_branch}",
                    )
                    driver_script = Path(__file__).with_name("merge_driver.py").resolve()
                    driver = (
                        f"{shlex.quote(sys.executable)} {shlex.quote(str(driver_script))} "
                        "%O %A %B"
                    )
                    git(
                        tree,
                        "config",
                        "merge.prompt-factory-generated.name",
                        "Prompt Factory generated-file merge",
                    )
                    git(
                        tree,
                        "config",
                        "merge.prompt-factory-generated.driver",
                        driver,
                    )
                    merge = git(
                        tree,
                        "merge",
                        "--no-ff",
                        "--no-commit",
                        f"{self.workspace.remote}/{work_branch}",
                        check=False,
                    )
                    if merge.returncode:
                        conflicts = git(
                            tree,
                            "diff",
                            "--name-only",
                            "--diff-filter=U",
                            check=False,
                        ).stdout.splitlines()
                        git(tree, "merge", "--abort", check=False)
                        descriptor = {
                            "schema_version": 1,
                            "item_id": item_id,
                            "lease_id": lease_id,
                            "agent_id": agent_id,
                            "work_branch": work_branch,
                            "conflicting_paths": sorted(conflicts),
                            "commit_message": message,
                            "created_at": format_time(finalized_at),
                        }
                        write_json(tree / "resolve-merge-and-commit", descriptor)
                        recovery_commit = commit_all(
                            tree,
                            f"Record merge conflict for {item_id}",
                            agent_id,
                        )
                        pushed = push_state(
                            tree,
                            remote=workspace.remote,
                            commit=recovery_commit,
                            branch=workspace.coordination_branch,
                        )
                        if pushed.returncode == 0:
                            raise MergeConflictError(
                                "Merge conflict recorded in resolve-merge-and-commit: "
                                + ", ".join(conflicts)
                            )
                        last_error = pushed.stderr.strip() or pushed.stdout.strip()
                        continue

                    # The remote coordination branch is authoritative for the lease;
                    # an agent branch is never allowed to rewrite its own fence.
                    write_json(lock_path, lock)
                    workspace.todo.canonicalize()
                    workspace.dependencies.render_aggregate(workspace.todo.records())
                    workspace.render_graph_database()

                kind = str(lock["item_type"])
                selection = Selection(
                    result="work",
                    kind=kind,
                    item_id=item_id,
                    path=str(lock.get("target_path") or ""),
                    role_path=str(lock.get("role_path") or ""),
                )
                _set_selection_status(workspace, selection, status)
                if status == "processed" and kind == "reprocess":
                    target = workspace.root / str(lock["target_path"])
                    if target.exists():
                        target.unlink()
                if status == "failed":
                    failure_path = (
                        workspace.prompt_dir
                        / "failure-ledger"
                        / f"{item_id}-g{int(lock['generation']):06d}.json"
                    )
                    write_json(
                        failure_path,
                        {
                            "schema_version": 1,
                            "item_id": item_id,
                            "item_type": kind,
                            "agent_id": agent_id,
                            "lease_id": lease_id,
                            "generation": lock["generation"],
                            "failed_at": format_time(finalized_at),
                            "summary": failure_summary,
                            "work_branch": work_branch,
                            "target_path": lock.get("target_path"),
                            "base_commit": lock.get("base_commit"),
                            "environment_snapshot_id": lock.get("environment_snapshot_id"),
                        },
                    )
                    append_event(
                        workspace,
                        "producer-failed",
                        actor_id=agent_id,
                        item_id=item_id,
                        environment_snapshot_id=str(lock.get("environment_snapshot_id") or "") or None,
                        details={"summary": failure_summary, "lease_id": lease_id},
                        created_at=finalized_at,
                    )
                lock_path.unlink()
                _render_repo_status(workspace)

                # Re-check the wall clock immediately before producing the state
                # commit. With a real clock this fences work that expires during a
                # slow merge. Tests may supply a fixed time explicitly.
                final_clock = self._now(now)
                if final_clock >= parse_time(str(lock["expires_at"])):
                    raise LeaseExpiredError(
                        f"Lease {lease_id} expired during finalization and was not published"
                    )
                commit = commit_all(tree, message, agent_id)
                pushed = push_state(
                    tree,
                    remote=workspace.remote,
                    commit=commit,
                    branch=workspace.coordination_branch,
                )
                if pushed.returncode == 0:
                    return {
                        "item_id": item_id,
                        "lease_id": lease_id,
                        "generation": lock["generation"],
                        "status": status,
                        "coordination_commit": commit,
                        "work_branch": work_branch,
                    }
                last_error = pushed.stderr.strip() or pushed.stdout.strip()
        raise ClaimConflictError(
            f"Unable to publish final state after {retries} attempts: {last_error}"
        )

