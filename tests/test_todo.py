from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from prompt_factory.errors import ValidationError
from prompt_factory.todo import TaskRecord, TodoLedger


class TodoLedgerTests(unittest.TestCase):
    def test_records_are_stable_and_status_is_authoritative(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            ledger = TodoLedger(Path(directory) / "todo.md")
            ledger.add(TaskRecord("task-b", "1.2", "B", "work/b.md"))
            ledger.add(TaskRecord("task-a", "1.1", "A", "work/a.md"))
            ledger.set_status("task-a", "processing")
            ledger.canonicalize()

            records = ledger.records()
            self.assertEqual([item.id for item in records], ["task-a", "task-b"])
            self.assertEqual(records[0].status, "processing")

    def test_conflicting_duplicate_blocks_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "todo.md"
            ledger = TodoLedger(path)
            ledger.add(TaskRecord("task-a", "1", "A", "work/a.md"))
            block = path.read_text(encoding="utf-8").split(
                "<!-- prompt-factory:todo:v1 -->\n", 1
            )[1]
            with path.open("a", encoding="utf-8") as stream:
                stream.write(block.replace("unprocessed", "failed"))
            with self.assertRaises(ValidationError):
                ledger.records()


if __name__ == "__main__":
    unittest.main()

