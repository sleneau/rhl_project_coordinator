"""Conflict-resistant dependency records and aggregate compatibility view."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from .errors import ValidationError
from .todo import TaskRecord
from .util import read_json, validate_safe_id, write_json


DEPENDENCY_TYPES = (
    "hard_dependency",
    "coordination_dependency",
    "integration_dependency",
)


@dataclass(frozen=True)
class DependencyRecord:
    task_id: str
    hard_dependency: tuple[str, ...] = ()
    coordination_dependency: tuple[str, ...] = ()
    integration_dependency: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, object]:
        return {
            "schema_version": 1,
            "task_id": self.task_id,
            "prerequisites": {
                "hard_dependency": sorted(set(self.hard_dependency)),
                "coordination_dependency": sorted(set(self.coordination_dependency)),
                "integration_dependency": sorted(set(self.integration_dependency)),
            },
        }


class DependencyStore:
    def __init__(self, directory: Path, aggregate_path: Path):
        self.directory = directory
        self.aggregate_path = aggregate_path

    def initialize(self) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        if not self.aggregate_path.exists():
            write_json(self.aggregate_path, {})

    def put(self, record: DependencyRecord) -> None:
        self.initialize()
        validate_safe_id(record.task_id, "task id")
        all_ids = (
            record.hard_dependency
            + record.coordination_dependency
            + record.integration_dependency
        )
        for dependency_id in all_ids:
            validate_safe_id(dependency_id, "dependency task id")
            if dependency_id == record.task_id:
                raise ValidationError(f"Task {record.task_id} cannot depend on itself")
        write_json(self.directory / f"{record.task_id}.json", record.as_dict())

    def records(self) -> dict[str, DependencyRecord]:
        self.initialize()
        result: dict[str, DependencyRecord] = {}
        for path in sorted(self.directory.glob("*.json")):
            raw = read_json(path)
            try:
                prerequisites = raw["prerequisites"]
                record = DependencyRecord(
                    task_id=raw["task_id"],
                    hard_dependency=tuple(prerequisites["hard_dependency"]),
                    coordination_dependency=tuple(prerequisites["coordination_dependency"]),
                    integration_dependency=tuple(prerequisites["integration_dependency"]),
                )
            except (KeyError, TypeError) as exc:
                raise ValidationError(f"Malformed dependency record: {path}") from exc
            if record.task_id != path.stem:
                raise ValidationError(
                    f"Dependency filename {path.stem} does not match {record.task_id}"
                )
            result[record.task_id] = record
        return result

    def aggregate(self, tasks: Iterable[TaskRecord]) -> dict[str, object]:
        records = self.records()
        task_by_id = {task.id: task for task in tasks}
        dependents: dict[str, dict[str, list[str]]] = {
            task_id: {kind: [] for kind in DEPENDENCY_TYPES} for task_id in task_by_id
        }
        for task_id, record in records.items():
            if task_id not in task_by_id:
                raise ValidationError(f"Dependencies exist for unknown task {task_id}")
            for kind in DEPENDENCY_TYPES:
                for dependency_id in getattr(record, kind):
                    if dependency_id not in task_by_id:
                        raise ValidationError(
                            f"Task {task_id} references missing prerequisite {dependency_id}"
                        )
                    dependents[dependency_id][kind].append(task_id)

        aggregate: dict[str, object] = {}
        for task_id, task in sorted(task_by_id.items()):
            record = records.get(task_id, DependencyRecord(task_id=task_id))
            aggregate[task.file] = {
                "task_id": task_id,
                "prerequisites": {
                    kind: sorted(getattr(record, kind)) for kind in DEPENDENCY_TYPES
                },
                "dependents": {
                    kind: sorted(dependents[task_id][kind]) for kind in DEPENDENCY_TYPES
                },
            }
        return aggregate

    def render_aggregate(self, tasks: Iterable[TaskRecord]) -> None:
        write_json(self.aggregate_path, self.aggregate(tasks))


def dependency_reasons(
    task: TaskRecord,
    tasks: dict[str, TaskRecord],
    records: dict[str, DependencyRecord],
) -> list[str]:
    record = records.get(task.id, DependencyRecord(task_id=task.id))
    reasons: list[str] = []
    for dependency_id in record.hard_dependency:
        dependency = tasks.get(dependency_id)
        if dependency is None:
            reasons.append(f"missing hard dependency {dependency_id}")
        elif dependency.status != "processed":
            reasons.append(
                f"hard dependency {dependency_id} is {dependency.status}, expected processed"
            )
    for kind in ("coordination_dependency", "integration_dependency"):
        for dependency_id in getattr(record, kind):
            dependency = tasks.get(dependency_id)
            if dependency is None:
                reasons.append(f"missing {kind} {dependency_id}")
            elif dependency.status not in {"processing", "reviewed", "processed"}:
                reasons.append(
                    f"{kind} {dependency_id} is {dependency.status}, "
                    "expected processing, reviewed, or processed"
                )
    return reasons


def validate_hard_cycles(records: dict[str, DependencyRecord]) -> None:
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(task_id: str, trail: list[str]) -> None:
        if task_id in visiting:
            start = trail.index(task_id)
            cycle = trail[start:] + [task_id]
            raise ValidationError(f"Hard-dependency cycle: {' -> '.join(cycle)}")
        if task_id in visited:
            return
        visiting.add(task_id)
        record = records.get(task_id)
        if record:
            for dependency_id in record.hard_dependency:
                visit(dependency_id, trail + [dependency_id])
        visiting.remove(task_id)
        visited.add(task_id)

    for current in sorted(records):
        visit(current, [current])

