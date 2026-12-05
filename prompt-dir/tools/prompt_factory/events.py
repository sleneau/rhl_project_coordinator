"""Append-only, conflict-free workflow events."""

from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from .util import format_time, read_json, utc_now, write_json


def append_event(
    workspace: object,
    event_type: str,
    *,
    actor_id: str,
    item_id: str | None = None,
    review_id: str | None = None,
    environment_snapshot_id: str | None = None,
    details: dict[str, Any] | None = None,
    created_at: datetime | None = None,
) -> dict[str, Any]:
    moment = created_at or utc_now()
    event_id = f"event-{format_time(moment).replace(':', '').replace('-', '')}-{uuid.uuid4()}"
    record = {
        "schema_version": 1,
        "event_id": event_id,
        "event_type": event_type,
        "created_at": format_time(moment),
        "actor_id": actor_id,
        "item_id": item_id,
        "review_id": review_id,
        "environment_snapshot_id": environment_snapshot_id,
        "details": details or {},
    }
    path = Path(getattr(workspace, "root")) / "events" / f"{event_id}.json"
    write_json(path, record)
    return record


def list_events(workspace: object) -> list[dict[str, Any]]:
    directory = Path(getattr(workspace, "root")) / "events"
    return [read_json(path) for path in sorted(directory.glob("*.json"))]
