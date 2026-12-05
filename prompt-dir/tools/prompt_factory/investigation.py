"""Human-led investigation packets and durable failure resolutions."""

from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from .coordination import _find_prompt_ledger, _render_repo_status
from .environment import capture_environment
from .errors import ClaimConflictError, ValidationError
from .events import append_event, list_events
from .gitops import commit_all, fetch, git, push_state, remote_ref, temporary_worktree
from .prompts import validate_prompt_ledgers
from .reviews import list_reviews
from .util import format_time, read_json, utc_now, validate_safe_id, write_json
from .workspace import Workspace


RESOLUTIONS = {"retry", "revise", "keep-failed"}


def _failed_records(workspace: Workspace, item_id: str) -> list[dict[str, Any]]:
    directory = workspace.prompt_dir / "failure-ledger"
    records = [
        read_json(path)
        for path in sorted(directory.glob("*.json"))
        if read_json(path).get("item_id") == item_id
    ]
    return sorted(records, key=lambda record: str(record.get("failed_at", "")))


def list_failed_items(workspace: Workspace) -> list[dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {}
    for task in workspace.todo.records():
        if task.status == "failed":
            records[task.id] = {
                "item_id": task.id,
                "item_type": "task",
                "path": task.file,
                "name": task.name,
                "wbs": task.wbs,
                "status": task.status,
            }
    for path in sorted((workspace.prompt_dir / "ledger").glob("*.json")):
        prompt = read_json(path)
        if prompt.get("status") == "failed":
            records[str(prompt["prompt_id"])] = {
                "item_id": str(prompt["prompt_id"]),
                "item_type": "prompt",
                "path": str(prompt["prompt_path"]),
                "name": Path(str(prompt["prompt_path"])).stem,
                "wbs": str(prompt.get("wbs", "")),
                "status": "failed",
            }
    for item_id, record in records.items():
        failures = _failed_records(workspace, item_id)
        record["failure_count"] = len(failures)
        record["latest_failure"] = failures[-1] if failures else None
        record["active_investigation"] = any(
            request.get("source_item_id") == item_id
            and request.get("status", "unprocessed") not in {"failed", "processed"}
            for path in (workspace.prompt_dir / "reprocess").glob("*.json")
            for request in [read_json(path)]
        )
    return sorted(records.values(), key=lambda r: (str(r.get("wbs", "")), r["item_id"]))


def _context_references(workspace: Workspace, item_id: str) -> dict[str, Any]:
    task = next((item for item in workspace.todo.records() if item.id == item_id), None)
    if task is None:
        return {"dependencies": None, "context_ledgers": [], "decisions": [], "graph_records": []}
    dependencies = workspace.dependencies.records().get(task.id)
    prerequisite_ids = sorted(
        set(
            dependencies.hard_dependency
            + dependencies.coordination_dependency
            + dependencies.integration_dependency
        )
    ) if dependencies else []
    ledger_paths = [workspace.root / "context-ledger" / f"{task.id}.json"]
    ledger_paths.extend(workspace.root / "context-ledger" / f"{item}.json" for item in prerequisite_ids)
    ledgers = [read_json(path) for path in ledger_paths if path.exists()]
    decisions: list[dict[str, Any]] = []
    for directory, field in (
        ("technology-decisions", "technology_decision_ids"),
        ("design-decisions", "design_decision_ids"),
    ):
        for record_id in sorted({str(value) for ledger in ledgers for value in ledger.get(field, [])}):
            safe_record_id = validate_safe_id(record_id, "decision record id")
            path = workspace.root / directory / f"{safe_record_id}.json"
            if path.exists():
                decisions.append(read_json(path))
    graph_records = []
    for record_id in sorted({str(value) for ledger in ledgers for value in ledger.get("graph_record_ids", [])}):
        safe_record_id = validate_safe_id(record_id, "graph record id")
        path = workspace.root / "graph-records" / f"{safe_record_id}.json"
        if path.exists():
            graph_records.append(read_json(path))
    return {
        "dependencies": dependencies.as_dict() if dependencies else None,
        "context_ledgers": ledgers,
        "decisions": decisions,
        "graph_records": graph_records,
    }


def prepare_investigation(workspace: Workspace, item_id: str) -> dict[str, Any]:
    """Assemble a self-contained, read-only context bundle for the dialogue agent."""

    validate_prompt_ledgers(workspace)
    item = next((r for r in list_failed_items(workspace) if r["item_id"] == item_id), None)
    if item is None:
        raise ValidationError(f"No failed task or prompt exists for {item_id}")
    target = workspace.root / str(item["path"])
    if not target.is_file():
        raise ValidationError(f"Failed work artifact is missing: {item['path']}")
    target_text = target.read_text(encoding="utf-8")
    prompt_ancestors: list[dict[str, Any]] = []
    wbs = str(item.get("wbs", ""))
    if item["item_type"] == "task" and wbs:
        for path in sorted((workspace.prompt_dir / "ledger").glob("*.json")):
            prompt = read_json(path)
            prefix = str(prompt.get("wbs", ""))
            if prefix and (wbs == prefix or wbs.startswith(prefix + ".")):
                prompt_path = workspace.root / str(prompt["prompt_path"])
                prompt_ancestors.append(
                    {"ledger": prompt, "content": prompt_path.read_text(encoding="utf-8") if prompt_path.is_file() else None}
                )
        prompt_ancestors.sort(key=lambda value: len(str(value["ledger"].get("wbs", ""))))
    failures = _failed_records(workspace, item_id)
    related_review_ids = {str(record["review_id"]) for record in failures if record.get("review_id")}
    related_reviews: list[dict[str, Any]] = []
    for review in list_reviews(workspace):
        if review.get("item_id") != item_id and str(review.get("review_id")) not in related_review_ids:
            continue
        enriched = dict(review)
        report_path = review.get("review_report_json_path")
        if report_path:
            safe_report_path = Path(str(report_path))
            if safe_report_path.is_absolute() or ".." in safe_report_path.parts:
                raise ValidationError("Review report path escapes the coordination repository")
            resolved_report_path = (workspace.root / safe_report_path).resolve()
            try:
                resolved_report_path.relative_to(workspace.root)
            except ValueError as exc:
                raise ValidationError("Review report path escapes the coordination repository") from exc
            if resolved_report_path.is_file():
                enriched["report"] = read_json(resolved_report_path)
        related_reviews.append(enriched)
    referenced_snapshots = sorted(
        {
            str(identifier)
            for record in failures
            for identifier in [record.get("environment_snapshot_id")]
            if identifier
        }
    )
    snapshots = []
    for snapshot_id in referenced_snapshots:
        path = workspace.root / "environment-snapshots" / f"{snapshot_id}.json"
        if path.is_file():
            snapshots.append(read_json(path))
    return {
        "schema_version": 1,
        "item": item,
        "role_path": workspace.relative(workspace.prompt_dir / "agents" / "roles" / "investigation.md"),
        "role_definition": (workspace.prompt_dir / "agents" / "roles" / "investigation.md").read_text(encoding="utf-8"),
        "task_or_prompt": {"path": item["path"], "content": target_text},
        "prompt_ancestors": prompt_ancestors,
        "project_context": _context_references(workspace, item_id),
        "failures": failures,
        "reviews": related_reviews,
        "environment_snapshots": snapshots,
        "events": [
            event
            for event in list_events(workspace)
            if event.get("item_id") == item_id
            or str(event.get("review_id")) in related_review_ids
        ],
        "discussion_protocol": [
            "Discuss this failed task or prompt with the human; keep the conversation focused on this item.",
            "Explain the failure evidence in plain language and ask targeted questions where the cause is uncertain.",
            "Compare the failure with the original requirement, task, dependency context, review findings, and prior attempts.",
            "Agree on retry, revise, or keep-failed. Do not edit product code or silently change the task.",
            "After the conversation, record a concise investigation summary and the human-approved resolution with pf-investigate resolve.",
        ],
    }


def resolve_investigation(
    workspace: Workspace,
    *,
    item_id: str,
    agent_id: str,
    human_id: str,
    resolution: str,
    summary: str,
    instructions: str | None = None,
    now: datetime | None = None,
    retries: int = 5,
) -> dict[str, Any]:
    """Publish a human-approved investigation summary and recovery decision."""

    validate_safe_id(agent_id, "investigation agent id")
    validate_safe_id(human_id, "human id")
    if resolution not in RESOLUTIONS:
        raise ValidationError(f"Resolution must be one of: {', '.join(sorted(RESOLUTIONS))}")
    if not summary.strip():
        raise ValidationError("An investigation summary is required")
    if resolution == "revise" and not (instructions and instructions.strip()):
        raise ValidationError("A revision request requires actionable instructions")
    last_error = ""
    for _ in range(retries):
        moment = now or utc_now()
        fetch(workspace.root, workspace.remote, workspace.coordination_branch)
        start = remote_ref(workspace.remote, workspace.coordination_branch)
        with temporary_worktree(workspace.root, start) as tree:
            current = Workspace(tree)
            item = next((r for r in list_failed_items(current) if r["item_id"] == item_id), None)
            if item is None:
                raise ValidationError(f"No failed task or prompt exists for {item_id}")
            if current.find_lock(item_id) is not None:
                raise ClaimConflictError("Failed work has an active lease; wait for it to expire or be released")
            if item["active_investigation"]:
                raise ClaimConflictError("A reprocessing request for this failed item is already active")
            case_id = f"investigation-{uuid.uuid4()}"
            environment_id, _ = capture_environment(
                current,
                phase="investigation-resolution",
                captured_at=moment,
                coordination_commit=git(tree, "rev-parse", "HEAD").stdout.strip(),
                local_config_path=workspace.local_config_path,
            )
            case = {
                "schema_version": 1,
                "case_id": case_id,
                "item_id": item_id,
                "item_type": item["item_type"],
                "item_path": item["path"],
                "investigation_agent_id": agent_id,
                "human_id": human_id,
                "resolution": resolution,
                "summary": summary.strip(),
                "instructions": instructions.strip() if instructions else None,
                "environment_snapshot_id": environment_id,
                "failure_records": [
                    str(path.relative_to(current.root).as_posix())
                    for path in sorted((current.prompt_dir / "failure-ledger").glob("*.json"))
                    if read_json(path).get("item_id") == item_id
                ],
                "created_at": format_time(moment),
            }
            write_json(current.root / "investigations" / "cases" / f"{case_id}.json", case)
            if resolution == "retry":
                _set_failed_item_status(current, item, "unprocessed")
            elif resolution == "revise":
                request_id = f"{item_id}-{case_id}"
                request = {
                    "schema_version": 1,
                    "request_id": request_id,
                    "status": "unprocessed",
                    "item_id": item_id,
                    "source_item_id": item_id,
                    "source_type": item["item_type"],
                    "source_path": item["path"],
                    "investigation_case_id": case_id,
                    "requested_by": human_id,
                    "investigation_agent_id": agent_id,
                    "instructions": instructions.strip(),
                    "summary": summary.strip(),
                    "created_at": format_time(moment),
                }
                write_json(current.prompt_dir / "reprocess" / f"{request_id}.json", request)
            append_event(
                current,
                "investigation-resolved",
                actor_id=agent_id,
                item_id=item_id,
                details={"case_id": case_id, "human_id": human_id, "resolution": resolution},
                created_at=moment,
            )
            _render_repo_status(current)
            commit = commit_all(tree, f"Record investigation {case_id}: {resolution}", agent_id)
            pushed = push_state(tree, remote=workspace.remote, commit=commit, branch=workspace.coordination_branch)
            if pushed.returncode == 0:
                return {**case, "coordination_commit": commit}
            last_error = pushed.stderr.strip() or pushed.stdout.strip()
    raise ClaimConflictError(f"Unable to publish investigation resolution after {retries} attempts: {last_error}")


def _set_failed_item_status(workspace: Workspace, item: dict[str, Any], status: str) -> None:
    if item["item_type"] == "task":
        workspace.set_task_status(str(item["item_id"]), status)
    else:
        ledger_path = _find_prompt_ledger(workspace, str(item["item_id"]))
        raw = read_json(ledger_path)
        raw["status"] = status
        write_json(ledger_path, raw)
