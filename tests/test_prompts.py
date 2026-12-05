from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from prompt_factory.errors import ValidationError
from prompt_factory.prompts import add_prompt, ingest_file, parse_prompt, scan_prompts
from prompt_factory.util import atomic_write_text
from prompt_factory.workspace import initialize_workspace


class PromptIngestionTests(unittest.TestCase):
    def test_two_line_header_idempotency_and_level_two_wbs(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = initialize_workspace(root / "working")
            source = root / "feature.md"
            atomic_write_text(source, "Build a careful feature.\n")
            first = ingest_file(workspace, source, prompt_type="level-1")
            managed = workspace.root / first["prompt_path"]
            lines = managed.read_text(encoding="utf-8").splitlines()
            self.assertTrue(lines[0].startswith("prompt_id: "))
            self.assertTrue(lines[1].startswith("ingested_at: "))
            second = ingest_file(workspace, managed)
            self.assertEqual(second["result"], "no-op")

            child = add_prompt(
                workspace,
                name="child",
                body="Implement the child.",
                parent_id=first["prompt_id"],
            )
            self.assertEqual(child["wbs"], f"{first['wbs']}.1")
            self.assertEqual(parse_prompt(workspace.root / child["prompt_path"])["prompt_type"], "level-2")

            text = managed.read_text(encoding="utf-8").replace("careful", "changed")
            atomic_write_text(managed, text)
            with self.assertRaises(ValidationError):
                ingest_file(workspace, managed)
            reprocessed = ingest_file(workspace, managed, reprocess=True)
            self.assertEqual(reprocessed["version"], 2)
            self.assertEqual(reprocessed["status"], "unprocessed")
            self.assertIn("version: 2", managed.read_text(encoding="utf-8").splitlines()[0])

    def test_external_scan_is_idempotent_and_supports_level_two_children(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = initialize_workspace(root / "working")
            level_one_dir = root / "incoming" / "features"
            level_one_dir.mkdir(parents=True)
            atomic_write_text(level_one_dir / "feature.md", "Build a feature.\n")

            first = scan_prompts(workspace, level_one_dir, prompt_type="level-1")
            second = scan_prompts(workspace, level_one_dir, prompt_type="level-1")
            self.assertEqual(first[0]["prompt_id"], second[0]["prompt_id"])
            self.assertEqual(second[0]["result"], "no-op")

            level_two_dir = root / "incoming" / "tasks"
            level_two_dir.mkdir(parents=True)
            atomic_write_text(level_two_dir / "one.md", "First child.\n")
            atomic_write_text(level_two_dir / "two.md", "Second child.\n")
            children = scan_prompts(
                workspace,
                level_two_dir,
                prompt_type="level-2",
                parent_id=first[0]["prompt_id"],
            )
            self.assertEqual([child["wbs"] for child in children], ["1.1", "1.2"])

            atomic_write_text(level_one_dir / "feature.md", "Changed feature.\n")
            with self.assertRaisesRegex(ValidationError, "--reprocess"):
                scan_prompts(workspace, level_one_dir, prompt_type="level-1")
            revised = scan_prompts(
                workspace,
                level_one_dir,
                prompt_type="level-1",
                reprocess=True,
            )
            self.assertEqual(revised[0]["prompt_id"], first[0]["prompt_id"])
            self.assertEqual(revised[0]["version"], 2)


if __name__ == "__main__":
    unittest.main()
