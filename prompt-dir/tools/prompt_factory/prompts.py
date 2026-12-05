"""Deterministic level-1/level-2 prompt ingestion and ledger maintenance."""

from __future__ import annotations

import hashlib
import re
import tempfile
import uuid
from pathlib import Path
from typing import Any, Iterable

from .environment import capture_environment
from .errors import ValidationError
from .events import append_event
from .todo import wbs_key
from .util import STATUS_VALUES, atomic_write_text, format_time, parse_time, read_json, utc_now, write_json


HEADER_ONE = re.compile(
    r"^prompt_id: (?P<id>[A-Za-z0-9][A-Za-z0-9._-]{0,127}) \| "
    r"version: (?P<version>[1-9][0-9]*) \| type: (?P<type>level-[12])$"
)
HEADER_TWO = re.compile(r"^ingested_at: (?P<timestamp>\S+)$")


def _body_digest(body: str) -> str:
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def parse_prompt(path: Path) -> dict[str, Any] | None:
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    lines = text.splitlines()
    if not lines or not HEADER_ONE.fullmatch(lines[0]):
        return None
    if len(lines) < 2 or not HEADER_TWO.fullmatch(lines[1]):
        raise ValidationError(f"Prompt has an invalid second header line: {path}")
    first = HEADER_ONE.fullmatch(lines[0])
    second = HEADER_TWO.fullmatch(lines[1])
    assert first is not None and second is not None
    body = "\n".join(lines[2:])
    if text.endswith("\n"):
        body += "\n"
    return {
        "prompt_id": first.group("id"),
        "version": int(first.group("version")),
        "prompt_type": first.group("type"),
        "ingested_at": second.group("timestamp"),
        "body": body,
        "body_sha256": _body_digest(body),
    }


def _ledgers(workspace: object) -> list[tuple[Path, dict[str, Any]]]:
    directory = Path(getattr(workspace, "prompt_dir")) / "ledger"
    return [(path, read_json(path)) for path in sorted(directory.glob("*.json"))]


def _next_wbs(workspace: object, prompt_type: str, parent_id: str | None) -> str:
    records = [raw for _, raw in _ledgers(workspace)]
    if prompt_type == "level-1":
        roots = [int(str(r["wbs"])) for r in records if r.get("prompt_type") == "level-1" and str(r.get("wbs", "")).isdigit()]
        return str(max(roots, default=0) + 1)
    if not parent_id:
        raise ValidationError("A level-2 prompt needs --parent-id or an explicit --wbs")
    parent = next((r for r in records if r.get("prompt_id") == parent_id), None)
    if parent is None or parent.get("prompt_type") != "level-1":
        raise ValidationError(f"Unknown level-1 parent prompt: {parent_id}")
    prefix = f"{parent['wbs']}."
    children: list[int] = []
    for record in records:
        value = str(record.get("wbs", ""))
        if record.get("parent_prompt_id") == parent_id and value.startswith(prefix):
            suffix = value[len(prefix) :]
            if suffix.isdigit():
                children.append(int(suffix))
    return f"{parent['wbs']}.{max(children, default=0) + 1}"


def _managed_destination(workspace: object, source: Path, prompt_type: str) -> Path:
    prompt_root = Path(getattr(workspace, "prompt_dir")) / "prompts"
    source = source.resolve()
    try:
        source.relative_to(prompt_root.resolve())
        return source
    except ValueError:
        return prompt_root / prompt_type / source.name


