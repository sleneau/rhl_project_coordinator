from __future__ import annotations

import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from prompt_factory.dependencies import DependencyRecord, validate_hard_cycles
from prompt_factory.errors import ValidationError
from prompt_factory.gitops import git
from prompt_factory.prompts import add_prompt, ingest_file
from prompt_factory.selector import select_next
from prompt_factory.util import atomic_write_text, read_json, write_json
from prompt_factory.workspace import Workspace, initialize_workspace


class WorkspaceTests(unittest.TestCase):
    def test_selector_routes_project_and_feature_prompts_to_distinct_roles(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = initialize_workspace(root / "working")
            self.assertTrue((workspace.root / "architecture-plans").is_dir())
            self.assertTrue(
                (
                    workspace.prompt_dir
                    / "agents"
                    / "roles"
                    / "architecture.md"
                ).is_file()
            )
            source = root / "project.md"
            atomic_write_text(source, "Build a sample application.\n")
            project = ingest_file(workspace, source, prompt_type="level-1")

            selection = select_next(
                workspace, now=datetime(2026, 1, 1, tzinfo=UTC)
            )
            self.assertEqual(selection.item_id, project["prompt_id"])
            self.assertTrue(selection.role_path.endswith("/architecture.md"))

            project_ledger = (
                workspace.prompt_dir / "ledger" / f"{project['prompt_id']}.json"
            )
            project_record = read_json(project_ledger)
            project_record["status"] = "processed"
            write_json(project_ledger, project_record)
            feature = add_prompt(
                workspace,
                name="sample feature",
                body="Implement the sample feature.",
                parent_id=project["prompt_id"],
            )
            selection = select_next(
                workspace, now=datetime(2026, 1, 1, tzinfo=UTC)
            )
            self.assertEqual(selection.item_id, feature["prompt_id"])
            self.assertTrue(selection.role_path.endswith("/decomposition.md"))

    def test_nested_code_repository_is_independent_and_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "working"
            workspace = initialize_workspace(root)
            code = workspace.code_dir()

            self.assertTrue((root / ".git").exists())
            self.assertTrue((code / ".git").exists())
            self.assertEqual(
                Path(git(root, "rev-parse", "--show-toplevel").stdout.strip()).resolve(),
                root.resolve(),
            )
            self.assertEqual(
                Path(git(code, "rev-parse", "--show-toplevel").stdout.strip()).resolve(),
                code.resolve(),
            )
            ignored = git(root, "check-ignore", "code/example.txt", check=False)
            self.assertEqual(ignored.returncode, 0)
            self.assertEqual(
                git(root, "check-ignore", ".prompt-factory.local.json", check=False).returncode,
                0,
            )
            self.assertEqual(
                git(root, "check-ignore", "processing_records/run.txt", check=False).returncode,
                0,
            )
            self.assertEqual(
                git(root, "check-ignore", "STOP_AGENT_LOOP", check=False).returncode,
                0,
            )

    def test_reinitialization_preserves_agent_instructions(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "working"
            initialize_workspace(root)
            atomic_write_text(root / "instructions.md", "custom instructions\n")
            initialize_workspace(root)
            self.assertEqual(
                (root / "instructions.md").read_text(encoding="utf-8"),
                "custom instructions\n",
            )
            self.assertIn(
                "### architecture",
                (root / "agent-load-requirements.md").read_text(encoding="utf-8"),
            )

    def test_selector_skips_hard_blocked_task(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = initialize_workspace(Path(directory) / "working")
            workspace.add_task(
                name="Blocked first",
                description="Wait for prerequisite.",
                wbs="1.1",
                filename="blocked.md",
                task_id="task-a",
            )
            workspace.add_task(
                name="Ready second",
                description="Can start.",
                wbs="1.2",
                filename="ready.md",
                task_id="task-b",
            )
            workspace.set_dependencies("task-a", hard=["task-b"])
            selection = select_next(
                workspace, now=datetime(2026, 1, 1, tzinfo=UTC)
            )
            self.assertEqual(selection.item_id, "task-b")

    def test_parallel_cycle_has_deterministic_bootstrap(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = initialize_workspace(Path(directory) / "working")
            for suffix in ("a", "b", "c"):
                workspace.add_task(
                    name=f"Task {suffix}",
                    description="Parallel task.",
                    wbs=f"1.{suffix}",
                    filename=f"{suffix}.md",
                    task_id=f"task-{suffix}",
                )
            workspace.set_dependencies("task-a", coordination=["task-b", "task-c"])
            workspace.set_dependencies("task-b", coordination=["task-a", "task-c"])
            workspace.set_dependencies("task-c", coordination=["task-a", "task-b"])
            selection = select_next(
                workspace, now=datetime(2026, 1, 1, tzinfo=UTC)
            )
            self.assertEqual(selection.item_id, "task-a")

    def test_hard_cycle_is_invalid(self) -> None:
        records = {
            "a": DependencyRecord(task_id="a", hard_dependency=("b",)),
            "b": DependencyRecord(task_id="b", hard_dependency=("a",)),
        }
        with self.assertRaises(ValidationError):
            validate_hard_cycles(records)


if __name__ == "__main__":
    unittest.main()

