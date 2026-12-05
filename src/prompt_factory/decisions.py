"""Conflict-free decision records and generated aggregate views."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from .errors import ValidationError
from .util import format_time, read_json, utc_now, validate_safe_id, write_json


KINDS = {"technology", "design"}


def _directory(workspace: object, kind: str) -> Path:
    if kind not in KINDS:
        raise ValidationError(f"Invalid decision kind: {kind}")
    return Path(getattr(workspace, "root")) / f"{kind}-decisions"


def list_decisions(workspace: object, kind: str) -> list[dict[str, Any]]:
    records = [read_json(path) for path in sorted(_directory(workspace, kind).glob("*.json"))]
    for record in records:
        required = {"decision_id", "kind", "agent_id", "rule", "explanation"}
        if not required.issubset(record) or record["kind"] != kind:
            raise ValidationError(f"Malformed {kind} decision: {record}")
    return sorted(records, key=lambda r: (str(r["agent_id"]), str(r["decision_id"])))


def render_decisions(workspace: object, kind: str | None = None) -> None:
    kinds = [kind] if kind else sorted(KINDS)
    for current in kinds:
        write_json(
            Path(getattr(workspace, "root")) / f"{current}-decisions.json",
            list_decisions(workspace, current),
        )


def add_decision(
    workspace: object,
    *,
    kind: str,
    agent_id: str,
    rule: str,
    explanation: str,
    decision_id: str | None = None,
) -> dict[str, Any]:
    validate_safe_id(agent_id, "agent id")
    decision_id = validate_safe_id(decision_id or f"decision-{uuid.uuid4()}", "decision id")
    if not rule.strip() or not explanation.strip():
        raise ValidationError("Decision rule and explanation are required")
    path = _directory(workspace, kind) / f"{decision_id}.json"
    if path.exists():
        existing = read_json(path)
        semantic = {
            "kind": kind,
            "agent_id": agent_id,
            "rule": rule.strip(),
            "explanation": explanation.strip(),
        }
        if all(existing.get(key) == value for key, value in semantic.items()):
            return existing
        raise ValidationError(f"Decision id already exists: {decision_id}")
    record = {
        "schema_version": 1,
        "decision_id": decision_id,
        "id": decision_id,
        "kind": kind,
        "agent_id": agent_id,
        "rule": rule.strip(),
        "explanation": explanation.strip(),
        "created_at": format_time(utc_now()),
    }
    write_json(path, record)
    render_decisions(workspace, kind)
    return record