def ingest_file(
    workspace: object,
    source: Path,
    *,
    prompt_type: str | None = None,
    wbs: str | None = None,
    parent_id: str | None = None,
    prompt_id: str | None = None,
    reprocess: bool = False,
    source_key: str | None = None,
) -> dict[str, Any]:
    source = source.resolve()
    if not source.is_file():
        raise ValidationError(f"Prompt source is not a file: {source}")
    parsed = parse_prompt(source)
    if parsed:
        if prompt_type and prompt_type != parsed["prompt_type"]:
            raise ValidationError("Requested prompt type disagrees with the existing header")
        if prompt_id and prompt_id != parsed["prompt_id"]:
            raise ValidationError("Requested prompt id disagrees with the existing header")
        actual_type = str(parsed["prompt_type"])
        actual_id = str(parsed["prompt_id"])
        version = int(parsed["version"])
        body = str(parsed["body"])
        ingested_at = str(parsed["ingested_at"])
    else:
        actual_type = prompt_type or "level-1"
        if actual_type not in {"level-1", "level-2"}:
            raise ValidationError(f"Invalid prompt type: {actual_type}")
        actual_id = prompt_id or str(uuid.uuid4())
        version = 1
        body = source.read_text(encoding="utf-8").replace("\r\n", "\n")
        if not body.endswith("\n"):
            body += "\n"
        ingested_at = format_time(utc_now())

    destination = _managed_destination(workspace, source, actual_type)
    destination.parent.mkdir(parents=True, exist_ok=True)
    ledger_path = Path(getattr(workspace, "prompt_dir")) / "ledger" / f"{actual_id}.json"
    all_ledgers = _ledgers(workspace)
    normalized_source_key = source_key or source.name
    digest = _body_digest(body)
    prior_source = None
    if parsed is None and not prompt_id:
        prior_source = next(
            (
                raw
                for _, raw in all_ledgers
                if raw.get("source_key") == normalized_source_key
                and raw.get("prompt_type") == actual_type
            ),
            None,
        )
        if prior_source is not None:
            if prior_source.get("source_body_sha256") == digest and not reprocess:
                return {**prior_source, "result": "no-op"}
            if not reprocess:
                raise ValidationError(
                    "Prompt source changed after ingestion; use --reprocess to increment its version"
                )
            actual_id = str(prior_source["prompt_id"])
            ledger_path = Path(getattr(workspace, "prompt_dir")) / "ledger" / f"{actual_id}.json"
    duplicate = [raw for path, raw in all_ledgers if raw.get("prompt_id") == actual_id and path != ledger_path]
    if duplicate:
        raise ValidationError(f"Prompt id is duplicated in the ledger: {actual_id}")
    existing = read_json(ledger_path) if ledger_path.exists() else None
    if reprocess:
        if existing is None:
            raise ValidationError("Only an already-ingested prompt can be reprocessed")
        version = int(existing["version"]) + 1
        ingested_at = format_time(utc_now())
    root = Path(getattr(workspace, "root"))
    relative = destination.resolve().relative_to(root).as_posix()

    if existing:
        if not reprocess and int(existing["version"]) == version and existing["body_sha256"] != digest:
            raise ValidationError(
                "Prompt body changed without a version increment; reprocess it explicitly"
            )
        previous_path = root / str(existing["prompt_path"])
        if existing["prompt_path"] != relative and previous_path.exists():
            raise ValidationError(
                f"Prompt id {actual_id} is already present at {existing['prompt_path']}"
            )
        if (
            existing.get("body_sha256") == digest
            and int(existing.get("version", 0)) == version
            and existing.get("prompt_type") == actual_type
            and existing.get("prompt_path") == relative
            and destination.exists()
            and parse_prompt(destination)
            and not reprocess
        ):
            return {**existing, "result": "no-op"}

    if destination.exists() and destination != source:
        other = parse_prompt(destination)
        if not other or other["prompt_id"] != actual_id:
            raise ValidationError(f"Managed prompt destination already exists: {destination}")
    header = (
        f"prompt_id: {actual_id} | version: {version} | type: {actual_type}\n"
        f"ingested_at: {ingested_at}\n"
    )
    atomic_write_text(destination, header + body)
    environment_id, _ = capture_environment(workspace, phase="prompt-ingestion")
    assigned_wbs = wbs or (str(existing["wbs"]) if existing else _next_wbs(workspace, actual_type, parent_id))
    ledger = {
        "schema_version": 1,
        "prompt_id": actual_id,
        "prompt_path": relative,
        "prompt_type": actual_type,
        "version": version,
        "wbs": assigned_wbs,
        "parent_prompt_id": parent_id or (existing.get("parent_prompt_id") if existing else None),
        "status": "unprocessed" if reprocess else (existing.get("status", "unprocessed") if existing else "unprocessed"),
        "body_sha256": digest,
        "source_key": normalized_source_key if parsed is None else existing.get("source_key") if existing else None,
        "source_body_sha256": digest if parsed is None else existing.get("source_body_sha256") if existing else None,
        "ingested_at": ingested_at,
        "environment_snapshot_id": environment_id,
    }
    write_json(ledger_path, ledger)
    append_event(
        workspace,
        "prompt-reprocessed" if reprocess else "prompt-ingested",
        actor_id="prompt-ingestion-tool",
        item_id=actual_id,
        environment_snapshot_id=environment_id,
        details={
            "prompt_path": relative,
            "prompt_type": actual_type,
            "version": version,
            "wbs": assigned_wbs,
        },
    )
    return {**ledger, "result": "ingested" if existing is None else "updated"}


