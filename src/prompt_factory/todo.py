"""Parser and conflict-resistant renderer for the authoritative task ledger."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .errors import ValidationError
from .util import STATUS_VALUES, atomic_write_text, validate_safe_id


HEADER = "# Task Ledger\n\n<!-- prompt-factory:todo:v1 -->\n"
BLOCK_RE = re.compile(
    r"<!-- prompt-factory:task (?P<marker>[A-Za-z0-9._-]+) begin -->\n"
    r"(?P<body>.*?)"
    r"<!-- prompt-factory:task (?P=marker) end -->",
    re.DOTALL,
)
FIELD_RE = re.compile(r"^- (?P<key>[a-z_]+): (?P<value>.*)$")


@dataclass(frozen=True)
class TaskRecord:
    id: str
    wbs: str
    name: str
    file: str
    status: str = "unprocessed"

    def __post_init__(self) -> None:
        validate_safe_id(self.id, "task id")
        if self.status not in STATUS_VALUES:
            raise ValidationError(f"Invalid task status {self.status!r}")
        task_path = PurePosixPath(self.file)
        if (
            task_path.is_absolute()
            or not self.file.endswith(".md")
            or not task_path.parts
            or task_path.parts[0] != "work"
            or ".." in task_path.parts
        ):
            raise ValidationError(f"Task file must be work/<name>.md: {self.file}")
        if "\n" in self.wbs or "\n" in self.name:
            raise ValidationError("Task WBS and name must be single-line values")

    def as_dict(self) -> dict[str, str]:
        return {
            "id": self.id,
            "wbs": self.wbs,
            "name": self.name,
            "file": self.file,
            "status": self.status,
        }


def _encode(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _decode(value: str, path: Path) -> str:
    try:
        decoded = json.loads(value)
    except json.JSONDecodeError as exc:
        raise ValidationError(f"Invalid task-ledger string in {path}: {value}") from exc
    if not isinstance(decoded, str):
        raise ValidationError(f"Task-ledger value must be a string in {path}: {value}")
    return decoded


def render_block(record: TaskRecord) -> str:
    return (
        f"<!-- prompt-factory:task {record.id} begin -->\n"
        f"- id: {_encode(record.id)}\n"
        f"- wbs: {_encode(record.wbs)}\n"
        f"- name: {_encode(record.name)}\n"
        f"- file: {_encode(record.file)}\n"
        f"- status: {record.status}\n"
        f"<!-- prompt-factory:task {record.id} end -->\n"
    )


class TodoLedger:
    """The managed todo.md document.

    Blocks are independent merge units. The repository uses Git's union merge
    driver for this file, and completion canonicalizes it afterward.
    """

    def __init__(self, path: Path):
        self.path = path

    def initialize(self) -> None:
        if not self.path.exists():
            atomic_write_text(self.path, HEADER + "\n")

    def records(self) -> list[TaskRecord]:
        self.initialize()
        text = self.path.read_text(encoding="utf-8")
        found: dict[str, TaskRecord] = {}
        for match in BLOCK_RE.finditer(text):
            marker = match.group("marker")
            fields: dict[str, str] = {}
            for raw_line in match.group("body").splitlines():
                line = raw_line.strip()
                if not line:
                    continue
                field = FIELD_RE.fullmatch(line)
                if not field:
                    raise ValidationError(f"Malformed task-ledger line in {self.path}: {line}")
                fields[field.group("key")] = field.group("value")
            expected = {"id", "wbs", "name", "file", "status"}
            if set(fields) != expected:
                raise ValidationError(
                    f"Task block {marker} in {self.path} has fields {sorted(fields)}; "
                    f"expected {sorted(expected)}"
                )
            record = TaskRecord(
                id=_decode(fields["id"], self.path),
                wbs=_decode(fields["wbs"], self.path),
                name=_decode(fields["name"], self.path),
                file=_decode(fields["file"], self.path),
                status=fields["status"],
            )
            if marker != record.id:
                raise ValidationError(
                    f"Task marker {marker} does not match record id {record.id}"
                )
            previous = found.get(record.id)
            if previous is not None and previous != record:
                raise ValidationError(f"Conflicting duplicate task block: {record.id}")
            found[record.id] = record
        return sorted(found.values(), key=lambda item: (wbs_key(item.wbs), item.file, item.id))

    def get(self, task_id: str) -> TaskRecord:
        for record in self.records():
            if record.id == task_id:
                return record
        raise ValidationError(f"Unknown task id: {task_id}")

    def add(self, record: TaskRecord) -> None:
        existing = {item.id: item for item in self.records()}
        if record.id in existing:
            if existing[record.id] == record:
                return
            raise ValidationError(f"Task id already exists with different data: {record.id}")
        by_file = {item.file: item.id for item in existing.values()}
        if record.file in by_file:
            raise ValidationError(
                f"Task file {record.file} already belongs to task {by_file[record.file]}"
            )
        with self.path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(render_block(record) + "\n")

    def replace(self, record: TaskRecord) -> None:
        """Replace editable metadata while retaining the authoritative status."""

        current = self.get(record.id)
        if current.status != record.status:
            raise ValidationError("Task status may only change through workflow transitions")
        for other in self.records():
            if other.id != record.id and other.file == record.file:
                raise ValidationError(f"Task file {record.file} already belongs to {other.id}")
        text = self.path.read_text(encoding="utf-8")
        matches = [match for match in BLOCK_RE.finditer(text) if match.group("marker") == record.id]
        if len(matches) != 1:
            raise ValidationError(
                f"Expected exactly one block for {record.id}; found {len(matches)}"
            )
        match = matches[0]
        updated = text[: match.start()] + render_block(record).rstrip("\n") + text[match.end() :]
        atomic_write_text(self.path, updated)

    def set_status(self, task_id: str, status: str) -> TaskRecord:
        if status not in STATUS_VALUES:
            raise ValidationError(f"Invalid task status {status!r}")
        current = self.get(task_id)
        replacement = TaskRecord(
            id=current.id,
            wbs=current.wbs,
            name=current.name,
            file=current.file,
            status=status,
        )
        text = self.path.read_text(encoding="utf-8")
        matches = [m for m in BLOCK_RE.finditer(text) if m.group("marker") == task_id]
        if len(matches) != 1:
            raise ValidationError(
                f"Expected exactly one block for {task_id}; found {len(matches)}"
            )
        match = matches[0]
        updated = text[: match.start()] + render_block(replacement).rstrip("\n") + text[match.end() :]
        atomic_write_text(self.path, updated)
        return replacement

    def canonicalize(self) -> None:
        records = self.records()
        content = HEADER + "\n"
        if records:
            content += "\n".join(render_block(record).rstrip("\n") for record in records) + "\n"
        atomic_write_text(self.path, content)


def wbs_key(value: str) -> tuple[tuple[int, int | str], ...]:
    parts: list[tuple[int, int | str]] = []
    for component in re.split(r"[.\-/]", value):
        if component.isdigit():
            parts.append((0, int(component)))
        else:
            parts.append((1, component.casefold()))
    return tuple(parts)

