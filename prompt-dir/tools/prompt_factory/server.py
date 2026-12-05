"""Loopback-only dashboard and narrow mutation API."""

from __future__ import annotations

import json
import hashlib
import secrets
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from .code_repository import snapshot_file_bytes
from .events import append_event, list_events
from .errors import ValidationError
from .investigation import (
    list_failed_items,
    prepare_investigation,
    resolve_investigation,
)
from .investigation_chat import available_investigation_agents, discuss_investigation
from .reviews import ReviewWorkflow, find_review, list_reviews
from .decisions import render_decisions
from .gitops import commit_environment, git
from .prompts import ingest_content, parse_prompt
from .util import read_json, validate_safe_id
from .validation import inspect_workspace
from .workspace import Workspace


def dashboard_state(workspace: Workspace) -> dict[str, Any]:
    tasks = []
    state_errors: list[str] = []
    try:
        task_records = workspace.todo.records()
    except Exception as exc:
        task_records = []
        state_errors.append(f"todo.md: {exc}")
    try:
        dependency_records = workspace.dependencies.records()
    except Exception as exc:
        dependency_records = {}
        state_errors.append(f"prerequisites/: {exc}")
    for record in task_records:
        task = record.as_dict()
        task_path = workspace.task_path(record)
        try:
            lines = task_path.read_text(encoding="utf-8").splitlines()
            task["description"] = "\n".join(lines[3:]) if len(lines) > 3 else ""
        except Exception as exc:
            task["description"] = ""
            task["body_error"] = str(exc)
        dependency = dependency_records.get(record.id)
        task["prerequisites"] = dependency.as_dict()["prerequisites"] if dependency else {}
        tasks.append(task)
    prompts = []
    for path in sorted((workspace.prompt_dir / "ledger").glob("*.json")):
        try:
            prompt = read_json(path)
        except Exception as exc:
            state_errors.append(f"{workspace.relative(path)}: {exc}")
            continue
        prompt_path = workspace.root / str(prompt.get("prompt_path", ""))
        try:
            parsed = parse_prompt(prompt_path)
            prompt["body"] = parsed["body"] if parsed else ""
        except Exception as exc:
            prompt["body_error"] = str(exc)
            prompt["body"] = ""
        prompts.append(prompt)
    try:
        reviews = list_reviews(workspace)
    except Exception as exc:
        reviews = []
        state_errors.append(f"reviews/: {exc}")
    for review in reviews:
        report_path = review.get("review_report_json_path")
        if report_path and (workspace.root / str(report_path)).exists():
            try:
                review["report"] = read_json(workspace.root / str(report_path))
            except Exception as exc:
                review["report_error"] = str(exc)
                state_errors.append(f"{report_path}: {exc}")
    try:
        events = list_events(workspace)
    except Exception as exc:
        events = []
        state_errors.append(f"events/: {exc}")
    failures = []
    for path in sorted((workspace.prompt_dir / "failure-ledger").glob("*.json")):
        try:
            failures.append(read_json(path))
        except Exception as exc:
            state_errors.append(f"{workspace.relative(path)}: {exc}")
    try:
        failed_items = list_failed_items(workspace)
    except Exception as exc:
        failed_items = []
        state_errors.append(f"failure detection: {exc}")
    investigation_cases = []
    for path in sorted((workspace.root / "investigations" / "cases").glob("*.json")):
        try:
            investigation_cases.append(read_json(path))
        except Exception as exc:
            state_errors.append(f"{workspace.relative(path)}: {exc}")
    statuses = [str(item.get("status")) for item in [*tasks, *prompts]]
    return {
        "schema_version": 1,
        "tasks": tasks,
        "prompts": prompts,
        "reviews": reviews,
        "events": events,
        "failures": failures,
        "failed_items": failed_items,
        "investigation_cases": investigation_cases,
        "state_errors": state_errors,
        "counts": {
            "unprocessed": statuses.count("unprocessed"),
            "processing": statuses.count("processing"),
            "reviewed": statuses.count("reviewed"),
            "failed": statuses.count("failed"),
            "processed": statuses.count("processed"),
            "mandatory_reviews": sum(r.get("ledger") == "mandatory" for r in reviews),
            "failure_records": len(failures),
            "failed_items": len(failed_items),
        },
    }