def ingest_content(
    workspace: object,
    *,
    filename: str,
    content: str,
    prompt_type: str = "level-1",
    parent_id: str | None = None,
    wbs: str | None = None,
    prompt_id: str | None = None,
    reprocess: bool = False,
) -> dict[str, Any]:
    """Ingest browser-supplied prompt text without trusting a client path."""

    safe_name = Path(filename).name.strip()
    if not safe_name or safe_name in {".", ".."}:
        raise ValidationError("Prompt filename must be a non-empty base name")
    if not safe_name.endswith(".md"):
        safe_name += ".md"
    if not content.strip():
        raise ValidationError("Prompt content cannot be empty")
    if len(content.encode("utf-8")) > 2_000_000:
        raise ValidationError("Prompt content exceeds the 2 MB limit")
    prompt_dir = Path(getattr(workspace, "prompt_dir"))
    with tempfile.TemporaryDirectory(prefix="pf-ui-ingest-", dir=prompt_dir) as temporary:
        source = Path(temporary) / safe_name
        atomic_write_text(source, content if content.endswith("\n") else content + "\n")
        return ingest_file(
            workspace,
            source,
            prompt_type=prompt_type,
            parent_id=parent_id,
            prompt_id=prompt_id,
            reprocess=reprocess,
            source_key=f"{prompt_type}/{parent_id or '_root'}/{safe_name}",
        )


def scan_prompts(
    workspace: object,
    directory: Path | None = None,
    *,
    prompt_type: str | None = None,
    parent_id: str | None = None,
    reprocess: bool = False,
) -> list[dict[str, Any]]:
    root = (directory or (Path(getattr(workspace, "prompt_dir")) / "prompts")).resolve()
    if not root.is_dir():
        raise ValidationError(f"Prompt scan path is not a directory: {root}")
    files = sorted(
        (path for path in root.rglob("*.md") if path.is_file()),
        key=lambda path: path.relative_to(root).as_posix(),
    )
    results: list[dict[str, Any]] = []
    for path in files:
        relative_key = path.relative_to(root).as_posix()
        results.append(
            ingest_file(
                workspace,
                path,
                prompt_type=prompt_type,
                parent_id=parent_id,
                source_key=relative_key,
                reprocess=reprocess,
            )
        )
    return results


def add_prompt(
    workspace: object,
    *,
    name: str,
    body: str,
    parent_id: str,
    wbs: str | None = None,
    prompt_id: str | None = None,
) -> dict[str, Any]:
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip(".-") or "prompt"
    target = Path(getattr(workspace, "prompt_dir")) / "prompts" / "level-2" / f"{safe_name}.md"
    if target.exists():
        parsed = parse_prompt(target)
        expected_body = body.rstrip() + "\n"
        if parsed and parsed["body"] == expected_body and (
            prompt_id is None or parsed["prompt_id"] == prompt_id
        ):
            return ingest_file(
                workspace,
                target,
                prompt_type="level-2",
                wbs=wbs,
                parent_id=parent_id,
                prompt_id=prompt_id,
            )
        raise ValidationError(f"Level-2 prompt filename already exists with different content: {target.name}")
    atomic_write_text(target, body.rstrip() + "\n")
    return ingest_file(
        workspace,
        target,
        prompt_type="level-2",
        wbs=wbs,
        parent_id=parent_id,
        prompt_id=prompt_id,
    )


def validate_prompt_ledgers(workspace: object) -> int:
    seen_paths: set[str] = set()
    seen_ids: set[str] = set()
    records = sorted((raw for _, raw in _ledgers(workspace)), key=lambda r: wbs_key(str(r["wbs"])))
    for raw in records:
        prompt_id = str(raw["prompt_id"])
        prompt_path = str(raw["prompt_path"])
        if raw.get("prompt_type") not in {"level-1", "level-2"}:
            raise ValidationError(f"Invalid prompt type in ledger: {prompt_id}")
        if raw.get("status") not in STATUS_VALUES:
            raise ValidationError(f"Invalid prompt status in ledger: {prompt_id}")
        if prompt_id in seen_ids or prompt_path in seen_paths:
            raise ValidationError("Prompt ledgers contain duplicate ids or paths")
        seen_ids.add(prompt_id)
        seen_paths.add(prompt_path)
        path = (Path(getattr(workspace, "root")) / prompt_path).resolve()
        try:
            path.relative_to((Path(getattr(workspace, "prompt_dir")) / "prompts").resolve())
        except ValueError as exc:
            raise ValidationError(
                f"Prompt ledger path escapes the managed prompt directory: {prompt_path}"
            ) from exc
        parsed = parse_prompt(path)
        if not parsed or parsed["prompt_id"] != prompt_id:
            raise ValidationError(f"Prompt header and ledger disagree: {prompt_path}")
        parse_time(str(parsed["ingested_at"]))
        if parsed["version"] != raw.get("version") or parsed["prompt_type"] != raw.get("prompt_type"):
            raise ValidationError(f"Prompt version/type and ledger disagree: {prompt_path}")
        if parsed["body_sha256"] != raw["body_sha256"]:
            raise ValidationError(f"Prompt body digest and ledger disagree: {prompt_path}")
    return len(records)
