"""Submission, independent review, and approval state machine."""

from __future__ import annotations

import hashlib
import re
import shlex
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

from .code_repository import (
    create_code_snapshot,
    integrate_code_snapshot,
    snapshot_file_bytes,
    verify_code_snapshot,
)
from .coordination import (
    _render_repo_status,
    _set_selection_status,
    _validate_lease,
)
from .environment import capture_environment
from .errors import (
    ClaimConflictError,
    CodeSnapshotMismatchError,
    LeaseExpiredError,
    LeaseMismatchError,
    MergeConflictError,
    ReviewPolicyError,
    ValidationError,
)
from .events import append_event
from .gitops import (
    commit_all,
    commit_environment,
    current_branch,
    fetch,
    git,
    push_state,
    remote_ref,
    require_clean,
    temporary_worktree,
)
from .selector import Selection
from .util import format_time, parse_time, read_json, utc_now, validate_safe_id, write_json
from .workspace import Workspace


APPROVAL_POLICIES = {"human-required", "agent-may-approve"}
VERDICTS = {"approve", "reject", "needs-human"}


def _branch_component(value: str) -> str:
    return (re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip(".-") or "review")[:48]


def _review_paths(workspace: Workspace, review_id: str) -> list[Path]:
    return [workspace.root / "reviews" / state / f"{review_id}.json" for state in ("pending", "mandatory", "resolved")]


def find_review(workspace: Workspace, review_id: str) -> tuple[Path, dict[str, Any]]:
    validate_safe_id(review_id, "review id")
    matches = [path for path in _review_paths(workspace, review_id) if path.exists()]
    if len(matches) != 1:
        raise ValidationError(f"Expected exactly one review record for {review_id}; found {len(matches)}")
    return matches[0], read_json(matches[0])


def list_reviews(workspace: Workspace, state: str | None = None) -> list[dict[str, Any]]:
    states = [state] if state else ["pending", "mandatory", "resolved"]
    records: list[dict[str, Any]] = []
    for name in states:
        if name not in {"pending", "mandatory", "resolved"}:
            raise ValidationError(f"Invalid review state: {name}")
        for path in sorted((workspace.root / "reviews" / name).glob("*.json")):
            record = read_json(path)
            record["ledger"] = name
            records.append(record)
    return sorted(records, key=lambda r: (str(r.get("created_at", "")), str(r["review_id"])))


def _review_lock_path(workspace: Workspace, review_id: str) -> Path:
    return workspace.root / "reviews" / "processing" / f"{review_id}.json"


def _verify_coordination_candidate(source_workspace: Workspace, review: dict[str, Any]) -> None:
    advertised = git(
        source_workspace.root,
        "ls-remote",
        source_workspace.remote,
        f"refs/heads/{review['coordination_work_branch']}",
    ).stdout.strip()
    if not advertised or advertised.split()[0] != review["coordination_candidate_commit"]:
        raise CodeSnapshotMismatchError("Submitted coordination branch changed after submission")
    git(
        source_workspace.root,
        "fetch",
        source_workspace.remote,
        f"refs/heads/{review['coordination_work_branch']}:"
        f"refs/remotes/{source_workspace.remote}/{review['coordination_work_branch']}",
    )
    target_path = review.get("target_path")
    expected_blob = review.get("target_git_blob")
    if target_path and expected_blob:
        actual_blob = git(
            source_workspace.root,
            "rev-parse",
            f"{review['coordination_candidate_commit']}:{target_path}",
            check=False,
        )
        if actual_blob.returncode or actual_blob.stdout.strip() != expected_blob:
            raise CodeSnapshotMismatchError("Original requirement artifact differs from submission")


def _validate_review_lease(
    workspace: Workspace,
    *,
    review_id: str,
    lease_id: str,
    agent_id: str,
    now: datetime,
) -> tuple[Path, dict[str, Any]]:
    path = _review_lock_path(workspace, review_id)
    if not path.exists():
        raise LeaseMismatchError(f"No active review lease exists for {review_id}")
    lock = read_json(path)
    if lock.get("lease_id") != lease_id or lock.get("reviewer_agent_id") != agent_id:
        raise LeaseMismatchError(f"Review lease {lease_id} is not active for this reviewer")
    if now >= parse_time(str(lock["expires_at"])):
        raise LeaseExpiredError(f"Review lease {lease_id} is expired and permanently fenced")
    return path, lock


def _merge_driver(tree: Path) -> None:
    driver_script = Path(__file__).with_name("merge_driver.py").resolve()
    driver = f"{shlex.quote(sys.executable)} {shlex.quote(str(driver_script))} %O %A %B"
    git(tree, "config", "merge.prompt-factory-generated.name", "Prompt Factory generated-file merge")
    git(tree, "config", "merge.prompt-factory-generated.driver", driver)