def _suggested_action(code: str, message: str) -> str:
    lowered = message.lower()
    if "level-2" in lowered and "parent" in lowered:
        return "Select an existing level-1 parent, or correct the prompt type before submitting."
    if "changed after ingestion" in lowered or "reprocess" in lowered:
        return "Use Revise prompt to create an explicit new version; do not edit managed prompt files directly."
    if "clean coordination worktree" in lowered or "clean" in lowered and "worktree" in lowered:
        return "Commit or preserve current changes, return to the coordination branch, then retry the GUI action."
    if "processing lock" in lowered or "active processing lock" in lowered:
        return "Wait for the lease to finish or expire, then use deterministic recovery before revising the item."
    if "prerequisite" in lowered or "dependency" in lowered:
        return "Choose existing task IDs and remove any hard-dependency cycle, then save again."
    if code == "PF_GIT_OPERATION":
        return "Inspect the coordination Git error. If the remote advanced, synchronize main and retry; the returned local commit remains available."
    return "Correct the reported input or source record, run Validate, and retry the operation."


def prepare_gui_mutation(workspace: Workspace) -> None:
    branch = git(workspace.root, "branch", "--show-current").stdout.strip()
    if branch != workspace.coordination_branch:
        raise ValidationError(
            f"GUI ledger edits require the coordination branch {workspace.coordination_branch!r}; current branch is {branch!r}"
        )
    dirty = git(workspace.root, "status", "--porcelain", "--untracked-files=all").stdout.strip()
    if dirty:
        raise ValidationError(
            "GUI edits require a clean coordination worktree. Commit or preserve existing changes first."
        )


def commit_gui_mutation(
    workspace: Workspace, paths: list[str], message: str, actor_id: str
) -> dict[str, Any]:
    git(workspace.root, "add", "--", *paths)
    staged = git(workspace.root, "diff", "--cached", "--name-only").stdout.splitlines()
    unexpected = sorted(set(staged) - set(paths))
    if unexpected:
        raise ValidationError(f"Refusing to include unexpected staged files: {unexpected}")
    changed = git(workspace.root, "diff", "--cached", "--quiet", check=False)
    if changed.returncode == 0:
        return {"coordination_commit": git(workspace.root, "rev-parse", "HEAD").stdout.strip(), "published": False, "publish_note": "No changes were needed."}
    if changed.returncode != 1:
        raise ValidationError(changed.stderr.strip() or "Unable to inspect staged GUI changes")
    result = git(
        workspace.root,
        "commit",
        "--only",
        "-m",
        message,
        "--",
        *paths,
        env=commit_environment(actor_id),
        check=False,
    )
    if result.returncode:
        raise ValidationError(result.stderr.strip() or "Unable to commit GUI changes")
    commit = git(workspace.root, "rev-parse", "HEAD").stdout.strip()
    remote_exists = bool(git(workspace.root, "remote", "get-url", workspace.remote, check=False).stdout.strip())
    if not remote_exists:
        return {"coordination_commit": commit, "published": False, "publish_note": "No coordination remote is configured; the commit is local."}
    pushed = git(
        workspace.root,
        "push",
        workspace.remote,
        f"{commit}:refs/heads/{workspace.coordination_branch}",
        check=False,
    )
    if pushed.returncode:
        return {"coordination_commit": commit, "published": False, "publish_note": pushed.stderr.strip() or "Push failed; synchronize the coordination branch before other machines can see this change."}
    return {"coordination_commit": commit, "published": True}


