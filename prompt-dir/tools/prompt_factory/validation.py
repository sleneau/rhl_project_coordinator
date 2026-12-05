"""Workspace-wide invariant validation shared by CLI and submission."""

from __future__ import annotations

from .dependencies import validate_hard_cycles
from .decisions import list_decisions
from .errors import ValidationError
from .prompts import validate_prompt_ledgers
from .reviews import list_reviews
from .util import content_id, read_json
from .workspace import Workspace


def validate_workspace(workspace: Workspace) -> dict[str, object]:
    tasks = workspace.todo.records()
    task_ids = {task.id for task in tasks}
    if len(task_ids) != len(tasks):
        raise ValidationError("Duplicate task ids in todo.md")
    dependencies = workspace.dependencies.records()
    validate_hard_cycles(dependencies)
    for task in tasks:
        path = workspace.task_path(task)
        if not path.exists():
            raise ValidationError(f"Missing task file: {task.file}")
        first_line = path.read_text(encoding="utf-8").splitlines()[0]
        expected = f"task_id: {task.id} | status: {task.status} | wbs: {task.wbs}"
        if first_line != expected:
            raise ValidationError(
                f"Task header disagrees with todo.md for {task.id}: {first_line!r}"
            )
        if task.id not in dependencies:
            raise ValidationError(f"Missing dependency record for task {task.id}")
    expected_dependency_aggregate = workspace.dependencies.aggregate(tasks)
    actual_dependency_aggregate = read_json(workspace.dependencies.aggregate_path)
    if actual_dependency_aggregate != expected_dependency_aggregate:
        raise ValidationError("Generated prerequisites.json is stale; run repair")
    prompt_count = validate_prompt_ledgers(workspace)
    reviews = list_reviews(workspace)
    technology_decisions = list_decisions(workspace, "technology")
    design_decisions = list_decisions(workspace, "design")
    for kind, records in (("technology", technology_decisions), ("design", design_decisions)):
        aggregate_path = workspace.root / f"{kind}-decisions.json"
        if read_json(aggregate_path) != records:
            raise ValidationError(f"Generated {aggregate_path.name} is stale; run repair")
    graph_records: dict[str, object] = {}
    for path in sorted((workspace.root / "graph-records").glob("*.json")):
        record = read_json(path)
        record_id = record.get("id")
        if not isinstance(record_id, str) or record_id != path.stem or record_id in graph_records:
            raise ValidationError(f"Malformed or duplicate graph record: {path}")
        graph_records[record_id] = record
    if read_json(workspace.root / "graph-database.json") != graph_records:
        raise ValidationError("Generated graph-database.json is stale; run repair")
    snapshot_counts: dict[str, int] = {}
    for directory, prefix in (
        ("environment-snapshots", "env"),
        ("code-snapshots", "code"),
    ):
        count = 0
        for path in sorted((workspace.root / directory).glob("*.json")):
            record = read_json(path)
            snapshot_id = record.pop("snapshot_id", None)
            expected = content_id(prefix, record)
            if snapshot_id != expected or path.stem != expected:
                raise ValidationError(f"Content-addressed snapshot was altered: {path}")
            count += 1
        snapshot_counts[prefix] = count
    for review in reviews:
        if review.get("status") not in {"processing", "reviewed", "processed", "failed"}:
            raise ValidationError(f"Invalid review status in {review['review_id']}")
        snapshot_id = review.get("code_snapshot_id")
        if snapshot_id and not (workspace.root / "code-snapshots" / f"{snapshot_id}.json").exists():
            raise ValidationError(f"Review {review['review_id']} references a missing code snapshot")
    return {
        "valid": True,
        "task_count": len(tasks),
        "dependency_record_count": len(dependencies),
        "prompt_count": prompt_count,
        "review_count": len(reviews),
        "technology_decision_count": len(technology_decisions),
        "design_decision_count": len(design_decisions),
        "environment_snapshot_count": snapshot_counts["env"],
        "code_snapshot_count": snapshot_counts["code"],
        "code_dir": str(workspace.code_dir()),
    }


