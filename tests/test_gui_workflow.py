from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from prompt_factory.errors import ValidationError
from prompt_factory.gitops import commit_environment, git
from prompt_factory.prompts import ingest_content
from prompt_factory.server import commit_gui_mutation, prepare_gui_mutation
from prompt_factory.validation import inspect_workspace, validate_workspace
from prompt_factory.workspace import initialize_workspace


class GuiWorkflowTests(unittest.TestCase):
    def test_gui_mutation_creates_scoped_coordination_commit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = initialize_workspace(Path(directory) / "working")
            git(workspace.root, "add", "--all")
            git(workspace.root, "commit", "-m", "Initialize test workspace", env=commit_environment("test"))
            prepare_gui_mutation(workspace)
            note = workspace.root / "operator-note.md"
            note.write_text("Added through the GUI.\n", encoding="utf-8")
            result = commit_gui_mutation(workspace, ["operator-note.md"], "Add operator note", "operator")
            self.assertFalse(result["published"])
            self.assertTrue(result["coordination_commit"])
            self.assertEqual(git(workspace.root, "status", "--porcelain").stdout.strip(), "")
            self.assertEqual(
                git(workspace.root, "show", "--pretty=", "--name-only", "HEAD").stdout.strip(),
                "operator-note.md",
            )

    def test_prompt_ingestion_accepts_text_and_is_valid(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = initialize_workspace(Path(directory) / "working")
            result = ingest_content(
                workspace,
                filename="feature.md",
                content="Build a useful feature.\n",
                prompt_type="level-1",
            )
            self.assertEqual(result["prompt_type"], "level-1")
            self.assertEqual(result["wbs"], "1")
            self.assertEqual(result["result"], "ingested")
            self.assertTrue(validate_workspace(workspace)["valid"])

    def test_task_editor_preserves_workflow_status_and_updates_ledgers(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = initialize_workspace(Path(directory) / "working")
            workspace.add_task(
                name="First task", description="Initial description", wbs="1.1",
                filename="first.md", task_id="task-first",
            )
            workspace.add_task(
                name="Second task", description="Dependent task", wbs="1.2",
                filename="second.md", task_id="task-second",
            )
            updated = workspace.edit_task(
                "task-second",
                name="Updated task",
                description="Updated requirements.",
                wbs="1.3",
                hard=["task-first"],
            )
            self.assertEqual(updated.status, "unprocessed")
            self.assertEqual(workspace.todo.get("task-second").name, "Updated task")
            self.assertIn("Updated requirements.", workspace.task_path(updated).read_text())
            self.assertEqual(
                workspace.dependencies.records()["task-second"].hard_dependency,
                ("task-first",),
            )
            workspace.set_task_status("task-second", "processing")
            with self.assertRaises(ValidationError):
                workspace.edit_task(
                    "task-second", name="Forbidden", description="No", wbs="1.4"
                )

    def test_validation_reports_stale_aggregate_without_mutating_it(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = initialize_workspace(Path(directory) / "working")
            workspace.add_task(
                name="Task", description="Task body", wbs="1.1", filename="task.md",
                task_id="task-one",
            )
            aggregate = workspace.dependencies.aggregate(workspace.todo.records())
            self.assertNotEqual(aggregate, {})
            workspace.dependencies.aggregate_path.write_text("{}\n", encoding="utf-8")
            before = workspace.dependencies.aggregate_path.read_text(encoding="utf-8")
            report = inspect_workspace(workspace)
            after = workspace.dependencies.aggregate_path.read_text(encoding="utf-8")
            self.assertFalse(report["valid"])
            self.assertTrue(any(item["category"] == "generated-index" for item in report["diagnostics"]))
            self.assertEqual(before, after)
            workspace.dependencies.render_aggregate(workspace.todo.records())
            self.assertTrue(inspect_workspace(workspace)["valid"])


if __name__ == "__main__":
    unittest.main()
