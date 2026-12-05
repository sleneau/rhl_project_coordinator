"""Independent product-repository registration and revision verification."""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .errors import CodeSnapshotMismatchError, GitOperationError, ValidationError
from .gitops import (
    commit_environment,
    current_branch,
    git,
    remote_ref,
    temporary_worktree,
)
from .util import content_id, format_time, read_json, utc_now, validate_safe_id, write_json


REGISTRY_NAME = "code-repositories.json"
SECRET_URL_RE = re.compile(r"^https?://[^/]*@", re.IGNORECASE)


def _registry_path(workspace: object) -> Path:
    return Path(getattr(workspace, "root")) / REGISTRY_NAME


def load_registry(workspace: object) -> dict[str, Any]:
    raw = read_json(_registry_path(workspace))
    if raw.get("schema_version") != 1 or not isinstance(raw.get("repositories"), dict):
        raise ValidationError(f"Malformed {REGISTRY_NAME}")
    return raw


def _credential_free(locator: str) -> str:
    locator = locator.strip()
    if not locator:
        raise ValidationError("A credential-free repository locator is required")
    lowered = locator.casefold()
    parsed = urlsplit(locator) if "://" in locator else None
    if SECRET_URL_RE.match(locator) or any(
        marker in lowered
        for marker in ("token=", "access_token=", "password=", "x-access-token")
    ) or (parsed is not None and parsed.password is not None):
        raise ValidationError("Repository locators must not contain credentials or tokens")
    return locator


def validate_repository_locator(locator: str) -> str:
    """Validate a tracked locator without changing workspace state."""

    return _credential_free(locator)


def register_repository(
    workspace: object,
    *,
    repository_id: str,
    clone_url: str,
    default_branch: str = "main",
    code_directory: str = "code",
) -> dict[str, Any]:
    repository_id = validate_safe_id(repository_id, "repository id")
    if Path(code_directory).is_absolute() or ".." in Path(code_directory).parts:
        raise ValidationError("code_directory must be a relative suggested checkout path")
    record = {
        "repository_id": repository_id,
        "clone_url": _credential_free(clone_url),
        "default_branch": default_branch,
        "code_directory": Path(code_directory).as_posix(),
    }
    raw = load_registry(workspace)
    existing = raw["repositories"].get(repository_id)
    if existing == record:
        return record
    raw["repositories"][repository_id] = record
    write_json(_registry_path(workspace), raw)
    return record


def repository_record(workspace: object, repository_id: str) -> dict[str, Any]:
    raw = load_registry(workspace)
    try:
        record = raw["repositories"][repository_id]
    except KeyError as exc:
        raise ValidationError(f"Unknown code repository id: {repository_id}") from exc
    if not isinstance(record, dict) or not record.get("clone_url"):
        raise ValidationError(
            f"Code repository {repository_id} has no locator; run code register first"
        )
    return record


def local_code_path(workspace: object, repository_id: str = "primary") -> Path:
    local_path = Path(getattr(workspace, "local_config_path"))
    raw = read_json(local_path)
    mappings = raw.get("code_workspaces")
    if isinstance(mappings, dict) and repository_id in mappings:
        entry = mappings[repository_id]
        value = entry.get("path") if isinstance(entry, dict) else entry
    elif repository_id == "primary" and raw.get("code_dir"):
        value = raw["code_dir"]
    else:
        record = repository_record(workspace, repository_id)
        value = record["code_directory"]
    path = Path(str(value))
    root = Path(getattr(workspace, "root"))
    return (path if path.is_absolute() else root / path).resolve()


def _snapshot_code_path(workspace: object, snapshot: dict[str, Any]) -> Path:
    """Resolve a local checkout using local bindings, then snapshot metadata."""

    local_path = Path(getattr(workspace, "local_config_path"))
    raw = read_json(local_path) if local_path.exists() else {}
    repository_id = str(snapshot["repository_id"])
    mappings = raw.get("code_workspaces", {})
    entry = mappings.get(repository_id) if isinstance(mappings, dict) else None
    if isinstance(entry, dict) and entry.get("path"):
        value = entry["path"]
    elif repository_id == "primary" and raw.get("code_dir"):
        value = raw["code_dir"]
    else:
        value = snapshot.get("code_directory", "code")
    path = Path(str(value))
    root = Path(getattr(workspace, "root"))
    return (path if path.is_absolute() else root / path).resolve()


