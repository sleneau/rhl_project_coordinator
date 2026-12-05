from __future__ import annotations

import subprocess
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

from prompt_factory.coordination import Coordinator
from prompt_factory.errors import LeaseExpiredError, LeaseMismatchError, ReviewPolicyError
from prompt_factory.gitops import git
from prompt_factory.util import read_json
from prompt_factory.workspace import Workspace, initialize_workspace


def run(*command: str, cwd: Path | None = None) -> None:
    subprocess.run(command, cwd=cwd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


class CoordinationIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        base = Path(self.temporary.name)
        self.root = base / "working"
        self.remote = base / "coordination.git"
        workspace = initialize_workspace(self.root)
        workspace.add_task(
            name="First task",
            description="Implement the first task.",
            wbs="1.1.1",
            filename="first-tasks.md",
            task_id="task-1",
        )
        workspace.add_task(
            name="Second task",
            description="Implement the second task.",
            wbs="1.1.2",
            filename="second-tasks.md",
            task_id="task-2",
        )
        git(self.root, "add", "--all")
        git(
            self.root,
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            "commit",
            "-m",
            "Initialize test workspace",
        )
        run("git", "init", "--bare", str(self.remote))
        git(self.root, "remote", "add", "origin", str(self.remote))
        git(self.root, "push", "--set-upstream", "origin", "main")
        self.workspace = Workspace(self.root)
        self.coordinator = Coordinator(self.workspace)
        self.started = datetime(2026, 1, 1, tzinfo=UTC)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_expired_lease_is_fenced_and_reclaimed_with_new_generation(self) -> None:
        first = self.coordinator.claim(
            agent_id="agent-1", checkout=False, now=self.started
        )
        renewed = self.coordinator.renew(
            item_id="task-1",
            lease_id=str(first["lease_id"]),
            agent_id="agent-1",
            now=self.started + timedelta(hours=5),
        )
        self.assertEqual(renewed["renewal_count"], 1)

        expiry = self.started + timedelta(hours=11)
        with self.assertRaises(LeaseExpiredError):
            self.coordinator.renew(
                item_id="task-1",
                lease_id=str(first["lease_id"]),
                agent_id="agent-1",
                now=expiry,
            )

        second = self.coordinator.claim(
            agent_id="agent-2", checkout=False, now=expiry
        )
        self.assertEqual(second["generation"], 2)
        self.assertEqual(second["replaced_lease_id"], first["lease_id"])
        self.assertNotEqual(second["work_branch"], first["work_branch"])

        with self.assertRaises(LeaseMismatchError):
            self.coordinator.renew(
                item_id="task-1",
                lease_id=str(first["lease_id"]),
                agent_id="agent-1",
                now=expiry + timedelta(minutes=1),
            )

        with self.assertRaises(ReviewPolicyError):
            self.coordinator.complete(
                item_id="task-1",
                lease_id=str(second["lease_id"]),
                agent_id="agent-2",
                message="Cannot bypass review",
                now=expiry + timedelta(minutes=1),
            )

        git(self.root, "fetch", "origin", "main")
        with tempfile.TemporaryDirectory() as checkout_dir:
            run("git", "clone", "--branch", "main", str(self.remote), checkout_dir)
            remote_workspace = Workspace(Path(checkout_dir))
            self.assertEqual(remote_workspace.todo.get("task-1").status, "processing")
            history = (
                Path(checkout_dir) / "lock-history" / "task-1" / "000001.json"
            )
            self.assertEqual(read_json(history)["lease_id"], first["lease_id"])

    def test_two_workers_merge_independent_todo_blocks(self) -> None:
        worker_two_root = Path(self.temporary.name) / "worker-two"
        run("git", "clone", "--branch", "main", str(self.remote), str(worker_two_root))
        worker_two = Workspace(worker_two_root)

        first = self.coordinator.claim(
            agent_id="agent-a", checkout=True, now=self.started
        )
        second_coordinator = Coordinator(worker_two)
        second = second_coordinator.claim(
            agent_id="agent-b", checkout=True, now=self.started
        )
        self.assertEqual(first["item_id"], "task-1")
        self.assertEqual(second["item_id"], "task-2")

        self.workspace.add_task(
            name="Child A",
            description="Child from agent A.",
            wbs="2.1",
            filename="child-a.md",
            task_id="child-a",
        )
        worker_two.add_task(
            name="Child B",
            description="Child from agent B.",
            wbs="2.2",
            filename="child-b.md",
            task_id="child-b",
        )
        first_files = [
            "todo.md",
            "work/child-a.md",
            "context-ledger/child-a.json",
            "prerequisites/child-a.json",
            "prerequisites.json",
        ]
        second_files = [
            "todo.md",
            "work/child-b.md",
            "context-ledger/child-b.json",
            "prerequisites/child-b.json",
            "prerequisites.json",
        ]
        self.coordinator.commit_work(
            item_id="task-1",
            lease_id=str(first["lease_id"]),
            agent_id="agent-a",
            message="Add child A",
            files=first_files,
            now=self.started + timedelta(minutes=5),
        )
        second_coordinator.commit_work(
            item_id="task-2",
            lease_id=str(second["lease_id"]),
            agent_id="agent-b",
            message="Add child B",
            files=second_files,
            now=self.started + timedelta(minutes=5),
        )
        # Both isolated branches retain their independent blocks. Submission,
        # not direct completion, is the boundary that merges them into main.
        for result, child in ((first, "child-a"), (second, "child-b")):
            final_root = Path(self.temporary.name) / f"checkout-{child}"
            run("git", "clone", "--branch", str(result["work_branch"]), str(self.remote), str(final_root))
            final = Workspace(final_root)
            self.assertEqual(final.todo.get(child).status, "unprocessed")

    def test_simultaneous_claims_retry_after_atomic_push_rejection(self) -> None:
        worker_two_root = Path(self.temporary.name) / "racing-worker"
        run("git", "clone", "--branch", "main", str(self.remote), str(worker_two_root))
        barrier = threading.Barrier(2)

        class RacingCoordinator(Coordinator):
            def __init__(self, workspace: Workspace) -> None:
                super().__init__(workspace)
                self.first_fetch = True

            def _fetch_main(self) -> None:
                super()._fetch_main()
                if self.first_fetch:
                    self.first_fetch = False
                    barrier.wait(timeout=10)

        first_coordinator = RacingCoordinator(self.workspace)
        second_coordinator = RacingCoordinator(Workspace(worker_two_root))
        with ThreadPoolExecutor(max_workers=2) as executor:
            first_future = executor.submit(
                first_coordinator.claim,
                agent_id="racing-agent-a",
                checkout=False,
                now=self.started,
            )
            second_future = executor.submit(
                second_coordinator.claim,
                agent_id="racing-agent-b",
                checkout=False,
                now=self.started,
            )
            results = [first_future.result(), second_future.result()]

        self.assertEqual({result["item_id"] for result in results}, {"task-1", "task-2"})
        self.assertEqual({result["generation"] for result in results}, {1})


if __name__ == "__main__":
    unittest.main()