def serve(workspace: Workspace, *, host: str = "127.0.0.1", port: int = 8765) -> None:
    if host not in {"127.0.0.1", "::1", "localhost"}:
        from .errors import ValidationError

        raise ValidationError("The review GUI may bind only to the loopback interface")
    token = secrets.token_urlsafe(24)
    ui = workspace.root / "ui"
    mutation_lock = threading.RLock()

    class Handler(BaseHTTPRequestHandler):
        def _json(self, value: Any, status: int = 200) -> None:
            body = json.dumps(value, indent=2, sort_keys=True).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _asset(self, name: str, content_type: str) -> None:
            body = (ui / name).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            route = parsed.path
            if route in {"/", "/index.html"}:
                self._asset("index.html", "text/html; charset=utf-8")
            elif route == "/styles.css":
                self._asset("styles.css", "text/css; charset=utf-8")
            elif route == "/app.js":
                self._asset("app.js", "text/javascript; charset=utf-8")
            elif route == "/api/state":
                if self.headers.get("X-Prompt-Factory-Token") != token:
                    self._json({"error": "PF_FORBIDDEN", "message": "Invalid session token"}, 403)
                    return
                self._json(dashboard_state(workspace))
            elif route == "/api/validate":
                if self.headers.get("X-Prompt-Factory-Token") != token:
                    self._json({"error": "PF_FORBIDDEN", "message": "Invalid session token"}, 403)
                    return
                self._json(inspect_workspace(workspace))
            elif route == "/api/investigation-agents":
                if self.headers.get("X-Prompt-Factory-Token") != token:
                    self._json({"error": "PF_FORBIDDEN", "message": "Invalid session token"}, 403)
                    return
                self._json(available_investigation_agents())
            elif route.startswith("/api/investigations/"):
                if self.headers.get("X-Prompt-Factory-Token") != token:
                    self._json({"error": "PF_FORBIDDEN", "message": "Invalid session token"}, 403)
                    return
                try:
                    item_id = unquote(route.removeprefix("/api/investigations/"))
                    self._json(prepare_investigation(workspace, item_id))
                except Exception as exc:
                    self._json({"error": getattr(exc, "error_code", "PF_INVESTIGATION_ERROR"), "message": str(exc)}, 409)
            elif route.startswith("/api/reviews/") and route.endswith("/snippet"):
                if self.headers.get("X-Prompt-Factory-Token") != token:
                    self._json({"error": "PF_FORBIDDEN", "message": "Invalid session token"}, 403)
                    return
                try:
                    parts = route.strip("/").split("/")
                    review_id = unquote(parts[2])
                    index = int(dict(part.split("=", 1) for part in parsed.query.split("&") if "=" in part).get("index", "0"))
                    _, review = find_review(workspace, review_id)
                    report = read_json(workspace.root / str(review["review_report_json_path"]))
                    reference = report["references"][index]
                    snapshot_id = str(report.get("code_snapshot_id") or "")
                    if not snapshot_id:
                        raise ValueError("Review report has no frozen code snapshot")
                    content = snapshot_file_bytes(
                        workspace, snapshot_id, str(reference["path"])
                    )
                    text = content.decode("utf-8", "replace").splitlines()
                    start, end = int(reference["line_start"]), int(reference["line_end"])
                    if start < 1 or end < start or start > len(text):
                        raise ValueError("Review reference has an invalid line range")
                    self._json({
                        "reference": reference,
                        "stale": hashlib.sha256(content).hexdigest() != reference["file_sha256"],
                        "lines": [{"number": number, "text": text[number - 1]} for number in range(start, min(end, len(text)) + 1)],
                        "candidate_commit": read_json(
                            workspace.root / "code-snapshots" / f"{snapshot_id}.json"
                        ).get("candidate_commit"),
                    })
                except Exception as exc:
                    self._json({"error": getattr(exc, "error_code", "PF_SNIPPET_ERROR"), "message": str(exc)}, 409)
            else:
                self._json({"error": "PF_NOT_FOUND", "message": "Not found"}, 404)

        def do_POST(self) -> None:  # noqa: N802
            if self.headers.get("X-Prompt-Factory-Token") != token:
                self._json({"error": "PF_FORBIDDEN", "message": "Invalid session token"}, 403)
                return
            length = int(self.headers.get("Content-Length", "0"))
            if length > 4_000_000:
                self._json({"error": "PF_REQUEST_TOO_LARGE", "message": "Request exceeds the 4 MB limit"}, 413)
                return
            try:
                body = json.loads(self.rfile.read(length))
                parts = urlparse(self.path).path.strip("/").split("/")
                if parts == ["api", "prompts"]:
                    with mutation_lock:
                        actor_id = validate_safe_id(str(body.get("actor_id") or "gui-prompt-editor"), "actor id")
                        prepare_gui_mutation(workspace)
                        before_records = {
                            path
                            for directory in (workspace.root / "events", workspace.root / "environment-snapshots")
                            for path in directory.glob("*.json")
                        }
                        source_name = str(body.get("filename") or "prompt.md")
                        prompt_type = str(body.get("prompt_type") or "level-1")
                        parent_id = body.get("parent_prompt_id") or None
                        result = ingest_content(
                            workspace,
                            filename=source_name,
                            content=str(body.get("body") or ""),
                            prompt_type=prompt_type,
                            parent_id=str(parent_id) if parent_id else None,
                        )
                        if result.get("result") != "no-op":
                            paths = [
                                str(result["prompt_path"]),
                                workspace.relative(workspace.prompt_dir / "ledger" / f"{result['prompt_id']}.json"),
                            ]
                            after_records = {
                                path
                                for directory in (workspace.root / "events", workspace.root / "environment-snapshots")
                                for path in directory.glob("*.json")
                            }
                            paths.extend(workspace.relative(path) for path in sorted(after_records - before_records))
                            result.update(commit_gui_mutation(workspace, paths, f"Ingest prompt {result['prompt_id']}", actor_id))
                    self._json(result)
                    return
                if len(parts) == 4 and parts[:2] == ["api", "prompts"] and parts[3] == "reprocess":
                    with mutation_lock:
                        actor_id = validate_safe_id(str(body.get("actor_id") or "gui-prompt-editor"), "actor id")
                        prepare_gui_mutation(workspace)
                        before_records = {
                            path
                            for directory in (workspace.root / "events", workspace.root / "environment-snapshots")
                            for path in directory.glob("*.json")
                        }
                        prompt_id = unquote(parts[2])
                        ledger_path = workspace.prompt_dir / "ledger" / f"{prompt_id}.json"
                        ledger = read_json(ledger_path)
                        if workspace.find_lock(prompt_id):
                            raise ValidationError(f"Prompt {prompt_id} has an active processing lock")
                        result = ingest_content(
                            workspace,
                            filename=Path(str(ledger["prompt_path"])).name,
                            content=str(body.get("body") or ""),
                            prompt_type=str(ledger["prompt_type"]),
                            parent_id=ledger.get("parent_prompt_id"),
                            wbs=str(ledger["wbs"]),
                            prompt_id=prompt_id,
                            reprocess=True,
                        )
                        paths = [
                            str(ledger["prompt_path"]),
                            workspace.relative(ledger_path),
                        ]
                        after_records = {
                            path
                            for directory in (workspace.root / "events", workspace.root / "environment-snapshots")
                            for path in directory.glob("*.json")
                        }
                        paths.extend(workspace.relative(path) for path in sorted(after_records - before_records))
                        result.update(commit_gui_mutation(workspace, paths, f"Reprocess prompt {prompt_id}", actor_id))
                    self._json(result)
                    return
                if parts == ["api", "tasks"]:
                    with mutation_lock:
                        actor_id = validate_safe_id(str(body.get("actor_id") or "gui-editor"), "actor id")
                        prepare_gui_mutation(workspace)
                        for key in ("hard", "coordination", "integration"):
                            values = body.get(key) or []
                            if not isinstance(values, list) or any(not isinstance(value, str) for value in values):
                                raise ValidationError(f"{key} prerequisites must be a list of task IDs")
                            body[key] = values
                        known_ids = {task.id for task in workspace.todo.records()}
                        for key in ("hard", "coordination", "integration"):
                            unknown = sorted(set(body[key]) - known_ids)
                            if unknown:
                                raise ValidationError(f"Unknown {key} prerequisite task IDs: {unknown}")
                        task = workspace.add_task(
                            name=str(body.get("name") or ""),
                            description=str(body.get("description") or ""),
                            wbs=str(body.get("wbs") or ""),
                            filename=str(body.get("filename") or "task.md"),
                            task_id=str(body["task_id"]) if body.get("task_id") else None,
                            hard=body.get("hard") or [],
                            coordination=body.get("coordination") or [],
                            integration=body.get("integration") or [],
                        )
                        paths = [task.file, "todo.md", f"prerequisites/{task.id}.json", "prerequisites.json", f"context-ledger/{task.id}.json"]
                        event = append_event(workspace, "task-added", actor_id=actor_id, item_id=task.id)
                        paths.append(workspace.relative(workspace.root / "events" / f"{event['event_id']}.json"))
                        result = task.as_dict()
                        result.update(commit_gui_mutation(workspace, paths, f"Add task {task.id}", actor_id))
                    self._json(result)
                    return
                if len(parts) == 3 and parts[:2] == ["api", "tasks"]:
                    with mutation_lock:
                        actor_id = validate_safe_id(str(body.get("actor_id") or "gui-editor"), "actor id")
                        prepare_gui_mutation(workspace)
                        task_id = unquote(parts[2])
                        for key in ("hard", "coordination", "integration"):
                            values = body.get(key) or []
                            if not isinstance(values, list) or any(not isinstance(value, str) for value in values):
                                raise ValidationError(f"{key} prerequisites must be a list of task IDs")
                            body[key] = values
                        updated = workspace.edit_task(
                            task_id,
                            name=str(body.get("name") or ""),
                            description=str(body.get("description") or ""),
                            wbs=str(body.get("wbs") or ""),
                            hard=body.get("hard") or [],
                            coordination=body.get("coordination") or [],
                            integration=body.get("integration") or [],
                        )
                        paths = [updated.file, "todo.md", f"prerequisites/{task_id}.json", "prerequisites.json"]
                        event = append_event(workspace, "task-edited", actor_id=actor_id, item_id=task_id)
                        paths.append(workspace.relative(workspace.root / "events" / f"{event['event_id']}.json"))
                        result = updated.as_dict()
                        result.update(commit_gui_mutation(workspace, paths, f"Edit task {task_id}", actor_id))
                    self._json(result)
                    return
                if parts == ["api", "repair"]:
                    with mutation_lock:
                        actor_id = validate_safe_id(str(body.get("actor_id") or "gui-repair"), "actor id")
                        prepare_gui_mutation(workspace)
                        report = inspect_workspace(workspace)
                        blockers = [item for item in report["diagnostics"] if item["category"] != "generated-index"]
                        if blockers:
                            raise ValidationError(
                                "Repair is limited to generated indexes. Resolve source-record errors first: "
                                + "; ".join(item["message"] for item in blockers[:5])
                            )
                        workspace.todo.canonicalize()
                        workspace.dependencies.render_aggregate(workspace.todo.records())
                        workspace.render_graph_database()
                        render_decisions(workspace)
                        paths = ["todo.md", "prerequisites.json", "graph-database.json", "technology-decisions.json", "design-decisions.json"]
                        event = append_event(workspace, "workspace-repaired", actor_id=actor_id, details={"paths": paths})
                        paths.append(workspace.relative(workspace.root / "events" / f"{event['event_id']}.json"))
                        result = {"repaired": paths}
                        result.update(commit_gui_mutation(workspace, paths, "Repair generated workspace indexes", actor_id))
                    self._json(result)
                    return
                if len(parts) == 4 and parts[:2] == ["api", "investigations"] and parts[3] == "resolve":
                    result = resolve_investigation(
                        workspace,
                        item_id=unquote(parts[2]),
                        agent_id=str(body["agent_id"]),
                        human_id=str(body["human_id"]),
                        resolution=str(body["resolution"]),
                        summary=str(body["summary"]),
                        instructions=body.get("instructions"),
                    )
                    self._json(result)
                    return
                if len(parts) == 4 and parts[:2] == ["api", "investigations"] and parts[3] == "chat":
                    result = discuss_investigation(
                        workspace,
                        item_id=unquote(parts[2]),
                        provider=str(body.get("provider") or ""),
                        model=str(body.get("model") or ""),
                        raw_messages=body.get("messages"),
                    )
                    self._json(result)
                    return
                if len(parts) != 4 or parts[:2] != ["api", "reviews"] or parts[3] not in {"decision", "metadata"}:
                    self._json({"error": "PF_NOT_FOUND", "message": "Not found"}, 404)
                    return
                if parts[3] == "decision":
                    result = ReviewWorkflow(workspace).decide(
                        review_id=unquote(parts[2]),
                        action=str(body["action"]),
                        actor_type=str(body["actor_type"]),
                        actor_id=str(body["actor_id"]),
                        summary=str(body["summary"]),
                        resolution=body.get("resolution"),
                    )
                else:
                    result = ReviewWorkflow(workspace).update_review(
                        review_id=unquote(parts[2]),
                        actor_id=str(body["actor_id"]),
                        approval_policy=body.get("approval_policy"),
                        note=body.get("note"),
                    )
                self._json(result)
            except Exception as exc:  # narrow process boundary: serialize, never expose tracebacks
                code = getattr(exc, "error_code", "PF_SERVER_ERROR")
                status = HTTPStatus.CONFLICT if code != "PF_SERVER_ERROR" else HTTPStatus.INTERNAL_SERVER_ERROR
                message = str(exc)
                self._json({"error": code, "message": message, "suggested_action": _suggested_action(code, message)}, int(status))

        def log_message(self, format: str, *args: object) -> None:
            return

    server = ThreadingHTTPServer((host, port), Handler)
    print(json.dumps({"url": f"http://{host}:{server.server_port}/?token={token}", "host": host, "port": server.server_port}, sort_keys=True), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