def inspect_workspace(workspace: Workspace) -> dict[str, object]:
    """Return UI-friendly diagnostics without stopping at the first bad area."""

    diagnostics: list[dict[str, str]] = []

    def add(code: str, category: str, message: str, location: str, action: str) -> None:
        diagnostics.append({
            "code": code,
            "severity": "error",
            "category": category,
            "message": message,
            "location": location,
            "suggested_action": action,
        })

    try:
        tasks = workspace.todo.records()
    except Exception as exc:
        tasks = []
        add(
            getattr(exc, "error_code", "PF_TASK_LEDGER_INVALID"),
            "task-ledger",
            str(exc),
            "todo.md",
            "Fix the malformed or conflicting task block. Repair only rebuilds derived indexes; it cannot infer authoritative task data.",
        )

    try:
        dependencies = workspace.dependencies.records()
    except Exception as exc:
        dependencies = {}
        add(
            getattr(exc, "error_code", "PF_DEPENDENCY_RECORD_INVALID"),
            "dependencies",
            str(exc),
            "prerequisites/",
            "Correct the referenced per-task prerequisite JSON, then run Validate again.",
        )

    task_by_id = {task.id: task for task in tasks}
    for task in tasks:
        path = workspace.root / task.file
        if not path.is_file():
            add("PF_TASK_FILE_MISSING", "task", f"Task file is missing: {task.file}", task.file,
                "Restore the task file from Git or use the task editor only if its authoritative ledger record is intact.")
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
            expected = f"task_id: {task.id} | status: {task.status} | wbs: {task.wbs}"
            if not lines or lines[0] != expected:
                add("PF_TASK_HEADER_MISMATCH", "task", "Task header disagrees with todo.md.", task.file,
                    "Use the task editor for an unprocessed task, or restore the header to match todo.md. Status must be changed by workflow tools.")
        except (OSError, UnicodeError) as exc:
            add("PF_TASK_FILE_UNREADABLE", "task", str(exc), task.file,
                "Restore a readable UTF-8 task file, then validate again.")

    for task_id, record in dependencies.items():
        if task_id not in task_by_id:
            add("PF_UNKNOWN_DEPENDENCY_OWNER", "dependencies", f"Prerequisite record references unknown task {task_id}.", f"prerequisites/{task_id}.json",
                "Restore the task record or remove the orphaned prerequisite record after confirming it is not needed.")
        for field in ("hard_dependency", "coordination_dependency", "integration_dependency"):
            for dependency_id in getattr(record, field):
                if dependency_id not in task_by_id:
                    add("PF_DEPENDENCY_TARGET_MISSING", "dependencies", f"{task_id} references missing task {dependency_id} ({field}).", f"prerequisites/{task_id}.json",
                        "Create the prerequisite task or edit this task's dependency list to reference an existing task ID.")
    try:
        validate_hard_cycles(dependencies)
    except Exception as exc:
        add("PF_HARD_DEPENDENCY_CYCLE", "dependencies", str(exc), "prerequisites/",
            "Edit one or more task dependency lists to break the hard-dependency cycle.")
    try:
        expected = workspace.dependencies.aggregate(tasks)
    except Exception:
        expected = None
    if expected is not None:
        try:
            actual = read_json(workspace.dependencies.aggregate_path)
        except Exception:
            actual = None
        if actual != expected:
            add("PF_GENERATED_INDEX_STALE", "generated-index", "Generated prerequisites.json is missing or does not match the per-task dependency records.", "prerequisites.json",
                "Use Repair generated indexes, then run Validate again. This rebuilds derived data only.")

    try:
        validate_prompt_ledgers(workspace)
    except Exception as exc:
        add(getattr(exc, "error_code", "PF_PROMPT_LEDGER_INVALID"), "prompts", str(exc), "prompt-dir/ledger/",
            "Compare the prompt file's first two lines and body with its ledger entry. Re-ingest through the Prompts view when the prompt should be intentionally revised.")
    try:
        list_reviews(workspace)
    except Exception as exc:
        add(getattr(exc, "error_code", "PF_REVIEW_RECORD_INVALID"), "reviews", str(exc), "reviews/",
            "Restore or correct the review record; do not remove mandatory review markers until a human decision is recorded.")
    for kind in ("technology", "design"):
        try:
            records = list_decisions(workspace, kind)
        except Exception as exc:
            add(getattr(exc, "error_code", "PF_DECISION_RECORD_INVALID"), "decisions", str(exc), f"{kind}-decisions/",
                "Correct the append-only decision record and preserve its stable decision ID.")
            continue
        try:
            aggregate = read_json(workspace.root / f"{kind}-decisions.json")
        except Exception:
            aggregate = None
        if aggregate != records:
            add("PF_GENERATED_INDEX_STALE", "generated-index", f"Generated {kind}-decisions.json is missing or does not match the sharded decision records.", f"{kind}-decisions.json",
                "Use Repair generated indexes, then run Validate again. This rebuilds derived data only.")

    for directory, prefix in (("environment-snapshots", "env"), ("code-snapshots", "code")):
        for path in sorted((workspace.root / directory).glob("*.json")):
            try:
                record = read_json(path)
                snapshot_id = record.pop("snapshot_id", None)
                if snapshot_id != content_id(prefix, record) or path.stem != snapshot_id:
                    raise ValidationError("Snapshot content does not match its content-addressed ID")
            except Exception as exc:
                add(getattr(exc, "error_code", "PF_SNAPSHOT_INVALID"), "snapshots", str(exc), f"{directory}/{path.name}",
                    "Restore the immutable snapshot from Git; snapshots should not be edited in place.")

    graph_records: dict[str, object] = {}
    try:
        for path in sorted((workspace.root / "graph-records").glob("*.json")):
            record = read_json(path)
            record_id = record.get("id")
            if not isinstance(record_id, str) or record_id != path.stem or record_id in graph_records:
                raise ValidationError(f"Malformed or duplicate graph record: {path}")
            graph_records[record_id] = record
    except Exception as exc:
        add(getattr(exc, "error_code", "PF_GRAPH_RECORD_INVALID"), "graph-records", str(exc), "graph-records/",
            "Correct the sharded graph record; the aggregate can then be rebuilt safely.")
    else:
        try:
            graph_aggregate = read_json(workspace.root / "graph-database.json")
        except Exception:
            graph_aggregate = None
        if graph_aggregate != graph_records:
            add("PF_GENERATED_INDEX_STALE", "generated-index", "Generated graph-database.json is missing or does not match sharded graph records.", "graph-database.json",
                "Use Repair generated indexes, then run Validate again. This rebuilds derived data only.")

    try:
        summary = validate_workspace(workspace)
    except Exception as exc:
        message = str(exc)
        if not any(item["message"] == message or (item["category"] == "generated-index" and "stale" in message.lower()) for item in diagnostics):
            add(getattr(exc, "error_code", "PF_VALIDATION"), "workspace", message, "workspace",
                "Review the affected record and its suggested fix, then run Validate again.")
        summary = {"valid": False}
    return {
        "valid": not diagnostics and bool(summary.get("valid")),
        "summary": summary,
        "diagnostics": diagnostics,
        "repairable": any(item["category"] == "generated-index" for item in diagnostics),
    }
