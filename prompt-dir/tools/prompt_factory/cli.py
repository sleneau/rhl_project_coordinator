"""Command-line interface for Prompt Factory."""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path
from typing import Any, Sequence

from .coordination import Coordinator
from .decisions import add_decision, list_decisions, render_decisions
from .code_repository import (
    bind_repository,
    load_registry,
    local_code_path,
    prepare_review_code,
    register_repository,
    verify_code_snapshot,
)
from .environment import capture_environment
from .events import list_events
from .errors import PromptFactoryError, ValidationError
from .investigation import (
    list_failed_items,
    prepare_investigation,
    resolve_investigation,
)
from .gitops import git
from .prompts import add_prompt, ingest_file, scan_prompts
from .reviews import ReviewWorkflow, find_review, list_reviews
from .server import serve
from .setup import setup_workspace
from .validation import validate_workspace
from .util import atomic_write_text, read_json, validate_safe_id, write_json
from .workspace import LOCAL_CONFIG_NAME, Workspace, initialize_workspace


def _json(value: Any) -> None:
    print(json.dumps(value, indent=2, sort_keys=True))


def _workspace(value: str) -> Workspace:
    return Workspace(Path(value))


def _add_common_lease_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("working_dir")
    parser.add_argument("--item-id", required=True)
    parser.add_argument("--lease-id", required=True)
    parser.add_argument("--agent-id", required=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="prompt-factory",
        description="Git-backed distributed prompt and task coordination",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser(
        "setup",
        help="interactively initialize a project workspace and ingest its application prompt",
        description=(
            "Ask for workspace, repository, and prompt locations; preview the plan; "
            "then initialize the workspace with explicit commit/push/start confirmations."
        ),
    )

    init = subparsers.add_parser("init", help="initialize a coordination workspace")
    init.add_argument("working_dir")
    init.add_argument("--prompt-dir", type=Path)
    init.add_argument("--code-dir", type=Path)
    init.add_argument("--coordination-branch", default="main")
    init.add_argument("--remote", default="origin")
    init.add_argument("--lock-ttl-seconds", type=int, default=21_600)

    configure = subparsers.add_parser(
        "configure", help="configure machine-local code repository path"
    )
    configure.add_argument("working_dir")
    configure.add_argument("--code-dir", type=Path, required=True)

    code_dir = subparsers.add_parser("code-dir", help="print the local code path")
    code_dir.add_argument("working_dir")

    add_task = subparsers.add_parser(
        "add-task", help="pre-generate a task and all of its coordination records"
    )
    add_task.add_argument("working_dir")
    add_task.add_argument("--name", required=True)
    add_task.add_argument("--description", required=True)
    add_task.add_argument("--wbs", required=True)
    add_task.add_argument("--filename", required=True)
    add_task.add_argument("--task-id")
    add_task.add_argument("--hard", action="append", default=[])
    add_task.add_argument("--coordination", action="append", default=[])
    add_task.add_argument("--integration", action="append", default=[])

    set_dependencies = subparsers.add_parser(
        "set-dependencies", help="replace one task's dependency record"
    )
    set_dependencies.add_argument("working_dir")
    set_dependencies.add_argument("--task-id", required=True)
    set_dependencies.add_argument("--hard", action="append", default=[])
    set_dependencies.add_argument("--coordination", action="append", default=[])
    set_dependencies.add_argument("--integration", action="append", default=[])

    select = subparsers.add_parser("select", help="select work without claiming it")
    select.add_argument("working_dir")
    select.add_argument("--return-only-failed", action="store_true")
    select.add_argument("--remote-state", action="store_true")

    claim = subparsers.add_parser("claim", help="atomically claim the next item")
    claim.add_argument("working_dir")
    claim.add_argument("--agent-id", required=True)
    claim.add_argument("--provider")
    claim.add_argument("--model")
    claim.add_argument("--capability-tier", choices=("low", "standard", "high", "frontier"))
    claim.add_argument("--item-id")
    claim.add_argument("--return-only-failed", action="store_true")
    claim.add_argument("--no-checkout", action="store_true")

    renew = subparsers.add_parser("renew", help="renew an unexpired lease")
    _add_common_lease_arguments(renew)

    commit_work = subparsers.add_parser(
        "commit-work", help="commit selected coordination files to the work branch"
    )
    _add_common_lease_arguments(commit_work)
    commit_work.add_argument("--message", required=True)
    commit_work.add_argument("--file", action="append", required=True)

    complete = subparsers.add_parser(
        "complete", help="disabled legacy command; use submit/review/approve"
    )
    _add_common_lease_arguments(complete)
    complete.add_argument("--message", required=True)

    fail = subparsers.add_parser("fail", help="record failure and release the lease")
    _add_common_lease_arguments(fail)
    fail.add_argument("--summary", required=True)

    validate = subparsers.add_parser("validate", help="validate workspace invariants")
    validate.add_argument("working_dir")

    identifier = subparsers.add_parser("id", help="generate a safe random identifier")
    identifier.add_argument("--prefix", default="")

    environment = subparsers.add_parser("environment", help="capture an environment snapshot")
    environment.add_argument("working_dir")
    environment.add_argument("--phase", default="manual")

    ingest = subparsers.add_parser("ingest", help="ingest one prompt file or scan a directory")
    ingest.add_argument("working_dir")
    source = ingest.add_mutually_exclusive_group(required=True)
    source.add_argument("--file", type=Path)
    source.add_argument("--scan", nargs="?", const="", type=str)
    ingest.add_argument("--type", choices=("level-1", "level-2"), dest="prompt_type")
    ingest.add_argument("--wbs")
    ingest.add_argument("--parent-id")
    ingest.add_argument("--prompt-id")
    ingest.add_argument("--reprocess", action="store_true")

    add_prompt_parser = subparsers.add_parser("add-prompt", help="create an ingested level-2 prompt")
    add_prompt_parser.add_argument("working_dir")
    add_prompt_parser.add_argument("--name", required=True)
    add_prompt_parser.add_argument("--body", required=True)
    add_prompt_parser.add_argument("--parent-id", required=True)
    add_prompt_parser.add_argument("--wbs")
    add_prompt_parser.add_argument("--prompt-id")

    submit = subparsers.add_parser("submit", help="freeze and submit a candidate for independent review")
    _add_common_lease_arguments(submit)
    submit.add_argument("--approval-policy", choices=("human-required", "agent-may-approve"), default="human-required")
    submit.add_argument("--repository-id", default="primary")
    submit.add_argument("--code-remote", default="origin")
    submit.add_argument("--code-branch")
    submit.add_argument("--base-commit")
    submit.add_argument("--no-code", action="store_true")
    submit.add_argument("--validation", action="append", default=[])

    review = subparsers.add_parser("review", help="manage independently leased reviews")
    review_sub = review.add_subparsers(dest="review_command", required=True)
    review_list = review_sub.add_parser("list")
    review_list.add_argument("working_dir")
    review_list.add_argument("--state", choices=("pending", "mandatory", "resolved"))
    review_show = review_sub.add_parser("show")
    review_show.add_argument("working_dir")
    review_show.add_argument("--review-id", required=True)
    review_claim = review_sub.add_parser("claim")
    review_claim.add_argument("working_dir")
    review_claim.add_argument("--agent-id", required=True)
    review_claim.add_argument("--review-id")
    review_claim.add_argument("--provider")
    review_claim.add_argument("--model")
    review_claim.add_argument("--capability-tier", choices=("low", "standard", "high", "frontier"), required=True)
    review_claim.add_argument("--no-checkout", action="store_true")
    review_renew = review_sub.add_parser("renew")
    review_renew.add_argument("working_dir")
    review_renew.add_argument("--review-id", required=True)
    review_renew.add_argument("--lease-id", required=True)
    review_renew.add_argument("--agent-id", required=True)
    review_submit = review_sub.add_parser("submit")
    review_submit.add_argument("working_dir")
    review_submit.add_argument("--review-id", required=True)
    review_submit.add_argument("--lease-id", required=True)
    review_submit.add_argument("--agent-id", required=True)
    review_submit.add_argument("--verdict", choices=("approve", "reject", "needs-human"), required=True)
    review_submit.add_argument("--summary", required=True)
    for flag in ("requirement", "implemented", "missing", "error", "test", "risk", "reference"):
        review_submit.add_argument(f"--{flag}", action="append", default=[])
    review_update = review_sub.add_parser("update")
    review_update.add_argument("working_dir")
    review_update.add_argument("--review-id", required=True)
    review_update.add_argument("--actor-id", required=True)
    review_update.add_argument("--approval-policy", choices=("human-required", "agent-may-approve"))
    review_update.add_argument("--note")

    for command_name in ("approve", "reject"):
        decision = subparsers.add_parser(command_name, help=f"{command_name} reviewed work")
        decision.add_argument("working_dir")
        decision.add_argument("--review-id", required=True)
        decision.add_argument("--actor-type", choices=("human", "agent"), default="human")
        decision.add_argument("--actor-id", required=True)
        decision.add_argument("--summary", required=True)
        if command_name == "reject":
            decision.add_argument("--resolution", choices=("confirm-reject", "request-investigation"), default="confirm-reject")

    code = subparsers.add_parser("code", help="register, bind, prepare, and verify product repositories")
    code_sub = code.add_subparsers(dest="code_command", required=True)
    code_register = code_sub.add_parser("register")
    code_register.add_argument("working_dir")
    code_register.add_argument("--repository-id", default="primary")
    code_register.add_argument("--clone-url", required=True)
    code_register.add_argument("--default-branch", default="main")
    code_register.add_argument("--code-directory", default="code")
    code_bind = code_sub.add_parser("bind")
    code_bind.add_argument("working_dir")
    code_bind.add_argument("--repository-id", default="primary")
    code_bind.add_argument("path", type=Path)
    code_prepare = code_sub.add_parser("prepare")
    code_prepare.add_argument("working_dir")
    code_prepare.add_argument("review_id")
    code_verify = code_sub.add_parser("verify")
    code_verify.add_argument("working_dir")
    code_verify.add_argument("snapshot_id")
    code_status = code_sub.add_parser("status")
    code_status.add_argument("working_dir")

    lease = subparsers.add_parser("lease", help="renew a producer or reviewer lease")
    lease_sub = lease.add_subparsers(dest="lease_command", required=True)
    lease_producer = lease_sub.add_parser("renew")
    _add_common_lease_arguments(lease_producer)
    lease_review = lease_sub.add_parser("renew-review")
    lease_review.add_argument("working_dir")
    lease_review.add_argument("--review-id", required=True)
    lease_review.add_argument("--lease-id", required=True)
    lease_review.add_argument("--agent-id", required=True)

    context = subparsers.add_parser("context", help="assemble deterministic task context")
    context.add_argument("working_dir")
    context.add_argument("--task-id", required=True)

    events = subparsers.add_parser("events", help="list append-only workflow events")
    events.add_argument("working_dir")

    repair = subparsers.add_parser("repair", help="rebuild generated aggregate files")
    repair.add_argument("working_dir")

    ui_update = subparsers.add_parser("ui-update", help="replace generated dashboard assets")
    ui_update.add_argument("working_dir")

    workspace_update = subparsers.add_parser(
        "workspace-update",
        help="refresh the copied deterministic runtime and dashboard from this checkout",
    )
    workspace_update.add_argument("working_dir")

    decision = subparsers.add_parser("decision", help="add or list sharded project decisions")
    decision_sub = decision.add_subparsers(dest="decision_command", required=True)
    decision_add = decision_sub.add_parser("add")
    decision_add.add_argument("working_dir")
    decision_add.add_argument("--kind", choices=("technology", "design"), required=True)
    decision_add.add_argument("--agent-id", required=True)
    decision_add.add_argument("--rule", required=True)
    decision_add.add_argument("--explanation", required=True)
    decision_add.add_argument("--decision-id")
    decision_list = decision_sub.add_parser("list")
    decision_list.add_argument("working_dir")
    decision_list.add_argument("--kind", choices=("technology", "design"), required=True)

    investigate = subparsers.add_parser(
        "investigate", help="prepare failure context and record a human-approved recovery"
    )
    investigate_sub = investigate.add_subparsers(dest="investigate_command", required=True)
    investigate_list = investigate_sub.add_parser("list", help="list failed tasks and prompts")
    investigate_list.add_argument("working_dir")
    investigate_prepare = investigate_sub.add_parser(
        "prepare", help="assemble the investigation agent's context packet"
    )
    investigate_prepare.add_argument("working_dir")
    investigate_prepare.add_argument("--item-id", required=True)
    investigate_resolve = investigate_sub.add_parser(
        "resolve", help="record the discussion and human-approved recovery action"
    )
    investigate_resolve.add_argument("working_dir")
    investigate_resolve.add_argument("--item-id", required=True)
    investigate_resolve.add_argument("--agent-id", required=True)
    investigate_resolve.add_argument("--human-id", required=True)
    investigate_resolve.add_argument(
        "--resolution", choices=("retry", "revise", "keep-failed"), required=True
    )
    investigate_resolve.add_argument("--summary", required=True)
    investigate_resolve.add_argument("--instructions")

    serve_parser = subparsers.add_parser("serve", help="serve the loopback-only review GUI")
    serve_parser.add_argument("working_dir")
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--port", type=int, default=8765)

    return parser


def _configure_code_dir(workspace: Workspace, code_dir: Path) -> dict[str, str]:
    resolved = (code_dir if code_dir.is_absolute() else workspace.root / code_dir).resolve()
    if resolved == workspace.root:
        raise ValidationError("code-dir must be a repository separate from working-dir")
    try:
        workspace.root.relative_to(resolved)
    except ValueError:
        pass
    else:
        raise ValidationError("code-dir cannot be an ancestor of working-dir")
    try:
        resolved.relative_to(workspace.prompt_dir)
    except ValueError:
        pass
    else:
        raise ValidationError("code-dir cannot be nested inside prompt-dir")
    resolved.mkdir(parents=True, exist_ok=True)
    if not (resolved / ".git").exists():
        if any(resolved.iterdir()):
            raise ValidationError(
                f"code-dir is non-empty but is not a Git repository: {resolved}"
            )
        git(resolved, "init", "-b", "main")
    local_path = workspace.root / LOCAL_CONFIG_NAME
    local = read_json(local_path) if local_path.exists() else {"schema_version": 2}
    local["schema_version"] = 2
    local["code_dir"] = str(resolved)
    local.setdefault("code_workspaces", {})["primary"] = {"path": str(resolved)}
    write_json(local_path, local)
    try:
        relative = resolved.relative_to(workspace.root).as_posix()
    except ValueError:
        relative = ""
    if relative:
        # A local checkout path may differ on every worker, so put custom nested
        # paths in the clone-local exclude file rather than tracked .gitignore.
        exclude_value = git(
            workspace.root, "rev-parse", "--git-path", "info/exclude"
        ).stdout.strip()
        exclude = Path(exclude_value)
        if not exclude.is_absolute():
            exclude = workspace.root / exclude
        existing = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
        line = f"/{relative.rstrip('/')}/"
        if line not in existing.splitlines():
            if existing and not existing.endswith("\n"):
                existing += "\n"
            atomic_write_text(exclude, existing + line + "\n")
    return {"code_dir": str(resolved)}


def run(arguments: argparse.Namespace) -> Any:
    command = arguments.command
    if command == "setup":
        return setup_workspace()
    if command == "id":
        value = str(uuid.uuid4())
        return {"id": validate_safe_id(f"{arguments.prefix}{value}")}
    if command == "init":
        workspace = initialize_workspace(
            Path(arguments.working_dir),
            prompt_dir=arguments.prompt_dir,
            code_dir=arguments.code_dir,
            coordination_branch=arguments.coordination_branch,
            remote=arguments.remote,
            lock_ttl_seconds=arguments.lock_ttl_seconds,
        )
        return {
            "working_dir": str(workspace.root),
            "prompt_dir": str(workspace.prompt_dir),
            "code_dir": str(workspace.code_dir()),
            "coordination_branch": workspace.coordination_branch,
            "lock_ttl_seconds": workspace.lock_ttl_seconds,
        }

    workspace = _workspace(arguments.working_dir)
    if command == "investigate":
        if arguments.investigate_command == "list":
            return {"failed_items": list_failed_items(workspace)}
        if arguments.investigate_command == "prepare":
            return prepare_investigation(workspace, arguments.item_id)
        return resolve_investigation(
            workspace,
            item_id=arguments.item_id,
            agent_id=arguments.agent_id,
            human_id=arguments.human_id,
            resolution=arguments.resolution,
            summary=arguments.summary,
            instructions=arguments.instructions,
        )
    if command == "configure":
        return _configure_code_dir(workspace, arguments.code_dir)
    if command == "code-dir":
        return {"code_dir": str(workspace.code_dir())}
    if command == "environment":
        snapshot_id, path = capture_environment(workspace, phase=arguments.phase)
        return {"snapshot_id": snapshot_id, "path": workspace.relative(path)}
    if command == "ingest":
        if arguments.file is not None:
            return ingest_file(
                workspace,
                arguments.file,
                prompt_type=arguments.prompt_type,
                wbs=arguments.wbs,
                parent_id=arguments.parent_id,
                prompt_id=arguments.prompt_id,
                reprocess=arguments.reprocess,
            )
        scan_path = None if arguments.scan == "" else Path(arguments.scan)
        return {
            "results": scan_prompts(
                workspace,
                scan_path,
                prompt_type=arguments.prompt_type,
                parent_id=arguments.parent_id,
                reprocess=arguments.reprocess,
            )
        }
    if command == "add-prompt":
        return add_prompt(
            workspace,
            name=arguments.name,
            body=arguments.body,
            parent_id=arguments.parent_id,
            wbs=arguments.wbs,
            prompt_id=arguments.prompt_id,
        )
    if command == "add-task":
        record = workspace.add_task(
            name=arguments.name,
            description=arguments.description,
            wbs=arguments.wbs,
            filename=arguments.filename,
            task_id=arguments.task_id,
            hard=arguments.hard,
            coordination=arguments.coordination,
            integration=arguments.integration,
        )
        return record.as_dict()
    if command == "set-dependencies":
        record = workspace.set_dependencies(
            arguments.task_id,
            hard=arguments.hard,
            coordination=arguments.coordination,
            integration=arguments.integration,
        )
        return record.as_dict()

    coordinator = Coordinator(workspace)
    if command == "select":
        return coordinator.select(
            return_only_failed=arguments.return_only_failed,
            remote_state=arguments.remote_state,
        ).as_dict()
    if command == "claim":
        return coordinator.claim(
            agent_id=arguments.agent_id,
            provider=arguments.provider,
            model=arguments.model,
            capability_tier=arguments.capability_tier,
            item_id=arguments.item_id,
            return_only_failed=arguments.return_only_failed,
            checkout=not arguments.no_checkout,
        )
    if command == "renew":
        return coordinator.renew(
            item_id=arguments.item_id,
            lease_id=arguments.lease_id,
            agent_id=arguments.agent_id,
        )
    if command == "commit-work":
        return coordinator.commit_work(
            item_id=arguments.item_id,
            lease_id=arguments.lease_id,
            agent_id=arguments.agent_id,
            message=arguments.message,
            files=arguments.file,
        )
    if command == "complete":
        return coordinator.complete(
            item_id=arguments.item_id,
            lease_id=arguments.lease_id,
            agent_id=arguments.agent_id,
            message=arguments.message,
        )
    if command == "fail":
        return coordinator.fail(
            item_id=arguments.item_id,
            lease_id=arguments.lease_id,
            agent_id=arguments.agent_id,
            summary=arguments.summary,
        )
    if command == "validate":
        return validate_workspace(workspace)
    if command == "submit":
        return ReviewWorkflow(workspace).submit(
            item_id=arguments.item_id,
            lease_id=arguments.lease_id,
            agent_id=arguments.agent_id,
            approval_policy=arguments.approval_policy,
            repository_id=arguments.repository_id,
            code_remote=arguments.code_remote,
            code_branch=arguments.code_branch,
            base_commit=arguments.base_commit,
            no_code=arguments.no_code,
            validation_summary=arguments.validation,
        )
    if command == "review":
        workflow = ReviewWorkflow(workspace)
        if arguments.review_command == "list":
            return {"reviews": list_reviews(workspace, arguments.state)}
        if arguments.review_command == "show":
            path, record = find_review(workspace, arguments.review_id)
            return {**record, "ledger": path.parent.name}
        if arguments.review_command == "claim":
            return workflow.claim_review(
                agent_id=arguments.agent_id,
                review_id=arguments.review_id,
                provider=arguments.provider,
                model=arguments.model,
                capability_tier=arguments.capability_tier,
                checkout=not arguments.no_checkout,
            )
        if arguments.review_command == "renew":
            return workflow.renew_review(review_id=arguments.review_id, lease_id=arguments.lease_id, agent_id=arguments.agent_id)
        if arguments.review_command == "submit":
            return workflow.submit_review(
                review_id=arguments.review_id,
                lease_id=arguments.lease_id,
                agent_id=arguments.agent_id,
                verdict=arguments.verdict,
                summary=arguments.summary,
                requirements=arguments.requirement,
                implemented=arguments.implemented,
                missing=arguments.missing,
                errors=arguments.error,
                tests=arguments.test,
                risks=arguments.risk,
                references=arguments.reference,
            )
        if arguments.review_command == "update":
            return workflow.update_review(
                review_id=arguments.review_id,
                actor_id=arguments.actor_id,
                approval_policy=arguments.approval_policy,
                note=arguments.note,
            )
    if command in {"approve", "reject"}:
        return ReviewWorkflow(workspace).decide(
            review_id=arguments.review_id,
            action=command,
            actor_type=arguments.actor_type,
            actor_id=arguments.actor_id,
            summary=arguments.summary,
            resolution=getattr(arguments, "resolution", None),
        )
    if command == "code":
        if arguments.code_command == "register":
            return register_repository(workspace, repository_id=arguments.repository_id, clone_url=arguments.clone_url, default_branch=arguments.default_branch, code_directory=arguments.code_directory)
        if arguments.code_command == "bind":
            return bind_repository(workspace, repository_id=arguments.repository_id, path=arguments.path)
        if arguments.code_command == "prepare":
            return prepare_review_code(workspace, arguments.review_id)
        if arguments.code_command == "verify":
            return verify_code_snapshot(workspace, arguments.snapshot_id)
        if arguments.code_command == "status":
            registry = load_registry(workspace)
            local: dict[str, str] = {}
            for repository_id in registry["repositories"]:
                try:
                    local[repository_id] = str(local_code_path(workspace, repository_id))
                except ValidationError:
                    pass
            return {"registry": registry, "local_paths": local}
    if command == "lease":
        if arguments.lease_command == "renew":
            return coordinator.renew(item_id=arguments.item_id, lease_id=arguments.lease_id, agent_id=arguments.agent_id)
        return ReviewWorkflow(workspace).renew_review(review_id=arguments.review_id, lease_id=arguments.lease_id, agent_id=arguments.agent_id)
    if command == "context":
        task = workspace.todo.get(arguments.task_id)
        dependencies = workspace.dependencies.records()[task.id]
        contexts = []
        for dependency_id in sorted(set(dependencies.hard_dependency + dependencies.coordination_dependency + dependencies.integration_dependency)):
            path = workspace.root / "context-ledger" / f"{dependency_id}.json"
            contexts.append(read_json(path))
        own = read_json(workspace.root / "context-ledger" / f"{task.id}.json")
        ledgers = [own, *contexts]
        technology_ids = sorted({str(record_id) for ledger in ledgers for record_id in ledger.get("technology_decision_ids", [])})
        design_ids = sorted({str(record_id) for ledger in ledgers for record_id in ledger.get("design_decision_ids", [])})
        graph_ids = sorted({str(record_id) for ledger in ledgers for record_id in ledger.get("graph_record_ids", [])})
        def records(directory: str, ids: list[str]) -> list[Any]:
            return [
                read_json(
                    workspace.root
                    / directory
                    / f"{validate_safe_id(record_id, 'context record id')}.json"
                )
                for record_id in ids
            ]
        return {
            "task": task.as_dict(),
            "dependencies": dependencies.as_dict(),
            "prerequisite_context": contexts,
            "technology_decisions": records("technology-decisions", technology_ids),
            "design_decisions": records("design-decisions", design_ids),
            "graph_records": records("graph-records", graph_ids),
        }
    if command == "events":
        return {"events": list_events(workspace)}
    if command == "decision":
        if arguments.decision_command == "add":
            return add_decision(
                workspace,
                kind=arguments.kind,
                agent_id=arguments.agent_id,
                rule=arguments.rule,
                explanation=arguments.explanation,
                decision_id=arguments.decision_id,
            )
        return {"decisions": list_decisions(workspace, arguments.kind)}
    if command == "repair":
        workspace.todo.canonicalize()
        workspace.dependencies.render_aggregate(workspace.todo.records())
        workspace.render_graph_database()
        render_decisions(workspace)
        return {"repaired": ["todo.md", "prerequisites.json", "graph-database.json", "technology-decisions.json", "design-decisions.json"]}
    if command == "ui-update":
        return {"updated": workspace.refresh_ui_assets(), "note": "Review and commit the refreshed dashboard assets on the coordination branch."}
    if command == "workspace-update":
        updated = workspace.refresh_runtime() + workspace.refresh_ui_assets()
        return {
            "updated": updated,
            "note": "Review and commit the refreshed runtime and dashboard assets on the coordination branch.",
        }
    if command == "serve":
        serve(workspace, host=arguments.host, port=arguments.port)
        return {"stopped": True}
    raise AssertionError(f"Unhandled command: {command}")


def main(argv: Sequence[str] | None = None) -> None:
    parser = build_parser()
    arguments = parser.parse_args(argv)
    try:
        result = run(arguments)
    except PromptFactoryError as exc:
        suggestions = {
            "PF_CODE_SNAPSHOT_MISMATCH": "Run pf-code prepare for the review, then verify the submitted branch and commit have not moved.",
            "PF_LEASE_EXPIRED": "Discard the stale process output and acquire a new lease generation.",
            "PF_LEASE_MISMATCH": "Reload the active lease record; this process may have been fenced by another worker.",
            "PF_REVIEW_POLICY": "Use a separate sufficiently capable reviewer, or route the decision to a human when required.",
            "PF_DIRTY_WORKTREE": "Commit the intended candidate files and remove unrelated local changes before retrying.",
            "PF_MERGE_CONFLICT": "Open the mandatory review or recovery record and create a reconciled, retested revision.",
            "PF_NO_WORK": "No eligible item is available; inspect blocked dependencies and active leases.",
        }
        print(
            json.dumps(
                {
                    "error": exc.error_code,
                    "error_type": exc.__class__.__name__,
                    "message": str(exc),
                    "suggested_action": suggestions.get(
                        exc.error_code,
                        "Run prompt-factory validate and inspect the referenced ledger or lease.",
                    ),
                },
                sort_keys=True,
            ),
            file=sys.stderr,
        )
        raise SystemExit(exc.exit_code) from exc
    _json(result)


if __name__ == "__main__":
    main()