def bind_repository(workspace: object, *, repository_id: str, path: Path) -> dict[str, str]:
    repository_id = validate_safe_id(repository_id, "repository id")
    resolved = (path if path.is_absolute() else Path(getattr(workspace, "root")) / path).resolve()
    if not (resolved / ".git").exists():
        raise ValidationError(f"Bound code path is not a Git repository: {resolved}")
    root = Path(getattr(workspace, "root"))
    if resolved == root:
        raise ValidationError("The product repository must be independent from working-dir")
    prompt_dir = Path(getattr(workspace, "prompt_dir"))
    try:
        resolved.relative_to(prompt_dir)
    except ValueError:
        pass
    else:
        raise ValidationError("The product repository cannot be inside prompt-dir")
    registry = load_registry(workspace)
    registered = registry["repositories"].get(repository_id)
    if registered and registered.get("clone_url"):
        remotes = git(resolved, "remote").stdout.splitlines()
        urls = {
            git(resolved, "remote", "get-url", remote).stdout.strip()
            for remote in remotes
        }
        if urls and registered["clone_url"] not in urls:
            raise ValidationError(
                "Bound checkout remotes do not match the registered repository locator"
            )
        if not remotes:
            git(resolved, "remote", "add", "origin", str(registered["clone_url"]))
    local_config_path = Path(getattr(workspace, "local_config_path"))
    raw = read_json(local_config_path) if local_config_path.exists() else {"schema_version": 2}
    mappings = raw.setdefault("code_workspaces", {})
    mappings[repository_id] = {"path": os.fspath(resolved)}
    if repository_id == "primary":
        raw["code_dir"] = os.fspath(resolved)
    raw["schema_version"] = max(2, int(raw.get("schema_version", 1)))
    write_json(local_config_path, raw)
    try:
        relative = resolved.relative_to(root).as_posix()
    except ValueError:
        relative = ""
    if relative:
        exclude_value = git(root, "rev-parse", "--git-path", "info/exclude").stdout.strip()
        exclude = Path(exclude_value)
        if not exclude.is_absolute():
            exclude = root / exclude
        existing = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
        line = f"/{relative.rstrip('/')}/"
        if line not in existing.splitlines():
            from .util import atomic_write_text

            suffix = "" if not existing or existing.endswith("\n") else "\n"
            atomic_write_text(exclude, existing + suffix + line + "\n")
    return {"repository_id": repository_id, "path": os.fspath(resolved)}


def _remote_url(repository: Path, remote: str) -> str:
    result = git(repository, "remote", "get-url", remote, check=False)
    if result.returncode:
        raise ValidationError(f"Code repository has no {remote!r} remote")
    return result.stdout.strip()


