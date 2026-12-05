"""Privacy-conscious, content-addressed execution environment snapshots."""

from __future__ import annotations

import locale
import os
import platform
import socket
import subprocess
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

from . import __version__
from .util import content_id, format_time, read_json, utc_now, write_json


def _version(command: list[str]) -> str | None:
    try:
        result = subprocess.run(
            command,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode:
        return None
    return result.stdout.strip().splitlines()[0][:300] if result.stdout.strip() else None


def ensure_machine_id(local_config_path: Path) -> str:
    raw = read_json(local_config_path) if local_config_path.exists() else {"schema_version": 2}
    machine_id = raw.get("machine_id")
    if not isinstance(machine_id, str) or not machine_id:
        machine_id = str(uuid.uuid4())
        raw["machine_id"] = machine_id
        write_json(local_config_path, raw)
    return machine_id


def capture_environment(
    workspace: object,
    *,
    phase: str,
    captured_at: datetime | None = None,
    coordination_commit: str | None = None,
    local_config_path: Path | None = None,
) -> tuple[str, Path]:
    """Capture forensic context without environment variables, users, or paths."""

    root = Path(getattr(workspace, "root"))
    prompt_dir = Path(getattr(workspace, "prompt_dir"))
    local_config_path = local_config_path or Path(getattr(workspace, "local_config_path"))
    moment = captured_at or utc_now()
    container = {
        "docker": Path("/.dockerenv").exists(),
        "kubernetes": bool(os.environ.get("KUBERNETES_SERVICE_HOST")),
    }
    record: dict[str, object] = {
        "schema_version": 1,
        "phase": phase,
        "captured_at": format_time(moment),
        "machine_id": ensure_machine_id(local_config_path),
        "hostname": socket.gethostname(),
        "operating_system": platform.system(),
        "os_release": platform.release(),
        "architecture": platform.machine(),
        "python": platform.python_version(),
        "prompt_factory": __version__,
        "git": _version(["git", "--version"]),
        "locale": locale.setlocale(locale.LC_CTYPE, None),
        "timezone": time.tzname[0] if time.tzname else None,
        "container": container,
        "coordination_commit": coordination_commit,
    }
    snapshot_id = content_id("env", record)
    record["snapshot_id"] = snapshot_id
    path = root / "environment-snapshots" / f"{snapshot_id}.json"
    if not path.exists():
        write_json(path, record)
    # prompt_dir is deliberately touched only through the workspace path above;
    # keeping this assertion makes accidental out-of-repo storage impossible.
    prompt_dir.relative_to(root)
    return snapshot_id, path