def _merge_frozen_candidate(
    source_workspace: Workspace,
    tree: Path,
    review: dict[str, Any],
) -> Workspace:
    workspace = Workspace(tree)
    _verify_coordination_candidate(source_workspace, review)
    _merge_driver(tree)
    merge = git(
        tree,
        "merge",
        "--no-ff",
        "--no-commit",
        f"{source_workspace.remote}/{review['coordination_work_branch']}",
        check=False,
    )
    if merge.returncode:
        conflicts = git(tree, "diff", "--name-only", "--diff-filter=U", check=False).stdout.splitlines()
        git(tree, "merge", "--abort", check=False)
        raise MergeConflictError("Candidate has coordination conflicts: " + ", ".join(conflicts))
    # Candidate branches contain their original producer lock. It is historical
    # after submission and must never be resurrected by the approval merge.
    stale_lock = workspace.find_lock(str(review["item_id"]))
    if stale_lock is not None:
        stale_lock.unlink()
    workspace.todo.canonicalize()
    workspace.dependencies.render_aggregate(workspace.todo.records())
    workspace.render_graph_database()
    from .decisions import render_decisions

    render_decisions(workspace)
    return workspace


class ReviewWorkflow:
    def __init__(self, workspace: Workspace):
        self.workspace = workspace

    def _fetch_main(self) -> None:
        fetch(self.workspace.root, self.workspace.remote, self.workspace.coordination_branch)

    def _already_submitted(self, item_id: str, lease_id: str) -> dict[str, Any] | None:
        self._fetch_main()
        with temporary_worktree(self.workspace.root, remote_ref(self.workspace.remote, self.workspace.coordination_branch)) as tree:
            for review in list_reviews(Workspace(tree)):
                if review.get("item_id") == item_id and review.get("producer_lease_id") == lease_id:
                    return review
        return None

    def submit(
        self,
        *,
        item_id: str,
        lease_id: str,
        agent_id: str,
        approval_policy: str,
        repository_id: str = "primary",
        code_remote: str = "origin",
        code_branch: str | None = None,
        base_commit: str | None = None,
        no_code: bool = False,
        validation_summary: Iterable[str] = (),
        now: datetime | None = None,
        retries: int = 5,
    ) -> dict[str, Any]:
        if approval_policy not in APPROVAL_POLICIES:
            raise ValidationError(f"Invalid approval policy: {approval_policy}")
        existing = self._already_submitted(item_id, lease_id)
        if existing:
            return {**existing, "result": "already-submitted"}
        from .validation import validate_workspace

        validation_result = validate_workspace(self.workspace)
        tracked_validation_result = {
            key: value for key, value in validation_result.items() if key != "code_dir"
        }
        require_clean(self.workspace.root)
        work_branch = current_branch(self.workspace.root)
        moment = now or utc_now()
        self._fetch_main()
        with temporary_worktree(self.workspace.root, remote_ref(self.workspace.remote, self.workspace.coordination_branch)) as tree:
            _, remote_lock = _validate_lease(
                Workspace(tree),
                item_id=item_id,
                lease_id=lease_id,
                agent_id=agent_id,
                now=moment,
                work_branch=work_branch,
            )
        item_type = str(remote_lock["item_type"])
        if item_type == "task" and no_code:
            raise ValidationError("Coding-task submissions require an exact code revision")
        environment_id, _ = capture_environment(
            self.workspace,
            phase="candidate-submission",
            captured_at=moment,
            coordination_commit=git(self.workspace.root, "rev-parse", "HEAD").stdout.strip(),
        )
        code_snapshot: dict[str, Any] | None = None
        if not no_code:
            code_snapshot = create_code_snapshot(
                self.workspace,
                repository_id=repository_id,
                remote=code_remote,
                branch=code_branch,
                base_commit=base_commit,
                environment_snapshot_id=environment_id,
            )
        git(self.workspace.root, "add", "--", "environment-snapshots", "code-snapshots")
        staged = git(self.workspace.root, "diff", "--cached", "--quiet", check=False)
        if staged.returncode == 1:
            git(
                self.workspace.root,
                "commit",
                "-m",
                f"Capture submission evidence for {item_id}",
                env=commit_environment(agent_id),
            )
        candidate_commit = git(self.workspace.root, "rev-parse", "HEAD").stdout.strip()
        push = git(self.workspace.root, "push", self.workspace.remote, f"HEAD:refs/heads/{work_branch}", check=False)
        if push.returncode:
            raise ValidationError(push.stderr.strip() or push.stdout.strip())

        review_id = f"review-{uuid.uuid4()}"
        last_error = ""
        for _ in range(retries):
            finalized_at = now or utc_now()
            self._fetch_main()
            with temporary_worktree(self.workspace.root, remote_ref(self.workspace.remote, self.workspace.coordination_branch)) as tree:
                workspace = Workspace(tree)
                lock_path, lock = _validate_lease(
                    workspace,
                    item_id=item_id,
                    lease_id=lease_id,
                    agent_id=agent_id,
                    work_branch=work_branch,
                    now=finalized_at,
                )
                advertised = git(
                    self.workspace.root,
                    "ls-remote",
                    self.workspace.remote,
                    f"refs/heads/{work_branch}",
                ).stdout.strip()
                if not advertised or advertised.split()[0] != candidate_commit:
                    raise CodeSnapshotMismatchError(
                        "Coordination candidate branch changed during submission"
                    )
                # Evidence is safe to expose on main while the candidate itself
                # stays isolated until approval.
                environment_source = self.workspace.root / "environment-snapshots" / f"{environment_id}.json"
                write_json(
                    workspace.root / "environment-snapshots" / environment_source.name,
                    read_json(environment_source),
                )
                if code_snapshot:
                    code_source = self.workspace.root / "code-snapshots" / f"{code_snapshot['snapshot_id']}.json"
                    write_json(
                        workspace.root / "code-snapshots" / code_source.name,
                        read_json(code_source),
                    )
                selection = Selection(
                    result="work",
                    kind=str(lock["item_type"]),
                    item_id=item_id,
                    path=str(lock.get("target_path") or ""),
                    role_path=str(lock.get("role_path") or ""),
                )
                _set_selection_status(workspace, selection, "processing")
                review = {
                    "schema_version": 1,
                    "review_id": review_id,
                    "item_id": item_id,
                    "item_type": lock["item_type"],
                    "target_path": lock.get("target_path"),
                    "target_git_blob": git(
                        self.workspace.root,
                        "rev-parse",
                        f"{candidate_commit}:{lock.get('target_path')}",
                    ).stdout.strip()
                    if lock.get("target_path")
                    else None,
                    "producer_agent_id": agent_id,
                    "producer_lease_id": lease_id,
                    "producer_lease_generation": lock["generation"],
                    "coordination_work_branch": work_branch,
                    "coordination_candidate_commit": candidate_commit,
                    "code_snapshot_id": code_snapshot["snapshot_id"] if code_snapshot else None,
                    "approval_policy": approval_policy,
                    "phase": "awaiting-reviewer",
                    "status": "processing",
                    "created_at": format_time(finalized_at),
                    "submission_environment_snapshot_id": environment_id,
                    "validation_summary": [
                        "coordination workspace invariants passed",
                        *sorted(set(validation_summary)),
                    ],
                    "validation_result": tracked_validation_result,
                    "reviewer_agent_id": None,
                    "reviewer_verdict": None,
                    "decision_history": [],
                    "human_notes": [],
                }
                write_json(workspace.root / "reviews" / "pending" / f"{review_id}.json", review)
                history = workspace.root / "lock-history" / item_id / f"{int(lock['generation']):06d}-submitted.json"
                write_json(history, lock)
                lock_path.unlink()
                append_event(
                    workspace,
                    "candidate-submitted",
                    actor_id=agent_id,
                    item_id=item_id,
                    review_id=review_id,
                    environment_snapshot_id=environment_id,
                    details={"code_snapshot_id": review["code_snapshot_id"], "approval_policy": approval_policy},
                    created_at=finalized_at,
                )
                _render_repo_status(workspace)
                if (now or utc_now()) >= parse_time(str(lock["expires_at"])):
                    raise LeaseExpiredError("Producer lease expired during submission")
                commit = commit_all(tree, f"Submit {item_id} for independent review", agent_id)
                pushed = push_state(
                    tree,
                    remote=workspace.remote,
                    commit=commit,
                    branch=workspace.coordination_branch,
                )
                if pushed.returncode == 0:
                    return {**review, "coordination_commit": commit, "result": "submitted"}
                last_error = pushed.stderr.strip() or pushed.stdout.strip()
        raise ClaimConflictError(f"Unable to publish submission after {retries} attempts: {last_error}")

    def claim_review(
        self,
        *,
        agent_id: str,
        review_id: str | None = None,
        provider: str | None = None,
        model: str | None = None,
        capability_tier: str = "high",
        checkout: bool = True,
        now: datetime | None = None,
        retries: int = 5,
    ) -> dict[str, Any]:
        validate_safe_id(agent_id, "agent id")
        tiers = {"low": 0, "standard": 1, "high": 2, "frontier": 3}
        minimum = self.workspace.review_minimum_capability_tier
        if capability_tier not in tiers or minimum not in tiers:
            raise ValidationError("Unknown review capability tier")
        if tiers[capability_tier] < tiers[minimum]:
            raise ReviewPolicyError(
                f"Review requires capability tier {minimum} or higher; got {capability_tier}"
            )
        require_clean(self.workspace.root)
        if checkout and current_branch(self.workspace.root) != self.workspace.coordination_branch:
            raise ValidationError("Review claims must start on the coordination branch")
        last_error = ""
        for _ in range(retries):
            moment = now or utc_now()
            self._fetch_main()
            with temporary_worktree(self.workspace.root, remote_ref(self.workspace.remote, self.workspace.coordination_branch)) as tree:
                workspace = Workspace(tree)
                candidates = []
                for record in list_reviews(workspace, "pending"):
                    if review_id and record["review_id"] != review_id:
                        continue
                    lock_path = _review_lock_path(workspace, str(record["review_id"]))
                    if record["phase"] == "awaiting-reviewer":
                        candidates.append(record)
                    elif record["phase"] == "reviewing" and lock_path.exists():
                        lock = read_json(lock_path)
                        if parse_time(str(lock["expires_at"])) <= moment:
                            candidates.append(record)
                if not candidates:
                    raise ValidationError("No review is available to claim")
                review = sorted(candidates, key=lambda r: (str(r["created_at"]), str(r["review_id"])))[0]
                selected_id = str(review["review_id"])
                if review["producer_agent_id"] == agent_id:
                    raise ReviewPolicyError("The producer cannot review their own submission")
                _verify_coordination_candidate(self.workspace, review)
                # Code presence and exact identity are a precondition to acquiring the lease.
                if review.get("code_snapshot_id"):
                    verify_code_snapshot(self.workspace, str(review["code_snapshot_id"]))
                path = _review_lock_path(workspace, selected_id)
                previous = read_json(path) if path.exists() else None
                generation = int(previous.get("generation", 0)) + 1 if previous else 1
                lease_id = str(uuid.uuid4())
                branch = f"review/{_branch_component(selected_id)}/{_branch_component(agent_id)}-{lease_id[:8]}"
                expires = moment + timedelta(seconds=workspace.lock_ttl_seconds)
                env_id, _ = capture_environment(
                    workspace,
                    phase="reviewer-claim",
                    captured_at=moment,
                    coordination_commit=git(tree, "rev-parse", "HEAD").stdout.strip(),
                    local_config_path=self.workspace.local_config_path,
                )
                lock = {
                    "schema_version": 1,
                    "review_id": selected_id,
                    "item_id": review["item_id"],
                    "reviewer_agent_id": agent_id,
                    "lease_id": lease_id,
                    "generation": generation,
                    "review_branch": branch,
                    "claimed_at": format_time(moment),
                    "renewed_at": format_time(moment),
                    "renewal_count": 0,
                    "expires_at": format_time(expires),
                    "environment_snapshot_id": env_id,
                }
                if previous:
                    write_json(workspace.root / "reviews" / "lock-history" / selected_id / f"{generation - 1:06d}.json", previous)
                write_json(path, lock)
                review["phase"] = "reviewing"
                review["reviewer_agent_id"] = agent_id
                review["review_lease_generation"] = generation
                review["reviewer_runtime"] = {
                    "provider": provider,
                    "model": model,
                    "capability_tier": capability_tier,
                    "minimum_capability_tier": minimum,
                }
                review_path = workspace.root / "reviews" / "pending" / f"{selected_id}.json"
                write_json(review_path, review)
                workspace.create_agent_record(
                    agent_id,
                    workspace.relative(workspace.prompt_dir / "agents" / "roles" / "review.md"),
                    selected_id,
                    moment,
                    environment_snapshot_id=env_id,
                    runtime_metadata=review["reviewer_runtime"],
                )
                _render_repo_status(workspace)
                append_event(workspace, "review-claimed", actor_id=agent_id, item_id=str(review["item_id"]), review_id=selected_id, environment_snapshot_id=env_id, created_at=moment)
                commit = commit_all(tree, f"Claim review {selected_id}", agent_id)
                pushed = push_state(tree, remote=workspace.remote, commit=commit, branch=workspace.coordination_branch, work_branch=branch)
                if pushed.returncode == 0:
                    if checkout:
                        git(self.workspace.root, "fetch", self.workspace.remote, f"refs/heads/{branch}:refs/remotes/{self.workspace.remote}/{branch}")
                        git(self.workspace.root, "switch", "--create", branch, "--track", f"{self.workspace.remote}/{branch}")
                    return {**review, **lock, "claim_commit": commit}
                last_error = pushed.stderr.strip() or pushed.stdout.strip()
        raise ClaimConflictError(f"Unable to publish review claim: {last_error}")

    def renew_review(
        self,
        *,
        review_id: str,
        lease_id: str,
        agent_id: str,
        now: datetime | None = None,
        retries: int = 5,
    ) -> dict[str, Any]:
        last_error = ""
        for _ in range(retries):
            moment = now or utc_now()
            self._fetch_main()
            with temporary_worktree(self.workspace.root, remote_ref(self.workspace.remote, self.workspace.coordination_branch)) as tree:
                workspace = Workspace(tree)
                path, lock = _validate_review_lease(workspace, review_id=review_id, lease_id=lease_id, agent_id=agent_id, now=moment)
                original_expiry = parse_time(str(lock["expires_at"]))
                publish_time = now or utc_now()
                if publish_time >= original_expiry:
                    raise LeaseExpiredError(
                        f"Review lease {lease_id} expired during renewal"
                    )
                lock["renewed_at"] = format_time(publish_time)
                lock["renewal_count"] = int(lock.get("renewal_count", 0)) + 1
                lock["expires_at"] = format_time(publish_time + timedelta(seconds=workspace.lock_ttl_seconds))
                write_json(path, lock)
                _render_repo_status(workspace)
                append_event(
                    workspace,
                    "review-lease-renewed",
                    actor_id=agent_id,
                    item_id=str(lock["item_id"]),
                    review_id=review_id,
                    environment_snapshot_id=str(lock.get("environment_snapshot_id") or "") or None,
                    details={
                        "lease_id": lease_id,
                        "generation": lock.get("generation"),
                        "renewal_count": lock["renewal_count"],
                    },
                    created_at=publish_time,
                )
                commit = commit_all(tree, f"Renew review lease {lease_id}", agent_id)
                pushed = push_state(tree, remote=workspace.remote, commit=commit, branch=workspace.coordination_branch)
                if pushed.returncode == 0:
                    return {**lock, "renewal_commit": commit}
                last_error = pushed.stderr.strip() or pushed.stdout.strip()
        raise ClaimConflictError(f"Unable to renew review lease: {last_error}")

    def _references(self, review: dict[str, Any], specifications: Iterable[str]) -> list[dict[str, Any]]:
        if not specifications:
            return []
        snapshot_id = review.get("code_snapshot_id")
        if not snapshot_id:
            raise ValidationError("Code references are invalid for a code-free submission")
        snapshot = read_json(self.workspace.root / "code-snapshots" / f"{snapshot_id}.json")
        records: list[dict[str, Any]] = []
        pattern = re.compile(r"^(?P<path>.+):(?P<start>[1-9][0-9]*)-(?P<end>[1-9][0-9]*)$")
        for specification in specifications:
            match = pattern.fullmatch(specification)
            if not match:
                raise ValidationError(f"Reference must be PATH:START-END: {specification}")
            relative = Path(match.group("path"))
            if relative.is_absolute() or ".." in relative.parts:
                raise ValidationError("Code references must use safe repository-relative paths")
            content = snapshot_file_bytes(self.workspace, str(snapshot_id), relative.as_posix())
            start, end = int(match.group("start")), int(match.group("end"))
            if end < start:
                raise ValidationError(f"Reference line range is reversed: {specification}")
            line_count = len(content.splitlines())
            if start > line_count or end > line_count:
                raise ValidationError(
                    f"Reference line range exceeds {relative} ({line_count} lines)"
                )
            records.append({
                "workspace_id": snapshot["repository_id"],
                "path": relative.as_posix(),
                "file_sha256": hashlib.sha256(content).hexdigest(),
                "line_start": start,
                "line_end": end,
                "uri": f"code://{snapshot['repository_id']}/{relative.as_posix()}#L{start}-L{end}",
            })
        return records

    def submit_review(
        self,
        *,
        review_id: str,
        lease_id: str,
        agent_id: str,
        verdict: str,
        summary: str,
        requirements: Iterable[str] = (),
        implemented: Iterable[str] = (),
        missing: Iterable[str] = (),
        errors: Iterable[str] = (),
        tests: Iterable[str] = (),
        risks: Iterable[str] = (),
        references: Iterable[str] = (),
        now: datetime | None = None,
        retries: int = 5,
    ) -> dict[str, Any]:
        if verdict not in VERDICTS:
            raise ValidationError(f"Invalid review verdict: {verdict}")
        if not summary.strip():
            raise ValidationError("A human-readable review summary is required")
        requirements = tuple(requirements)
        implemented = tuple(implemented)
        missing = tuple(missing)
        errors = tuple(errors)
        tests = tuple(tests)
        risks = tuple(risks)
        references = tuple(references)
        last_error = ""
        for _ in range(retries):
            moment = now or utc_now()
            self._fetch_main()
            with temporary_worktree(self.workspace.root, remote_ref(self.workspace.remote, self.workspace.coordination_branch)) as tree:
                workspace = Workspace(tree)
                review_path, review = find_review(workspace, review_id)
                if review.get("status") == "reviewed" and review.get("reviewer_agent_id") == agent_id:
                    report_path = review.get("review_report_json_path")
                    if report_path:
                        existing_report = read_json(workspace.root / str(report_path))
                        if existing_report.get("verdict") == verdict and existing_report.get("summary") == summary.strip():
                            return {**review, "result": "already-reviewed"}
                if review_path.parent.name != "pending" or review["phase"] != "reviewing":
                    raise ValidationError("Review is not in the reviewing phase")
                lock_path, lock = _validate_review_lease(workspace, review_id=review_id, lease_id=lease_id, agent_id=agent_id, now=moment)
                if review.get("code_snapshot_id"):
                    verify_code_snapshot(self.workspace, str(review["code_snapshot_id"]))
                _verify_coordination_candidate(self.workspace, review)
                env_id, _ = capture_environment(
                    workspace,
                    phase="review-submission",
                    captured_at=moment,
                    coordination_commit=git(tree, "rev-parse", "HEAD").stdout.strip(),
                    local_config_path=self.workspace.local_config_path,
                )
                refs = self._references(review, references)
                report = {
                    "schema_version": 1,
                    "review_id": review_id,
                    "item_id": review["item_id"],
                    "reviewer_agent_id": agent_id,
                    "verdict": verdict,
                    "summary": summary.strip(),
                    "original_requirement": {
                        "path": review.get("target_path"),
                        "git_blob": review.get("target_git_blob"),
                        "coordination_commit": review.get("coordination_candidate_commit"),
                    },
                    "requirements": list(requirements),
                    "implemented": list(implemented),
                    "missing": list(missing),
                    "errors": list(errors),
                    "tests": list(tests),
                    "risks": list(risks),
                    "references": refs,
                    "code_snapshot_id": review.get("code_snapshot_id"),
                    "environment_snapshot_id": env_id,
                    "submitted_at": format_time(moment),
                }
                report_dir = workspace.root / "reviews" / "reports" / review_id
                write_json(report_dir / "report.json", report)
                sections = [
                    f"# Review: {review_id}", "", f"**Verdict:** {verdict}", "", summary.strip(), "",
                    "## Original requirement", "",
                    f"- `{review.get('target_path')}` at coordination commit `{review.get('coordination_candidate_commit')}` (blob `{review.get('target_git_blob')}`)", "",
                ]
                for title, values in (("Requirements", requirements), ("Implemented", implemented), ("Missing", missing), ("Errors", errors), ("Tests", tests), ("Risks", risks)):
                    values = list(values)
                    sections.extend([f"## {title}", ""])
                    sections.extend([f"- {value}" for value in values] or ["None recorded."])
                    sections.append("")
                sections.extend(["## Code references", ""])
                sections.extend([f"- [{ref['path']}]({ref['uri']}) — lines {ref['line_start']}–{ref['line_end']}" for ref in refs] or ["None recorded."])
                sections.append("")
                from .util import atomic_write_text
                atomic_write_text(report_dir / "report.md", "\n".join(sections))
                review["status"] = "reviewed"
                review["phase"] = "awaiting-human" if verdict in {"reject", "needs-human"} or review["approval_policy"] == "human-required" else "awaiting-approval"
                review["reviewer_agent_id"] = agent_id
                review["reviewer_verdict"] = verdict
                review["review_report_path"] = workspace.relative(report_dir / "report.md")
                review["review_report_json_path"] = workspace.relative(report_dir / "report.json")
                review["review_environment_snapshot_id"] = env_id
                review["reviewed_at"] = format_time(moment)
                selection = Selection(result="work", kind=str(review["item_type"]), item_id=str(review["item_id"]), path=str(review.get("target_path") or ""))
                _set_selection_status(workspace, selection, "reviewed")
                lock_path.unlink()
                _render_repo_status(workspace)
                if review["phase"] == "awaiting-human":
                    destination = workspace.root / "reviews" / "mandatory" / f"{review_id}.json"
                    review_path.unlink()
                else:
                    destination = review_path
                write_json(destination, review)
                append_event(workspace, "review-submitted", actor_id=agent_id, item_id=str(review["item_id"]), review_id=review_id, environment_snapshot_id=env_id, details={"verdict": verdict, "phase": review["phase"]}, created_at=moment)
                if (now or utc_now()) >= parse_time(str(lock["expires_at"])):
                    raise LeaseExpiredError(
                        f"Review lease {lease_id} expired during review submission"
                    )
                commit = commit_all(tree, f"Record independent review {review_id}: {verdict}", agent_id)
                pushed = push_state(tree, remote=workspace.remote, commit=commit, branch=workspace.coordination_branch)
                if pushed.returncode == 0:
                    return {**review, "coordination_commit": commit}
                last_error = pushed.stderr.strip() or pushed.stdout.strip()
        raise ClaimConflictError(f"Unable to publish review: {last_error}")

    def update_review(
        self,
        *,
        review_id: str,
        actor_id: str,
        approval_policy: str | None = None,
        note: str | None = None,
        now: datetime | None = None,
        retries: int = 5,
    ) -> dict[str, Any]:
        if approval_policy is not None and approval_policy not in APPROVAL_POLICIES:
            raise ValidationError(f"Invalid approval policy: {approval_policy}")
        validate_safe_id(actor_id, "actor id")
        if approval_policy is None and not (note and note.strip()):
            raise ValidationError("Review update requires a policy or a note")
        last_error = ""
        for _ in range(retries):
            moment = now or utc_now()
            self._fetch_main()
            with temporary_worktree(self.workspace.root, remote_ref(self.workspace.remote, self.workspace.coordination_branch)) as tree:
                workspace = Workspace(tree)
                path, review = find_review(workspace, review_id)
                if path.parent.name == "resolved":
                    raise ValidationError("Resolved reviews are immutable")
                env_id, _ = capture_environment(
                    workspace,
                    phase="review-ledger-edit",
                    captured_at=moment,
                    coordination_commit=git(tree, "rev-parse", "HEAD").stdout.strip(),
                    local_config_path=self.workspace.local_config_path,
                )
                changes: dict[str, Any] = {}
                if approval_policy is not None:
                    changes["previous_approval_policy"] = review["approval_policy"]
                    review["approval_policy"] = approval_policy
                    changes["approval_policy"] = approval_policy
                    if review.get("status") == "reviewed" and review.get("reviewer_verdict") == "approve":
                        review["phase"] = "awaiting-human" if approval_policy == "human-required" else "awaiting-approval"
                if note and note.strip():
                    entry = {
                        "actor_id": actor_id,
                        "note": note.strip(),
                        "created_at": format_time(moment),
                        "environment_snapshot_id": env_id,
                    }
                    review.setdefault("human_notes", []).append(entry)
                    changes["note_added"] = True
                write_json(path, review)
                append_event(
                    workspace,
                    "review-ledger-updated",
                    actor_id=actor_id,
                    item_id=str(review["item_id"]),
                    review_id=review_id,
                    environment_snapshot_id=env_id,
                    details=changes,
                    created_at=moment,
                )
                commit = commit_all(tree, f"Update review ledger {review_id}", actor_id)
                pushed = push_state(tree, remote=workspace.remote, commit=commit, branch=workspace.coordination_branch)
                if pushed.returncode == 0:
                    return {**review, "coordination_commit": commit}
                last_error = pushed.stderr.strip() or pushed.stdout.strip()
        raise ClaimConflictError(f"Unable to update review ledger: {last_error}")

    def decide(
        self,
        *,
        review_id: str,
        action: str,
        actor_type: str,
        actor_id: str,
        summary: str,
        resolution: str | None = None,
        now: datetime | None = None,
        retries: int = 5,
    ) -> dict[str, Any]:
        if action not in {"approve", "reject"} or actor_type not in {"human", "agent"}:
            raise ValidationError("Decision action or actor type is invalid")
        validate_safe_id(actor_id, "actor id")
        if not summary.strip():
            raise ValidationError("A decision summary is required")
        if action == "reject" and resolution not in {None, "confirm-reject", "request-investigation"}:
            raise ValidationError(f"Invalid rejection resolution: {resolution}")
        last_error = ""
        for _ in range(retries):
            moment = now or utc_now()
            self._fetch_main()
            with temporary_worktree(self.workspace.root, remote_ref(self.workspace.remote, self.workspace.coordination_branch)) as tree:
                workspace = Workspace(tree)
                path, review = find_review(workspace, review_id)
                if path.parent.name == "resolved":
                    expected = "processed" if action == "approve" else "failed"
                    if review.get("status") == expected and any(
                        entry.get("action") == action and entry.get("actor_id") == actor_id
                        for entry in review.get("decision_history", [])
                    ):
                        return {**review, "result": "already-decided"}
                    raise ValidationError("Review was already resolved with a different decision")
                if review["status"] != "reviewed":
                    raise ValidationError("Review is not awaiting a decision")
                verdict = review.get("reviewer_verdict")
                if actor_type == "agent":
                    if path.parent.name == "mandatory":
                        raise ReviewPolicyError(
                            "Mandatory reviews require a human decision"
                        )
                    if action != "approve" or verdict != "approve" or review["approval_policy"] != "agent-may-approve":
                        raise ReviewPolicyError("Agent finalization is allowed only for an approving review under agent-may-approve")
                    if actor_id != review.get("reviewer_agent_id"):
                        raise ReviewPolicyError("Only the assigned review agent may exercise agent approval")
                if action == "reject" and actor_type != "human":
                    raise ReviewPolicyError("A review rejection requires a human decision")
                integration: dict[str, Any] | None = None
                if action == "approve":
                    try:
                        if review.get("code_snapshot_id"):
                            verify_code_snapshot(
                                self.workspace, str(review["code_snapshot_id"])
                            )
                        _verify_coordination_candidate(self.workspace, review)
                        workspace = _merge_frozen_candidate(
                            self.workspace,
                            tree,
                            review,
                        )
                        if review.get("code_snapshot_id"):
                            integration = integrate_code_snapshot(
                                self.workspace,
                                str(review["code_snapshot_id"]),
                                actor_id=actor_id,
                            )
                        else:
                            integration = {"integrated": True, "code_required": False}
                    except (
                        MergeConflictError,
                        CodeSnapshotMismatchError,
                        ValidationError,
                    ) as exc:
                        # A code integration conflict may occur while the
                        # coordination candidate is staged but uncommitted.
                        # Abort it so the mandatory record does not accidentally
                        # ingest unapproved candidate artifacts.
                        git(tree, "merge", "--abort", check=False)
                        workspace = Workspace(tree)
                        review["phase"] = "integration-conflict"
                        review["integration_error"] = str(exc)
                        review["integration_failed_at"] = format_time(moment)
                        if path.parent.name != "mandatory":
                            path.unlink()
                            path = workspace.root / "reviews" / "mandatory" / f"{review_id}.json"
                        write_json(path, review)
                        append_event(
                            workspace,
                            "review-integration-conflict",
                            actor_id=actor_id,
                            item_id=str(review["item_id"]),
                            review_id=review_id,
                            details={
                                "error": str(exc),
                                "suggested_action": "A human must reconcile the candidate with the current default branch and submit a new revision.",
                            },
                            created_at=moment,
                        )
                        conflict_commit = commit_all(
                            tree,
                            f"Record integration conflict for {review_id}",
                            actor_id,
                        )
                        conflict_push = push_state(
                            tree,
                            remote=workspace.remote,
                            commit=conflict_commit,
                            branch=workspace.coordination_branch,
                        )
                        if conflict_push.returncode == 0:
                            raise
                        last_error = (
                            conflict_push.stderr.strip()
                            or conflict_push.stdout.strip()
                        )
                        continue
                else:
                    if review.get("code_snapshot_id"):
                        verify_code_snapshot(
                            self.workspace, str(review["code_snapshot_id"])
                        )
                    _verify_coordination_candidate(self.workspace, review)
                env_id, _ = capture_environment(
                    workspace,
                    phase="human-decision" if actor_type == "human" else "agent-decision",
                    captured_at=moment,
                    coordination_commit=git(tree, "rev-parse", "HEAD").stdout.strip(),
                    local_config_path=self.workspace.local_config_path,
                )
                final_status = "processed" if action == "approve" else "failed"
                selection = Selection(result="work", kind=str(review["item_type"]), item_id=str(review["item_id"]), path=str(review.get("target_path") or ""))
                _set_selection_status(workspace, selection, final_status)
                failure_item_id = str(review["item_id"])
                failure_item_type = str(review["item_type"])
                recovery_request_path: Path | None = None
                if action == "reject" and review["item_type"] == "reprocess":
                    candidate_request = workspace.root / str(review.get("target_path") or "")
                    if candidate_request.is_file():
                        recovery_request_path = candidate_request
                        recovery_request = read_json(candidate_request)
                        failure_item_id = str(
                            recovery_request.get("source_item_id")
                            or recovery_request.get("item_id")
                            or failure_item_id
                        )
                        failure_item_type = str(recovery_request.get("source_type") or "")
                        recovery_request["status"] = "failed"
                        recovery_request["last_review_id"] = review_id
                        recovery_request["failed_at"] = format_time(moment)
                        write_json(candidate_request, recovery_request)
                if action == "reject" and failure_item_type == "task":
                    try:
                        workspace.set_task_status(failure_item_id, "failed")
                    except ValidationError:
                        pass
                elif action == "reject" and failure_item_type == "prompt":
                    from .coordination import _find_prompt_ledger

                    try:
                        failed_prompt_path = _find_prompt_ledger(workspace, failure_item_id)
                    except ValidationError:
                        failed_prompt_path = None
                    if failed_prompt_path is not None:
                        failed_prompt = read_json(failed_prompt_path)
                        failed_prompt["status"] = "failed"
                        write_json(failed_prompt_path, failed_prompt)
                if action == "approve" and review["item_type"] == "reprocess":
                    request_path = workspace.root / str(review.get("target_path") or "")
                    if request_path.is_file():
                        request = read_json(request_path)
                        source_item_id = request.get("source_item_id") or request.get("item_id")
                        if source_item_id:
                            task = next(
                                (record for record in workspace.todo.records() if record.id == source_item_id),
                                None,
                            )
                            if task is not None and task.status == "failed":
                                workspace.set_task_status(task.id, "unprocessed")
                            else:
                                from .coordination import _find_prompt_ledger

                                try:
                                    prompt_path = _find_prompt_ledger(workspace, str(source_item_id))
                                except ValidationError:
                                    prompt_path = None
                                if prompt_path is not None:
                                    prompt = read_json(prompt_path)
                                    if prompt.get("status") == "failed":
                                        prompt["status"] = "unprocessed"
                                        write_json(prompt_path, prompt)
                        request_path.unlink()
                decision = {
                    "action": action,
                    "actor_type": actor_type,
                    "actor_id": actor_id,
                    "summary": summary,
                    "resolution": resolution,
                    "integration": integration,
                    "environment_snapshot_id": env_id,
                    "decided_at": format_time(moment),
                }
                review.setdefault("decision_history", []).append(decision)
                review["status"] = final_status
                review["phase"] = "resolved"
                review["resolved_at"] = format_time(moment)
                path.unlink()
                destination = workspace.root / "reviews" / "resolved" / f"{review_id}.json"
                write_json(destination, review)
                if action == "reject":
                    failure_path = workspace.prompt_dir / "failure-ledger" / f"{failure_item_id}-{review_id}.json"
                    write_json(failure_path, {"schema_version": 1, "item_id": failure_item_id, "item_type": failure_item_type or review["item_type"], "related_review_item_id": review["item_id"], "target_path": review.get("target_path"), "review_id": review_id, "reviewer_verdict": verdict, "human_resolution": resolution or "confirm-reject", "summary": summary, "failed_at": format_time(moment), "environment_snapshot_id": env_id})
                append_event(workspace, f"review-{action}d", actor_id=actor_id, item_id=str(review["item_id"]), review_id=review_id, environment_snapshot_id=env_id, details={"actor_type": actor_type, "resolution": resolution, "integration": integration}, created_at=moment)
                commit = commit_all(tree, f"{action.title()} review {review_id}", actor_id)
                pushed = push_state(tree, remote=workspace.remote, commit=commit, branch=workspace.coordination_branch)
                if pushed.returncode == 0:
                    return {**review, "decision": decision, "coordination_commit": commit}
                last_error = pushed.stderr.strip() or pushed.stdout.strip()
        raise ClaimConflictError(f"Unable to publish review decision: {last_error}")
