from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from prompt_factory.coordination import Coordinator
from prompt_factory.investigation import prepare_investigation, resolve_investigation
from prompt_factory.prompts import ingest_file
from prompt_factory.util import atomic_write_text, read_json
from prompt_factory.gitops import git
from prompt_factory.workspace import Workspace, initialize_workspace


def run(*command: str, cwd: Path | None = None) -> None:
    subprocess.run(command, cwd=cwd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def commit(repository: Path, message: str) -> None:
    git(repository, "add", "--all")
    git(repository, "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-m", message)


class InvestigationWorkflowTests(unittest.TestCase):
    def test_retry_records_discussion_and_reopens_failed_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "working"
            remote = base / "coordination.git"
            workspace = initialize_workspace(root)
            source = base / "feature.md"
            atomic_write_text(source, "Implement the approved feature.\n")
            prompt = ingest_file(workspace, source, prompt_type="level-1")
            commit(root, "Initialize coordination workspace")
            run("git", "init", "--bare", str(remote))
            git(root, "remote", "add", "origin", str(remote))
            git(root, "push", "--set-upstream", "origin", "main")

            claim = Coordinator(workspace).claim(agent_id="producer", checkout=True)
            failure = Coordinator(workspace).fail(
                item_id=str(prompt["prompt_id"]),
                lease_id=str(claim["lease_id"]),
                agent_id="producer",
                summary="The run stopped before completing the decomposition.",
            )
            self.assertEqual(failure["status"], "failed")

            git(root, "switch", "main")
            git(root, "pull", "--ff-only", "origin", "main")
            workspace = Workspace(root)
            packet = prepare_investigation(workspace, str(prompt["prompt_id"]))
            self.assertEqual(packet["failures"][0]["summary"], "The run stopped before completing the decomposition.")
            self.assertTrue(packet["environment_snapshots"])
            self.assertIn("Investigation Agent", packet["role_definition"])

            case = resolve_investigation(
                workspace,
                item_id=str(prompt["prompt_id"]),
                agent_id="investigator",
                human_id="operator",
                resolution="retry",
                summary="The human confirmed no requirement changes are needed; retry with a fresh lease.",
            )
            self.assertEqual(case["resolution"], "retry")
            final = base / "final"
            run("git", "clone", "--branch", "main", str(remote), str(final))
            ledger = read_json(final / "prompt-dir" / "ledger" / f"{prompt['prompt_id']}.json")
            self.assertEqual(ledger["status"], "unprocessed")
            case_record = read_json(final / "investigations" / "cases" / f"{case['case_id']}.json")
            self.assertEqual(case_record["human_id"], "operator")
            self.assertTrue(case_record["environment_snapshot_id"])
            failures = list((final / "prompt-dir" / "failure-ledger").glob("*.json"))
            self.assertEqual(len(failures), 1, "investigation must preserve the failure record")


if __name__ == "__main__":
    unittest.main()
