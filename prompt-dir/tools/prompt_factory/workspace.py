"""Workspace layout, initialization, and local configuration."""

from __future__ import annotations

import os
import platform
import socket
import subprocess
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Iterable

from .dependencies import DependencyRecord, DependencyStore, validate_hard_cycles
from .errors import GitOperationError, ValidationError
from .templates import (
    AGENT_LOAD_REQUIREMENTS,
    DEDICATED_TOOLS,
    INSTRUCTIONS,
    PROMPT_INSTRUCTIONS,
    ROLE_FILES,
    TOOL_WRAPPER,
    dedicated_tool_wrapper,
)
from .ui_assets import CSS as UI_CSS, HTML as UI_HTML, JS as UI_JS
from .todo import TaskRecord, TodoLedger
from .util import (
    atomic_write_text,
    format_time,
    read_json,
    relative_path,
    utc_now,
    validate_safe_id,
    write_json,
)


CONFIG_NAME = ".prompt-factory.json"
LOCAL_CONFIG_NAME = ".prompt-factory.local.json"


def _run(command: list[str], cwd: Path, *, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        command,
        cwd=cwd,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if check and result.returncode:
        detail = result.stderr.strip() or result.stdout.strip()
        raise GitOperationError(f"Command failed ({' '.join(command)}): {detail}")
    return result


def _append_unique(path: Path, lines: Iterable[str]) -> None:
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    existing_lines = set(existing.splitlines())
    additions = [line for line in lines if line not in existing_lines]
    if not additions:
        return
    content = existing
    if content and not content.endswith("\n"):
        content += "\n"
    content += "\n".join(additions) + "\n"
    atomic_write_text(path, content)


class Workspace:
    def __init__(self, root: Path):
        self.root = root.resolve()
        config_path = self.root / CONFIG_NAME
        raw = read_json(config_path)
        if raw.get("schema_version") != 1:
            raise ValidationError(f"Unsupported workspace schema in {config_path}")
        self.config = raw
        configured_prompt_dir = Path(raw["prompt_dir"])
        self.prompt_dir = (
            configured_prompt_dir
            if configured_prompt_dir.is_absolute()
            else self.root / configured_prompt_dir
        ).resolve()
        try:
            self.prompt_dir.relative_to(self.root)
        except ValueError as exc:
            raise ValidationError(
                "prompt-dir must be inside working-dir so coordination changes are atomic"
            ) from exc
        self.coordination_branch = str(raw["coordination_branch"])
        self.remote = str(raw["remote"])
        self.lock_ttl_seconds = int(raw["lock_ttl_seconds"])
        if self.lock_ttl_seconds <= 0:
            raise ValidationError("lock_ttl_seconds must be positive")
        review_policy = raw.get("review_policy", {})
        self.review_minimum_capability_tier = str(
            review_policy.get("minimum_capability_tier", "high")
        )

    @property
    def todo(self) -> TodoLedger:
        return TodoLedger(self.root / "todo.md")

    @property
    def dependencies(self) -> DependencyStore:
        return DependencyStore(self.root / "prerequisites", self.root / "prerequisites.json")

    @property
    def local_config_path(self) -> Path:
        return self.root / LOCAL_CONFIG_NAME

    def code_dir(self) -> Path:
        raw = read_json(self.local_config_path) if self.local_config_path.exists() else {}
        mappings = raw.get("code_workspaces", {})
        primary = mappings.get("primary") if isinstance(mappings, dict) else None
        if isinstance(primary, dict) and primary.get("path"):
            configured = primary["path"]
        elif raw.get("code_dir"):
            configured = raw["code_dir"]
        else:
            registry = read_json(self.root / "code-repositories.json")
            configured = registry.get("repositories", {}).get("primary", {}).get(
                "code_directory", "code"
            )
        value = Path(configured)
        return (value if value.is_absolute() else self.root / value).resolve()

    def task_path(self, record: TaskRecord) -> Path:
        return self.root / record.file

    def task_lock_path(self, task_id: str) -> Path:
        return self.root / "processing" / f"{task_id}.json"

    def prompt_lock_path(self, prompt_id: str) -> Path:
        return self.prompt_dir / "processing" / f"{prompt_id}.json"

    def generic_lock_path(self, item_id: str) -> Path:
        return self.root / "processing" / f"{item_id}.json"

    def find_lock(self, item_id: str) -> Path | None:
        candidates = [
            self.task_lock_path(item_id),
            self.prompt_lock_path(item_id),
            self.generic_lock_path(item_id),
        ]
        seen: set[Path] = set()
        for candidate in candidates:
            if candidate in seen:
                continue
            seen.add(candidate)
            if candidate.exists():
                return candidate
        return None

    def relative(self, path: Path) -> str:
        return relative_path(self.root, path)

    def add_task(
        self,
        *,
        name: str,
        description: str,
        wbs: str,
        filename: str,
        task_id: str | None = None,
        hard: Iterable[str] = (),
        coordination: Iterable[str] = (),
        integration: Iterable[str] = (),
    ) -> TaskRecord:
        task_id = validate_safe_id(task_id or str(uuid.uuid4()), "task id")
        if "/" in filename or "\\" in filename:
            raise ValidationError("Task filename must not contain directory separators")
        if not filename.endswith(".md"):
            filename += ".md"
        record = TaskRecord(
            id=task_id,
            wbs=wbs,
            name=name,
            file=f"work/{filename}",
            status="unprocessed",
        )
        desired_dependencies = DependencyRecord(
            task_id=task_id,
            hard_dependency=tuple(sorted(set(hard))),
            coordination_dependency=tuple(sorted(set(coordination))),
            integration_dependency=tuple(sorted(set(integration))),
        )
        task_path = self.task_path(record)
        if task_path.exists():
            try:
                existing = self.todo.get(task_id)
            except ValidationError:
                existing = None
            current_dependencies = self.dependencies.records().get(task_id)
            if existing == record and current_dependencies == desired_dependencies:
                return record
            raise ValidationError(f"Task file already exists with different data: {task_path}")
        self.todo.add(record)
        body = description.rstrip() + "\n"
        atomic_write_text(
            task_path,
            f"task_id: {task_id} | status: unprocessed | wbs: {wbs}\n"
            f"name: {name}\n\n{body}",
        )
        context_path = self.root / "context-ledger" / f"{task_id}.json"
        write_json(
            context_path,
            {
                "schema_version": 1,
                "task_id": task_id,
                "status": "unprocessed",
                "summary": [],
                "technology_decision_ids": [],
                "design_decision_ids": [],
                "graph_record_ids": [],
                "metadata": {},
            },
        )
        self.dependencies.put(desired_dependencies)
        self.dependencies.render_aggregate(self.todo.records())
        return record

    def set_task_status(self, task_id: str, status: str) -> TaskRecord:
        record = self.todo.set_status(task_id, status)
        path = self.task_path(record)
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        if not lines or not lines[0].startswith("task_id: "):
            raise ValidationError(f"Task file has no managed header: {path}")
        lines[0] = f"task_id: {record.id} | status: {status} | wbs: {record.wbs}\n"
        atomic_write_text(path, "".join(lines))
        return record

    def set_dependencies(
        self,
        task_id: str,
        *,
        hard: Iterable[str] = (),
        coordination: Iterable[str] = (),
        integration: Iterable[str] = (),
    ) -> DependencyRecord:
        self.todo.get(task_id)
        record = DependencyRecord(
            task_id=task_id,
            hard_dependency=tuple(hard),
            coordination_dependency=tuple(coordination),
            integration_dependency=tuple(integration),
        )
        self.dependencies.put(record)
        self.dependencies.render_aggregate(self.todo.records())
        return record

    def edit_task(
        self,
        task_id: str,
        *,
        name: str,
        description: str,
        wbs: str,
        hard: Iterable[str] = (),
        coordination: Iterable[str] = (),
        integration: Iterable[str] = (),
    ) -> TaskRecord:
        """Edit an unclaimed task's decomposition metadata, never its status."""

        current = self.todo.get(task_id)
        if current.status != "unprocessed":
            raise ValidationError(
                f"Only unprocessed tasks can be edited in the GUI; {task_id} is {current.status}"
            )
        if self.find_lock(task_id):
            raise ValidationError(f"Task {task_id} has a processing lock and cannot be edited")
        if not name.strip() or "\n" in name or "\r" in name:
            raise ValidationError("Task name must be a non-empty single-line value")
        if not wbs.strip() or "\n" in wbs or "\r" in wbs:
            raise ValidationError("Task WBS must be a non-empty single-line value")
        if not description.strip():
            raise ValidationError("Task description cannot be empty")
        if len(description.encode("utf-8")) > 2_000_000:
            raise ValidationError("Task description exceeds the 2 MB limit")

        replacement = TaskRecord(
            id=current.id,
            wbs=wbs.strip(),
            name=name.strip(),
            file=current.file,
            status=current.status,
        )
        desired = DependencyRecord(
            task_id=task_id,
            hard_dependency=tuple(sorted(set(hard))),
            coordination_dependency=tuple(sorted(set(coordination))),
            integration_dependency=tuple(sorted(set(integration))),
        )
        known_ids = {task.id for task in self.todo.records()}
        for dependency_id in (
            desired.hard_dependency
            + desired.coordination_dependency
            + desired.integration_dependency
        ):
            if dependency_id not in known_ids:
                raise ValidationError(f"Unknown prerequisite task: {dependency_id}")
        dependency_records = self.dependencies.records()
        dependency_records[task_id] = desired
        validate_hard_cycles(dependency_records)

        path = self.task_path(current)
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        if len(lines) < 2 or not lines[0].startswith("task_id: ") or not lines[1].startswith("name: "):
            raise ValidationError(f"Task file has malformed managed headers: {current.file}")
        expected = f"task_id: {task_id} | status: unprocessed | wbs: {current.wbs}"
        if lines[0].rstrip("\r\n") != expected:
            raise ValidationError(f"Task header disagrees with todo.md for {task_id}")
        new_text = (
            f"task_id: {task_id} | status: unprocessed | wbs: {replacement.wbs}\n"
            f"name: {replacement.name}\n\n{description.rstrip()}\n"
        )

        self.todo.replace(replacement)
        atomic_write_text(path, new_text)
        self.dependencies.put(desired)
        self.dependencies.render_aggregate(self.todo.records())
        return replacement

    def render_graph_database(self) -> None:
        records: dict[str, object] = {}
        for path in sorted((self.root / "graph-records").glob("*.json")):
            raw = read_json(path)
            record_id = raw.get("id")
            if not isinstance(record_id, str):
                raise ValidationError(f"Graph record has no string id: {path}")
            if record_id != path.stem:
                raise ValidationError(
                    f"Graph record filename {path.stem} does not match id {record_id}"
                )
            if record_id in records:
                raise ValidationError(f"Duplicate graph record id: {record_id}")
            records[record_id] = raw
        write_json(self.root / "graph-database.json", records)

    def refresh_ui_assets(self) -> list[str]:
        """Replace the workspace's generated dashboard files with this version."""

        assets = {
            "index.html": UI_HTML,
            "styles.css": UI_CSS,
            "app.js": UI_JS,
        }
        for filename, content in assets.items():
            atomic_write_text(self.root / "ui" / filename, content)
        return [f"ui/{filename}" for filename in assets]

    def refresh_runtime(self) -> list[str]:
        """Copy this checkout's deterministic runtime into the workspace."""

        source_directory = Path(__file__).resolve().parent
        runtime_directory = self.prompt_dir / "tools" / "prompt_factory"
        runtime_directory.mkdir(parents=True, exist_ok=True)
        updated: list[str] = []
        for source in sorted(source_directory.glob("*.py")):
            target = runtime_directory / source.name
            atomic_write_text(target, source.read_text(encoding="utf-8"))
            updated.append(self.relative(target))
        return updated

    def create_agent_record(
        self,
        agent_id: str,
        role: str,
        item_id: str,
        created_at: datetime,
        environment_snapshot_id: str | None = None,
        runtime_metadata: dict[str, object] | None = None,
    ) -> Path:
        validate_safe_id(agent_id, "agent id")
        path = self.prompt_dir / "agents" / "runs" / f"{agent_id}.json"
        if path.exists():
            existing = read_json(path)
            if existing.get("item_id") != item_id:
                raise ValidationError(f"Agent id is already assigned: {agent_id}")
            return path
        write_json(
            path,
            {
                "schema_version": 1,
                "agent_id": agent_id,
                "role": role,
                "item_id": item_id,
                "created_at": format_time(created_at),
                "environment_snapshot_id": environment_snapshot_id,
                "runtime": {
                    "hostname": socket.gethostname(),
                    "platform": platform.platform(),
                    "python": sys.version.split()[0],
                    **(runtime_metadata or {}),
                },
            },
        )
        return path


def initialize_workspace(
    root: Path,
    *,
    prompt_dir: Path | None = None,
    code_dir: Path | None = None,
    coordination_branch: str = "main",
    remote: str = "origin",
    lock_ttl_seconds: int = 21_600,
) -> Workspace:
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    validate_safe_id(coordination_branch.replace("/", "-"), "coordination branch")
    if lock_ttl_seconds <= 0:
        raise ValidationError("lock_ttl_seconds must be positive")

    if prompt_dir is None:
        resolved_prompt_dir = root / "prompt-dir"
    else:
        resolved_prompt_dir = (prompt_dir if prompt_dir.is_absolute() else root / prompt_dir).resolve()
    try:
        prompt_relative = resolved_prompt_dir.relative_to(root).as_posix()
    except ValueError as exc:
        raise ValidationError(
            "prompt-dir must be within working-dir because it belongs to the coordination repo"
        ) from exc

    resolved_code_dir = (
        (root / "code")
        if code_dir is None
        else (code_dir if code_dir.is_absolute() else root / code_dir).resolve()
    )
    if resolved_code_dir == root:
        raise ValidationError("code-dir must be a repository separate from working-dir")
    try:
        root.relative_to(resolved_code_dir)
    except ValueError:
        pass
    else:
        raise ValidationError("code-dir cannot be an ancestor of working-dir")
    try:
        resolved_code_dir.relative_to(resolved_prompt_dir)
    except ValueError:
        pass
    else:
        raise ValidationError("code-dir cannot be nested inside prompt-dir")

    if not (root / ".git").exists():
        _run(["git", "init", "-b", coordination_branch], root)
    else:
        top = _run(["git", "rev-parse", "--show-toplevel"], root).stdout.strip()
        if Path(top).resolve() != root:
            raise ValidationError(f"working-dir is not the Git repository root: {root}")

    config = {
        "schema_version": 1,
        "prompt_dir": prompt_relative,
        "coordination_branch": coordination_branch,
        "remote": remote,
        "lock_ttl_seconds": lock_ttl_seconds,
        "review_policy": {
            "minimum_capability_tier": "high",
            "producer_must_differ": True,
        },
    }
    config_path = root / CONFIG_NAME
    if config_path.exists() and read_json(config_path) != config:
        raise ValidationError(f"Workspace already has different configuration: {config_path}")
    write_json(config_path, config)
    local_config_path = root / LOCAL_CONFIG_NAME
    local_config = read_json(local_config_path) if local_config_path.exists() else {}
    local_config.update(
        {
            "schema_version": 2,
            "code_dir": os.fspath(resolved_code_dir),
            "code_workspaces": {
                **local_config.get("code_workspaces", {}),
                "primary": {"path": os.fspath(resolved_code_dir)},
            },
        }
    )
    write_json(local_config_path, local_config)

    ignore_lines = [f"/{LOCAL_CONFIG_NAME}", "/processing_records/", "/STOP_AGENT_LOOP"]
    try:
        code_relative = resolved_code_dir.relative_to(root).as_posix()
    except ValueError:
        code_relative = ""
    if code_relative:
        ignore_lines.append(f"/{code_relative.rstrip('/')}/")
    _append_unique(root / ".gitignore", ignore_lines)
    _append_unique(
        root / ".gitattributes",
        [
            "todo.md merge=union",
            "prerequisites.json merge=prompt-factory-generated",
            f"{prompt_relative}/repo-status.md merge=prompt-factory-generated",
            "graph-database.json merge=prompt-factory-generated",
            "technology-decisions.json merge=prompt-factory-generated",
            "design-decisions.json merge=prompt-factory-generated",
        ],
    )

    directories = [
        root / "work",
        root / "architecture-plans",
        root / "processing",
        root / "lock-history",
        root / "context-ledger",
        root / "prerequisites",
        root / "technology-decisions",
        root / "design-decisions",
        root / "graph-records",
        root / "environment-snapshots",
        root / "code-snapshots",
        root / "events",
        root / "investigations" / "cases",
        root / "reviews" / "pending",
        root / "reviews" / "mandatory",
        root / "reviews" / "resolved",
        root / "reviews" / "processing",
        root / "reviews" / "lock-history",
        root / "reviews" / "reports",
        root / "ui",
        resolved_prompt_dir / "agents" / "roles",
        resolved_prompt_dir / "agents" / "runs",
        resolved_prompt_dir / "prompts",
        resolved_prompt_dir / "prompts" / "level-1",
        resolved_prompt_dir / "prompts" / "level-2",
        resolved_prompt_dir / "processing",
        resolved_prompt_dir / "failure-ledger",
        resolved_prompt_dir / "ledger",
        resolved_prompt_dir / "reprocess",
        resolved_prompt_dir / "tools",
    ]
    for directory in directories:
        directory.mkdir(parents=True, exist_ok=True)
        keep = directory / ".gitkeep"
        if not any(directory.iterdir()):
            atomic_write_text(keep, "")

    if not (root / "instructions.md").exists():
        atomic_write_text(root / "instructions.md", INSTRUCTIONS)
    if not (root / "agent-load-requirements.md").exists():
        atomic_write_text(root / "agent-load-requirements.md", AGENT_LOAD_REQUIREMENTS)
    if not (resolved_prompt_dir / "prompt-instructions.md").exists():
        atomic_write_text(resolved_prompt_dir / "prompt-instructions.md", PROMPT_INSTRUCTIONS)
    for filename, content in ROLE_FILES.items():
        role_path = resolved_prompt_dir / "agents" / "roles" / filename
        if not role_path.exists():
            atomic_write_text(role_path, content)
    wrapper = resolved_prompt_dir / "tools" / "prompt-factory"
    atomic_write_text(wrapper, TOOL_WRAPPER, executable=True)
    for filename, command in DEDICATED_TOOLS.items():
        atomic_write_text(
            resolved_prompt_dir / "tools" / filename,
            dedicated_tool_wrapper(command),
            executable=True,
        )
    runtime_directory = resolved_prompt_dir / "tools" / "prompt_factory"
    runtime_directory.mkdir(parents=True, exist_ok=True)
    source_directory = Path(__file__).resolve().parent
    for source in sorted(source_directory.glob("*.py")):
        atomic_write_text(
            runtime_directory / source.name,
            source.read_text(encoding="utf-8"),
        )

    todo = TodoLedger(root / "todo.md")
    todo.initialize()
    store = DependencyStore(root / "prerequisites", root / "prerequisites.json")
    store.initialize()
    for path, initial in (
        (root / "graph-database.json", {}),
        (root / "technology-decisions.json", []),
        (root / "design-decisions.json", []),
        (
            root / "code-repositories.json",
            {
                "schema_version": 1,
                "repositories": {
                    "primary": {
                        "repository_id": "primary",
                        "clone_url": None,
                        "default_branch": "main",
                        "code_directory": "code",
                    }
                },
            },
        ),
        (resolved_prompt_dir / "repo-status.md", None),
    ):
        if path.exists():
            continue
        if initial is None:
            atomic_write_text(
                path,
                f"# Repository Status\n\nCoordination branch: `{coordination_branch}`\n\n"
                "Active work branches are generated from current lock records.\n",
            )
        else:
            write_json(path, initial)

    for path, content in (
        (root / "ui" / "index.html", UI_HTML),
        (root / "ui" / "styles.css", UI_CSS),
        (root / "ui" / "app.js", UI_JS),
    ):
        if not path.exists():
            atomic_write_text(path, content)

    _initialize_code_repository(resolved_code_dir)
    return Workspace(root)


def _initialize_code_repository(code_dir: Path) -> None:
    code_dir.mkdir(parents=True, exist_ok=True)
    entries = list(code_dir.iterdir())
    if (code_dir / ".git").exists():
        return
    if entries:
        raise ValidationError(
            f"code-dir is non-empty but is not a Git repository: {code_dir}"
        )
    _run(["git", "init", "-b", "main"], code_dir)