def _object_bytes(repository: Path, commit: str, path: str) -> bytes | None:
    result = subprocess.run(
        ["git", "-C", os.fspath(repository), "show", f"{commit}:{path}"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    return result.stdout if result.returncode == 0 else None


def _file_evidence(repository: Path, commit: str, path: str) -> dict[str, Any] | None:
    content = _object_bytes(repository, commit, path)
    if content is None:
        return None
    return {"sha256": hashlib.sha256(content).hexdigest(), "size": len(content)}


def full_tree_digest(repository: Path, commit: str) -> tuple[str, int]:
    result = subprocess.run(
        ["git", "-C", os.fspath(repository), "ls-tree", "-r", "-z", "--full-tree", commit],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if result.returncode:
        raise GitOperationError(result.stderr.decode("utf-8", "replace").strip())
    digest = hashlib.sha256()
    count = 0
    for entry in result.stdout.split(b"\0"):
        if not entry:
            continue
        metadata, path_bytes = entry.split(b"\t", 1)
        mode, object_type, object_id = metadata.split(b" ", 2)
        path = path_bytes.decode("utf-8", "surrogateescape")
        if object_type == b"commit":
            # Gitlinks identify submodule content by commit rather than a blob.
            content = object_id
        else:
            content = _object_bytes(repository, commit, path)
            if content is None:
                raise GitOperationError(f"Unable to read tracked object {path} at {commit}")
        for part in (mode, object_type, object_id, path_bytes, hashlib.sha256(content).digest()):
            digest.update(len(part).to_bytes(8, "big"))
            digest.update(part)
        count += 1
    return digest.hexdigest(), count


def _changed_files(repository: Path, base: str, candidate: str) -> list[dict[str, Any]]:
    raw = git(repository, "diff", "--name-only", "-z", base, candidate).stdout
    paths = sorted(path for path in raw.split("\0") if path)
    return [
        {
            "path": path,
            "before": _file_evidence(repository, base, path),
            "after": _file_evidence(repository, candidate, path),
        }
        for path in paths
    ]


def create_code_snapshot(
    workspace: object,
    *,
    repository_id: str,
    remote: str,
    branch: str | None,
    base_commit: str | None,
    environment_snapshot_id: str,
) -> dict[str, Any]:
    record = repository_record(workspace, repository_id)
    repository = local_code_path(workspace, repository_id)
    if not (repository / ".git").exists():
        raise ValidationError(f"Code repository is not present at {repository}")
    status = git(repository, "status", "--porcelain").stdout.strip()
    if status:
        raise ValidationError("Product repository must be clean before submission")
    candidate_branch = branch or current_branch(repository)
    if not candidate_branch:
        raise ValidationError("Product repository must be on a named branch for submission")
    candidate_commit = git(repository, "rev-parse", "HEAD").stdout.strip()
    configured_url = _remote_url(repository, remote)
    if configured_url != record["clone_url"]:
        raise ValidationError(
            f"Remote {remote} locator does not match registry for {repository_id}"
        )
    remote_head = git(
        repository,
        "ls-remote",
        "--heads",
        remote,
        f"refs/heads/{candidate_branch}",
    ).stdout.strip()
    if not remote_head or remote_head.split()[0] != candidate_commit:
        raise ValidationError(
            "Candidate branch must be pushed and point at HEAD before submission"
        )
    git(repository, "fetch", remote, record["default_branch"])
    base = base_commit or git(
        repository,
        "merge-base",
        candidate_commit,
        f"refs/remotes/{remote}/{record['default_branch']}",
    ).stdout.strip()
    base = git(repository, "rev-parse", f"{base}^{{commit}}").stdout.strip()
    tree = git(repository, "rev-parse", f"{candidate_commit}^{{tree}}").stdout.strip()
    digest, file_count = full_tree_digest(repository, candidate_commit)
    payload: dict[str, Any] = {
        "schema_version": 1,
        "repository_id": repository_id,
        "repository_locator": record["clone_url"],
        "code_directory": record["code_directory"],
        "remote": remote,
        "branch": candidate_branch,
        "default_branch": record["default_branch"],
        "base_commit": base,
        "candidate_commit": candidate_commit,
        "git_tree": tree,
        "full_tree_sha256": digest,
        "file_count": file_count,
        "changed_files": _changed_files(repository, base, candidate_commit),
        "environment_snapshot_id": environment_snapshot_id,
        "captured_at": format_time(utc_now()),
    }
    snapshot_id = content_id("code", payload)
    payload["snapshot_id"] = snapshot_id
    path = Path(getattr(workspace, "root")) / "code-snapshots" / f"{snapshot_id}.json"
    if not path.exists():
        write_json(path, payload)
    return payload


def _read_code_snapshot(workspace: object, snapshot_id: str) -> dict[str, Any]:
    validate_safe_id(snapshot_id, "code snapshot id")
    path = Path(getattr(workspace, "root")) / "code-snapshots" / f"{snapshot_id}.json"
    snapshot = read_json(path)
    payload = dict(snapshot)
    embedded_id = payload.pop("snapshot_id", None)
    expected = content_id("code", payload)
    if embedded_id != snapshot_id or expected != snapshot_id or path.stem != snapshot_id:
        raise CodeSnapshotMismatchError("Code snapshot content address is invalid")
    return snapshot


def verify_code_snapshot(workspace: object, snapshot_id: str) -> dict[str, Any]:
    snapshot = _read_code_snapshot(workspace, snapshot_id)
    repository = _snapshot_code_path(workspace, snapshot)
    actual_commit = git(repository, "rev-parse", "HEAD").stdout.strip()
    actual_tree = git(repository, "rev-parse", "HEAD^{tree}").stdout.strip()
    digest, count = full_tree_digest(repository, actual_commit)
    mismatches: list[str] = []
    dirty = git(repository, "status", "--porcelain").stdout.strip()
    if dirty:
        mismatches.append("product checkout has uncommitted or untracked changes")
    if actual_commit != snapshot["candidate_commit"]:
        mismatches.append(f"commit expected {snapshot['candidate_commit']}, got {actual_commit}")
    if actual_tree != snapshot["git_tree"]:
        mismatches.append(f"tree expected {snapshot['git_tree']}, got {actual_tree}")
    if digest != snapshot["full_tree_sha256"]:
        mismatches.append("full-tree SHA-256 differs")
    if count != snapshot["file_count"]:
        mismatches.append(f"file count expected {snapshot['file_count']}, got {count}")
    remote = str(snapshot["remote"])
    try:
        configured_url = _remote_url(repository, remote)
    except ValidationError as exc:
        mismatches.append(str(exc))
    else:
        if configured_url != snapshot["repository_locator"]:
            mismatches.append("configured remote locator differs")
        advertised = git(
            repository,
            "ls-remote",
            "--heads",
            remote,
            f"refs/heads/{snapshot['branch']}",
            check=False,
        )
        if advertised.returncode or not advertised.stdout.strip():
            mismatches.append("candidate branch is not advertised by its remote")
        elif advertised.stdout.split()[0] != snapshot["candidate_commit"]:
            mismatches.append("candidate branch moved after submission")
    if mismatches:
        raise CodeSnapshotMismatchError("; ".join(mismatches))
    return {
        "verified": True,
        "snapshot_id": snapshot_id,
        "repository_id": snapshot["repository_id"],
        "candidate_commit": actual_commit,
        "git_tree": actual_tree,
    }


def snapshot_file_bytes(workspace: object, snapshot_id: str, path: str) -> bytes:
    snapshot = _read_code_snapshot(workspace, snapshot_id)
    repository = _snapshot_code_path(workspace, snapshot)
    content = _object_bytes(repository, str(snapshot["candidate_commit"]), path)
    if content is None:
        raise ValidationError(f"Code reference is not tracked by the candidate: {path}")
    return content


def integrate_code_snapshot(
    workspace: object,
    snapshot_id: str,
    *,
    actor_id: str,
    retries: int = 5,
) -> dict[str, Any]:
    """Merge a verified candidate into its product default branch exactly once."""

    verify_code_snapshot(workspace, snapshot_id)
    snapshot = _read_code_snapshot(workspace, snapshot_id)
    repository = _snapshot_code_path(workspace, snapshot)
    remote = str(snapshot["remote"])
    default_branch = str(snapshot["default_branch"])
    candidate = str(snapshot["candidate_commit"])
    last_error = ""
    for _ in range(retries):
        git(repository, "fetch", "--prune", remote, default_branch)
        target = remote_ref(remote, default_branch)
        already = git(
            repository,
            "merge-base",
            "--is-ancestor",
            candidate,
            target,
            check=False,
        )
        if already.returncode == 0:
            return {
                "integrated": True,
                "already_integrated": True,
                "repository_id": snapshot["repository_id"],
                "default_branch": default_branch,
                "candidate_commit": candidate,
                "integration_commit": git(repository, "rev-parse", target).stdout.strip(),
            }
        candidate_contains_target = git(
            repository,
            "merge-base",
            "--is-ancestor",
            target,
            candidate,
            check=False,
        )
        if candidate_contains_target.returncode != 0:
            from .errors import MergeConflictError

            raise MergeConflictError(
                "Product default branch advanced after the candidate base; "
                "the combined tree has not been reviewed. Rebase, retest, and submit a new revision."
            )
        with temporary_worktree(repository, target) as tree:
            merge = git(
                tree,
                "merge",
                "--no-ff",
                candidate,
                "-m",
                f"Integrate reviewed Prompt Factory candidate {snapshot_id}",
                check=False,
                env=commit_environment(actor_id),
            )
            if merge.returncode:
                conflicts = git(
                    tree, "diff", "--name-only", "--diff-filter=U", check=False
                ).stdout.splitlines()
                git(tree, "merge", "--abort", check=False)
                from .errors import MergeConflictError

                raise MergeConflictError(
                    "Reviewed product candidate conflicts with the current default branch: "
                    + ", ".join(conflicts)
                )
            integration_commit = git(tree, "rev-parse", "HEAD").stdout.strip()
            integration_tree = git(tree, "rev-parse", "HEAD^{tree}").stdout.strip()
            if integration_tree != snapshot["git_tree"]:
                raise CodeSnapshotMismatchError(
                    "Integration tree differs from the exact reviewed candidate tree"
                )
            pushed = git(
                tree,
                "push",
                remote,
                f"HEAD:refs/heads/{default_branch}",
                check=False,
            )
            if pushed.returncode == 0:
                return {
                    "integrated": True,
                    "already_integrated": False,
                    "repository_id": snapshot["repository_id"],
                    "default_branch": default_branch,
                    "candidate_commit": candidate,
                    "integration_commit": integration_commit,
                    "integration_tree": integration_tree,
                }
            last_error = pushed.stderr.strip() or pushed.stdout.strip()
    raise GitOperationError(
        f"Unable to integrate reviewed code after {retries} attempts: {last_error}"
    )


def _find_review(workspace: object, review_id: str) -> dict[str, Any]:
    validate_safe_id(review_id, "review id")
    root = Path(getattr(workspace, "root"))
    for state in ("pending", "mandatory", "resolved"):
        path = root / "reviews" / state / f"{review_id}.json"
        if path.exists():
            return read_json(path)
    raise ValidationError(f"Unknown review id: {review_id}")


def prepare_review_code(workspace: object, review_id: str) -> dict[str, Any]:
    review = _find_review(workspace, review_id)
    snapshot_id = review.get("code_snapshot_id")
    if not snapshot_id:
        return {"review_id": review_id, "code_required": False, "prepared": True}
    snapshot = _read_code_snapshot(workspace, str(snapshot_id))
    repository_id = str(snapshot["repository_id"])
    repository = _snapshot_code_path(workspace, snapshot)
    locator = str(snapshot["repository_locator"])
    if not (repository / ".git").exists():
        if repository.exists() and any(repository.iterdir()):
            raise ValidationError(f"Code checkout path is non-empty: {repository}")
        repository.parent.mkdir(parents=True, exist_ok=True)
        git(repository.parent, "clone", locator, os.fspath(repository))
    remote = str(snapshot["remote"])
    remote_result = git(repository, "remote", "get-url", remote, check=False)
    if remote_result.returncode:
        git(repository, "remote", "add", remote, locator)
    elif remote_result.stdout.strip() != locator:
        raise ValidationError(f"Existing {remote} remote does not match the submitted locator")
    git(repository, "fetch", "--prune", remote, str(snapshot["branch"]))
    advertised = git(
        repository,
        "ls-remote",
        "--heads",
        remote,
        f"refs/heads/{snapshot['branch']}",
    ).stdout.strip()
    if not advertised or advertised.split()[0] != snapshot["candidate_commit"]:
        raise CodeSnapshotMismatchError(
            "Submitted branch no longer advertises the recorded candidate commit"
        )
    git(repository, "checkout", "--detach", str(snapshot["candidate_commit"]))
    result = verify_code_snapshot(workspace, str(snapshot_id))
    return {"review_id": review_id, "prepared": True, **result}
