from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from prompt_factory.code_repository import prepare_review_code, register_repository
from prompt_factory.coordination import Coordinator
from prompt_factory.errors import ReviewPolicyError
from prompt_factory.gitops import git
from prompt_factory.investigation import prepare_investigation, resolve_investigation
from prompt_factory.prompts import ingest_file
from prompt_factory.reviews import ReviewWorkflow
from prompt_factory.util import atomic_write_text, read_json, write_json
from prompt_factory.workspace import Workspace, initialize_workspace


def run(*command: str, cwd: Path | None = None) -> None:
    subprocess.run(command, cwd=cwd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def commit(repository: Path, message: str) -> None:
    git(repository, "add", "--all")
    git(repository, "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-m", message)


class ReviewWorkflowTests(unittest.TestCase):
    def test_code_revision_review_and_agent_approval(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "working"
            coordination_remote = base / "coordination.git"
            code_remote = base / "code.git"
            workspace = initialize_workspace(root)
            run("git", "init", "--bare", str(coordination_remote))
            run("git", "init", "--bare", str(code_remote))

            code = workspace.code_dir()
            atomic_write_text(code / "app.py", "VALUE = 1\n")
            commit(code, "Initial code")
            git(code, "remote", "add", "origin", str(code_remote))
            git(code, "push", "--set-upstream", "origin", "main")
            register_repository(workspace, repository_id="primary", clone_url=str(code_remote))
            workspace.add_task(name="Change value", description="Change VALUE to 2.", wbs="1.1.1", filename="change.md", task_id="task-change")
            commit(root, "Initialize coordination")
            git(root, "remote", "add", "origin", str(coordination_remote))
            git(root, "push", "--set-upstream", "origin", "main")

            claim = Coordinator(workspace).claim(agent_id="producer", checkout=True)
            context_path = root / "context-ledger" / "task-change.json"
            context = read_json(context_path)
            context["summary"] = ["Changed VALUE from 1 to 2."]
            write_json(context_path, context)
            Coordinator(workspace).commit_work(
                item_id="task-change",
                lease_id=str(claim["lease_id"]),
                agent_id="producer",
                message="Record candidate context",
                files=["context-ledger/task-change.json"],
            )
            git(code, "switch", "-c", "pf/task/task-change/revision-1")
            atomic_write_text(code / "app.py", "VALUE = 2\n")
            commit(code, "Change value")
            git(code, "push", "--set-upstream", "origin", "pf/task/task-change/revision-1")

            submitted = ReviewWorkflow(workspace).submit(
                item_id="task-change",
                lease_id=str(claim["lease_id"]),
                agent_id="producer",
                approval_policy="agent-may-approve",
                validation_summary=["unit tests passed"],
            )
            self.assertEqual(submitted["phase"], "awaiting-reviewer")
            git(root, "switch", "main")
            git(root, "pull", "--ff-only", "origin", "main")
            workspace = Workspace(root)
            self.assertEqual(
                read_json(root / "context-ledger" / "task-change.json")["summary"],
                [],
                "candidate coordination artifacts must remain isolated before approval",
            )
            git(code, "fetch", "origin", "main")
            self.assertEqual(
                git(code, "show", "origin/main:app.py").stdout,
                "VALUE = 1\n",
                "candidate product code must remain isolated before approval",
            )
            prepared = prepare_review_code(workspace, str(submitted["review_id"]))
            self.assertTrue(prepared["verified"])

            review_claim = ReviewWorkflow(workspace).claim_review(agent_id="reviewer", review_id=str(submitted["review_id"]), checkout=True)
            reviewed = ReviewWorkflow(workspace).submit_review(
                review_id=str(submitted["review_id"]),
                lease_id=str(review_claim["lease_id"]),
                agent_id="reviewer",
                verdict="approve",
                summary="The candidate satisfies the requirement.",
                requirements=["VALUE is 2"],
                implemented=["Updated app.py"],
                tests=["unit tests passed"],
                references=["app.py:1-1"],
            )
            self.assertEqual(reviewed["status"], "reviewed")
            final = ReviewWorkflow(workspace).decide(
                review_id=str(submitted["review_id"]),
                action="approve",
                actor_type="agent",
                actor_id="reviewer",
                summary="Approved after independent verification.",
            )
            self.assertEqual(final["status"], "processed")

            checkout = base / "final"
            run("git", "clone", "--branch", "main", str(coordination_remote), str(checkout))
            final_workspace = Workspace(checkout)
            self.assertEqual(final_workspace.todo.get("task-change").status, "processed")
            self.assertEqual(
                read_json(checkout / "context-ledger" / "task-change.json")["summary"],
                ["Changed VALUE from 1 to 2."],
            )
            git(code, "fetch", "origin", "main")
            self.assertEqual(git(code, "show", "origin/main:app.py").stdout, "VALUE = 2\n")
            resolved = read_json(checkout / "reviews" / "resolved" / f"{submitted['review_id']}.json")
            self.assertEqual(resolved["reviewer_agent_id"], "reviewer")
            self.assertEqual(resolved["status"], "processed")

    def test_review_rejection_is_mandatory_until_human_requests_revision(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "working"
            remote = base / "coordination.git"
            workspace = initialize_workspace(root)
            source = base / "requirement.md"
            atomic_write_text(source, "Describe the requested system.\n")
            prompt = ingest_file(workspace, source, prompt_type="level-1")
            commit(root, "Initialize prompt workspace")
            run("git", "init", "--bare", str(remote))
            git(root, "remote", "add", "origin", str(remote))
            git(root, "push", "--set-upstream", "origin", "main")

            claim = Coordinator(workspace).claim(agent_id="producer", checkout=True)
            atomic_write_text(root / "candidate-only.md", "Unapproved decomposition artifact.\n")
            Coordinator(workspace).commit_work(
                item_id=str(prompt["prompt_id"]),
                lease_id=str(claim["lease_id"]),
                agent_id="producer",
                message="Add candidate-only prompt artifact",
                files=["candidate-only.md"],
            )
            submitted = ReviewWorkflow(workspace).submit(
                item_id=str(prompt["prompt_id"]),
                lease_id=str(claim["lease_id"]),
                agent_id="producer",
                approval_policy="agent-may-approve",
                no_code=True,
            )
            git(root, "switch", "main")
            git(root, "pull", "--ff-only", "origin", "main")
            workspace = Workspace(root)
            with self.assertRaises(ReviewPolicyError):
                ReviewWorkflow(workspace).claim_review(
                    agent_id="small-reviewer",
                    review_id=str(submitted["review_id"]),
                    capability_tier="standard",
                    checkout=False,
                )
            claimed = ReviewWorkflow(workspace).claim_review(
                agent_id="reviewer",
                review_id=str(submitted["review_id"]),
                capability_tier="high",
                checkout=True,
            )
            reviewed = ReviewWorkflow(workspace).submit_review(
                review_id=str(submitted["review_id"]),
                lease_id=str(claimed["lease_id"]),
                agent_id="reviewer",
                verdict="reject",
                summary="The decomposition omitted a required constraint.",
                missing=["The required constraint"],
            )
            self.assertEqual(reviewed["phase"], "awaiting-human")

            inspection = base / "inspection"
            run("git", "clone", "--branch", "main", str(remote), str(inspection))
            mandatory = inspection / "reviews" / "mandatory" / f"{submitted['review_id']}.json"
            self.assertTrue(mandatory.exists())
            self.assertEqual(read_json(inspection / prompt["prompt_path"].replace("prompts/level-1/requirement.md", f"ledger/{prompt['prompt_id']}.json"))["status"], "reviewed")

            rejected = ReviewWorkflow(workspace).decide(
                review_id=str(submitted["review_id"]),
                action="reject",
                actor_type="human",
                actor_id="operator",
                summary="Reprocess with the omitted constraint.",
                resolution="request-investigation",
            )
            self.assertEqual(rejected["status"], "failed")
            final = base / "rejected"
            run("git", "clone", "--branch", "main", str(remote), str(final))
            final_workspace = Workspace(final)
            packet = prepare_investigation(final_workspace, str(prompt["prompt_id"]))
            self.assertEqual(packet["item"]["item_type"], "prompt")
            self.assertIn("Describe the requested system", packet["task_or_prompt"]["content"])
            self.assertTrue(packet["reviews"])
            resolution_record = resolve_investigation(
                final_workspace,
                item_id=str(prompt["prompt_id"]),
                agent_id="investigator",
                human_id="operator",
                resolution="revise",
                summary="The discussion confirmed the decomposition missed an explicit constraint.",
                instructions="Re-decompose the prompt while preserving its compatibility constraint.",
            )
            self.assertEqual(resolution_record["resolution"], "revise")
            updated = base / "investigation-resolved"
            run("git", "clone", "--branch", "main", str(remote), str(updated))
            reprocess = list((updated / "prompt-dir" / "reprocess").glob("*.json"))
            self.assertEqual(len(reprocess), 1)
            request = read_json(reprocess[0])
            self.assertEqual(request["source_item_id"], prompt["prompt_id"])
            self.assertIn("compatibility constraint", request["instructions"])
            ledger = read_json(updated / "prompt-dir" / "ledger" / f"{prompt['prompt_id']}.json")
            self.assertEqual(ledger["status"], "failed")

            git(final, "pull", "--ff-only", "origin", "main")
            final_workspace = Workspace(final)
            refactor = Coordinator(final_workspace).claim(agent_id="refactor", checkout=True)
            self.assertEqual(refactor["item_type"], "reprocess")
            request_path = final / str(refactor["target_path"])
            recovery_request = read_json(request_path)
            recovery_request["refactor_notes"] = "Applied the human-approved decomposition revision."
            write_json(request_path, recovery_request)
            Coordinator(final_workspace).commit_work(
                item_id=str(refactor["item_id"]),
                lease_id=str(refactor["lease_id"]),
                agent_id="refactor",
                message="Record reviewed recovery context",
                files=[str(refactor["target_path"])],
            )
            recovery_submission = ReviewWorkflow(final_workspace).submit(
                item_id=str(refactor["item_id"]),
                lease_id=str(refactor["lease_id"]),
                agent_id="refactor",
                approval_policy="human-required",
                no_code=True,
            )
            git(final, "switch", "main")
            git(final, "pull", "--ff-only", "origin", "main")
            final_workspace = Workspace(final)
            recovery_review = ReviewWorkflow(final_workspace).claim_review(
                agent_id="recovery-reviewer",
                review_id=str(recovery_submission["review_id"]),
                checkout=False,
            )
            ReviewWorkflow(final_workspace).submit_review(
                review_id=str(recovery_submission["review_id"]),
                lease_id=str(recovery_review["lease_id"]),
                agent_id="recovery-reviewer",
                verdict="approve",
                summary="The revised decomposition addresses the agreed failure.",
            )
            approved_recovery = ReviewWorkflow(final_workspace).decide(
                review_id=str(recovery_submission["review_id"]),
                action="approve",
                actor_type="human",
                actor_id="operator",
                summary="Approved the investigated revision.",
            )
            self.assertEqual(approved_recovery["status"], "processed")
            recovered = base / "recovered"
            run("git", "clone", "--branch", "main", str(remote), str(recovered))
            recovered_ledger = read_json(recovered / "prompt-dir" / "ledger" / f"{prompt['prompt_id']}.json")
            self.assertEqual(recovered_ledger["status"], "unprocessed")
            self.assertEqual(list((recovered / "prompt-dir" / "reprocess").glob("*.json")), [])
            self.assertFalse(
                (recovered / "candidate-only.md").exists(),
                "rejected coordination artifacts must never merge into main",
            )


if __name__ == "__main__":
    unittest.main()
