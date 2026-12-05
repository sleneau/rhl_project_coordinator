"""Deterministic next-work selection."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .dependencies import DependencyRecord, dependency_reasons, validate_hard_cycles
from .errors import ValidationError
from .todo import TaskRecord, wbs_key
from .util import STATUS_VALUES, parse_time, read_json, validate_safe_id
from .workspace import Workspace


@dataclass(frozen=True)
class Selection:
    result: str
    kind: str | None = None
    item_id: str | None = None
    path: str | None = None
    role_path: str | None = None
    status: str | None = None
    reclaim: bool = False
    reasons: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["reasons"] = list(self.reasons)
        return value


def path_id(prefix: str, relative_path: str) -> str:
    digest = hashlib.sha256(relative_path.encode("utf-8")).hexdigest()[:24]
    return f"{prefix}-{digest}"


def _role(workspace: Workspace, name: str) -> str:
    return workspace.relative(workspace.prompt_dir / "agents" / "roles" / f"{name}.md")


def _expired_lock(workspace: Workspace, item_id: str, now: datetime) -> bool:
    lock_path = workspace.find_lock(item_id)
    if lock_path is None:
        return False
    lock = read_json(lock_path)
    return parse_time(lock["expires_at"]) <= now


def _prompt_records(workspace: Workspace) -> list[tuple[Path, dict[str, Any]]]:
    result: list[tuple[Path, dict[str, Any]]] = []
    for path in sorted((workspace.prompt_dir / "ledger").glob("*.json")):
        raw = read_json(path)
        required = {"prompt_id", "prompt_path", "prompt_type", "status", "wbs"}
        if not required.issubset(raw):
            raise ValidationError(f"Malformed prompt ledger: {path}")
        validate_safe_id(str(raw["prompt_id"]), "prompt id")
        if raw["prompt_type"] not in {"level-1", "level-2"}:
            raise ValidationError(f"Invalid prompt type in {path}: {raw['prompt_type']}")
        if raw["status"] not in STATUS_VALUES:
            raise ValidationError(f"Invalid prompt status in {path}: {raw['status']}")
        prompt_path = (workspace.root / str(raw["prompt_path"])).resolve()
        try:
            prompt_path.relative_to((workspace.prompt_dir / "prompts").resolve())
        except ValueError as exc:
            raise ValidationError(
                f"Prompt ledger path escapes the managed prompt directory: {path}"
            ) from exc
        result.append((path, raw))
    return result


def _parallel_components(records: dict[str, DependencyRecord]) -> dict[str, set[str]]:
    graph: dict[str, set[str]] = {task_id: set() for task_id in records}
    for task_id, record in records.items():
        graph.setdefault(task_id, set()).update(record.coordination_dependency)
        graph.setdefault(task_id, set()).update(record.integration_dependency)
        for dependency in graph[task_id]:
            graph.setdefault(dependency, set())

    index = 0
    indices: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    components: dict[str, set[str]] = {}

    def connect(node: str) -> None:
        nonlocal index
        indices[node] = index
        low[node] = index
        index += 1
        stack.append(node)
        on_stack.add(node)
        for child in sorted(graph[node]):
            if child not in indices:
                connect(child)
                low[node] = min(low[node], low[child])
            elif child in on_stack:
                low[node] = min(low[node], indices[child])
        if low[node] == indices[node]:
            component: set[str] = set()
            while True:
                child = stack.pop()
                on_stack.remove(child)
                component.add(child)
                if child == node:
                    break
            if len(component) > 1:
                for child in component:
                    components[child] = component

    for node in sorted(graph):
        if node not in indices:
            connect(node)
    return components


def select_next(
    workspace: Workspace,
    *,
    now: datetime,
    return_only_failed: bool = False,
) -> Selection:
    for filename in ("run-commit-failed", "resolve-merge-and-commit"):
        path = workspace.root / filename
        if path.exists():
            return Selection(
                result="work",
                kind="recovery",
                item_id=path_id("recovery", filename),
                path=filename,
                role_path=_role(workspace, "refactor"),
                status="failed",
            )

    reprocess_directory = workspace.prompt_dir / "reprocess"
    reprocess_paths = []
    for path in (reprocess_directory.iterdir() if reprocess_directory.exists() else ()):
        if not path.is_file() or path.name.startswith("."):
            continue
        if path.suffix == ".json" and read_json(path).get("status") in {"failed", "processed"}:
            continue
        reprocess_paths.append(path)
    reprocess_paths.sort()
    for path in reprocess_paths:
        relative = workspace.relative(path)
        item_id = path_id("reprocess", relative)
        lock_path = workspace.find_lock(item_id)
        if lock_path is None or _expired_lock(workspace, item_id, now):
            return Selection(
                result="work",
                kind="reprocess",
                item_id=item_id,
                path=relative,
                role_path=_role(workspace, "refactor"),
                status="processing" if lock_path else "unprocessed",
                reclaim=lock_path is not None,
            )

    prompts = _prompt_records(workspace)
    tasks = workspace.todo.records()
    task_by_id = {task.id: task for task in tasks}
    prompt_ids = {str(prompt["prompt_id"]) for _, prompt in prompts}
    collisions = prompt_ids.intersection(task_by_id)
    if collisions:
        raise ValidationError(
            "Prompt and task ids must be globally unique; collisions: "
            + ", ".join(sorted(collisions))
        )

    if return_only_failed:
        failed: list[Selection] = []
        for _, prompt in prompts:
            if prompt["status"] == "failed":
                lock = workspace.find_lock(prompt["prompt_id"])
                if lock is not None and not _expired_lock(
                    workspace, prompt["prompt_id"], now
                ):
                    continue
                failed.append(
                    Selection(
                        result="work",
                        kind="failed-prompt",
                        item_id=prompt["prompt_id"],
                        path=prompt["prompt_path"],
                        role_path=_role(workspace, "investigation"),
                        status="failed",
                    )
                )
        for task in tasks:
            if task.status == "failed":
                lock = workspace.find_lock(task.id)
                if lock is not None and not _expired_lock(workspace, task.id, now):
                    continue
                failed.append(
                    Selection(
                        result="work",
                        kind="failed-task",
                        item_id=task.id,
                        path=task.file,
                        role_path=_role(workspace, "investigation"),
                        status="failed",
                    )
                )
        if not failed:
            return Selection(result="no-work", reasons=("no failed items",))
        return sorted(failed, key=lambda item: (item.kind or "", item.path or ""))[0]

    for prompt_type in ("level-1", "level-2"):
        matching = [
            prompt
            for _, prompt in prompts
            if prompt["prompt_type"] == prompt_type
            and (
                prompt["status"] == "unprocessed"
                or (
                    prompt["status"] == "processing"
                    and _expired_lock(workspace, prompt["prompt_id"], now)
                )
            )
        ]
        matching.sort(
            key=lambda item: (wbs_key(str(item["wbs"])), str(item["prompt_path"]))
        )
        if matching:
            prompt = matching[0]
            return Selection(
                result="work",
                kind="prompt",
                item_id=prompt["prompt_id"],
                path=prompt["prompt_path"],
                role_path=_role(
                    workspace,
                    "architecture"
                    if prompt["prompt_type"] == "level-1"
                    else "decomposition",
                ),
                status=prompt["status"],
                reclaim=prompt["status"] == "processing",
            )

    dependency_records = workspace.dependencies.records()
    validate_hard_cycles(dependency_records)
    parallel_components = _parallel_components(dependency_records)
    blocked: list[str] = []
    eligible: list[TaskRecord] = []
    for task in tasks:
        if task.status == "processing":
            lock_path = workspace.find_lock(task.id)
            if lock_path is None:
                blocked.append(f"{task.id}: processing without a lock")
            elif _expired_lock(workspace, task.id, now):
                eligible.append(task)
            continue
        if task.status == "failed":
            blocked.append(f"{task.id}: failed and requires investigation")
            continue
        if task.status != "unprocessed":
            continue
        reasons = dependency_reasons(task, task_by_id, dependency_records)
        component = parallel_components.get(task.id)
        unprocessed_component = {
            member
            for member in (component or ())
            if member in task_by_id and task_by_id[member].status == "unprocessed"
        }
        if component and unprocessed_component and task.id == min(unprocessed_component):
            # Bootstrap a coordination/integration SCC. Once this member is
            # processing, every other member can satisfy its parallel edge.
            reasons = [
                reason
                for reason in reasons
                if not any(member in reason for member in component if member != task.id)
            ]
        if reasons:
            blocked.append(f"{task.id}: " + "; ".join(reasons))
        else:
            eligible.append(task)

    if eligible:
        task = sorted(eligible, key=lambda item: (wbs_key(item.wbs), item.file, item.id))[0]
        return Selection(
            result="work",
            kind="task",
            item_id=task.id,
            path=task.file,
            role_path=_role(workspace, "coding"),
            status=task.status,
            reclaim=task.status == "processing",
        )

    unfinished_prompts = [p for _, p in prompts if p["status"] != "processed"]
    unfinished_tasks = [task for task in tasks if task.status != "processed"]
    if unfinished_prompts or unfinished_tasks or reprocess_paths:
        return Selection(result="blocked", reasons=tuple(blocked or ["work is in progress"]))
    return Selection(result="no-work")

