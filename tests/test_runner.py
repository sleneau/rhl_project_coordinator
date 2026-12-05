from __future__ import annotations

import argparse
import io
import json
import subprocess
import unittest
from contextlib import redirect_stdout
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import Mock, patch

from loops import run_agents


ROOT = Path(__file__).resolve().parents[1]


class RunnerTests(unittest.TestCase):
    def test_loop_defaults_to_unbounded_five_minute_cadence(self) -> None:
        args = run_agents.parse_args(["/tmp/workspace"])
        self.assertIsNone(args.iterations)
        self.assertEqual(args.interval_seconds, 300)

    def test_model_token_limit_is_detected_even_if_cli_exits_zero(self) -> None:
        self.assertIsNotNone(
            run_agents.terminal_model_error("context_length_exceeded", 0)
        )
        self.assertIsNone(run_agents.terminal_model_error("completed normally", 0))
        self.assertIsNotNone(run_agents.terminal_model_error("", 1))

    def test_invocation_without_arguments_prints_help(self) -> None:
        output = io.StringIO()
        with redirect_stdout(output), self.assertRaises(SystemExit) as exit_info:
            run_agents.parse_args([])
        self.assertEqual(exit_info.exception.code, 0)
        self.assertIn("five-minute cadence", output.getvalue())
        self.assertIn("--interval-seconds", output.getvalue())

    def test_processing_record_is_timestamped_txt_under_workspace(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            record = run_agents.processing_record_path(root)
            self.assertEqual(record.parent, root / "processing_records")
            self.assertRegex(record.name, r"^\d{8}T\d{6}Z-\d+-[0-9a-f]{8}\.txt$")

    def test_role_profile_includes_shared_and_only_selected_role(self) -> None:
        profile = run_agents.role_load_profile(ROOT / "docs/agent-load-requirements.md", "coding")
        self.assertIn("instructions.md", profile)
        self.assertIn("context-ledger", profile)
        self.assertNotIn("### architecture", profile)
        self.assertNotIn("### review", profile)

    def test_o_mlx_mistral_is_the_default_for_coding(self) -> None:
        preferences = run_agents.load_preferences()
        available = {
            "mlx-community/Mistral-Small-24B-Instruct-2501-4bit",
            "mlx-community/Llama-3.1-8B-Instruct-4bit",
        }
        runtime = run_agents.choose_runtime(
            "coding", backend="omlx", global_model=None, role_models={},
            available_omlx=available, preferences=preferences,
        )
        self.assertEqual(runtime["provider"], "omlx")
        self.assertTrue(runtime["model"].endswith("Mistral-Small-24B-Instruct-2501-4bit"))

    def test_decomposition_prefers_codex_in_auto_mode(self) -> None:
        preferences = run_agents.load_preferences()
        with patch.object(run_agents, "shutil_which", return_value="/usr/bin/codex"):
            runtime = run_agents.choose_runtime(
                "decomposition", backend="auto", global_model=None, role_models={},
                available_omlx={"Mistral-Small-24B-Instruct-2501-4bit"}, preferences=preferences,
            )
        self.assertEqual(runtime["provider"], "codex")

    def test_architecture_uses_local_mistral_by_default(self) -> None:
        preferences = run_agents.load_preferences()
        runtime = run_agents.choose_runtime(
            "architecture", backend="auto", global_model=None, role_models={},
            available_omlx={"Mistral-Small-24B-Instruct-2501-4bit"}, preferences=preferences,
        )
        self.assertEqual(runtime["provider"], "omlx")
        self.assertEqual(runtime["capability_tier"], "high")

    def test_role_override_beats_global_model_and_resolves_alias(self) -> None:
        preferences = run_agents.load_preferences()
        runtime = run_agents.choose_runtime(
            "coding", backend="omlx", global_model="Mistral-Small-24B-Instruct-2501-4bit",
            role_models={"coding": "llama"},
            available_omlx={"mlx-community/Llama-3.1-8B-Instruct-4bit"}, preferences=preferences,
        )
        self.assertEqual(runtime["provider"], "omlx")
        self.assertEqual(runtime["capability_tier"], "standard")
        self.assertTrue(runtime["model"].endswith("Llama-3.1-8B-Instruct-4bit"))

    def test_review_routing_respects_workspace_minimum_capability(self) -> None:
        preferences = run_agents.load_preferences()
        available = {"Mistral-Small-24B-Instruct-2501-4bit"}
        runtime = run_agents.choose_runtime(
            "review", backend="omlx", global_model=None, role_models={},
            available_omlx=available, preferences=preferences, minimum_review_tier="high",
        )
        self.assertEqual(runtime["capability_tier"], "high")
        with self.assertRaises(run_agents.RunnerError):
            run_agents.choose_runtime(
                "review", backend="omlx", global_model=None, role_models={},
                available_omlx=available, preferences=preferences, minimum_review_tier="frontier",
            )

    def test_invocation_is_ephemeral_and_local_provider_does_not_use_global_config(self) -> None:
        command, environment = run_agents.invocation_command(
            {"provider": "omlx", "model": "Mistral-Small-24B-Instruct-2501-4bit"},
            root=ROOT,
            code_dir=ROOT / "code",
            omlx_url="http://127.0.0.1:8000/v1",
            omlx_api_key=None,
        )
        self.assertIn("--ephemeral", command)
        self.assertIn("--ignore-user-config", command)
        self.assertIn('model_provider="omlx"', command)
        self.assertEqual(command[-1], "-")
        self.assertNotIn("OPENAI_API_KEY", environment)

    def test_invocation_passes_optional_local_api_key_without_exposing_it_in_args(self) -> None:
        command, environment = run_agents.invocation_command(
            {"provider": "omlx", "model": "Mistral-Small-24B-Instruct-2501-4bit"},
            root=ROOT,
            code_dir=ROOT / "code",
            omlx_url="http://127.0.0.1:8000/v1",
            omlx_api_key="local-test-key",
        )
        self.assertTrue(any('env_key="OMLX_API_KEY"' in argument for argument in command))
        self.assertNotIn("local-test-key", command)
        self.assertEqual(environment["OMLX_API_KEY"], "local-test-key")


class SubmissionVerificationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        base = Path(self.temporary.name)
        self.root = base / "checkout"
        self.root.mkdir()
        self.remote = base / "remote.git"
        self.git("init", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.com")
        self.git("commit", "--allow-empty", "-m", "Initial state")
        self.git("init", "--bare", str(self.remote))
        self.git("remote", "add", "origin", str(self.remote))
        self.git("push", "-u", "origin", "main")
        self.claim = {"item_id": "prompt-1", "lease_id": "lease-1", "generation": 1}
        self.manifest = {
            "review_id": "review-1", "item_id": "prompt-1",
            "producer_agent_id": "producer-1", "producer_lease_id": "lease-1",
            "coordination_candidate_commit": self.git("rev-parse", "HEAD").strip(),
            "status": "processing", "phase": "awaiting-reviewer",
        }

    def git(self, *args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=self.root, text=True, capture_output=True, check=True,
        ).stdout

    def write(self, path: str, value: dict) -> None:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(value), encoding="utf-8")

    def publish(self) -> None:
        self.git("add", "-A")
        self.git("commit", "-m", "Publish protocol records")
        self.git("push", "origin", "main")

    def verify(self, *, stage: str = "producer", agent_id: str = "producer-1") -> str:
        return run_agents.verify_submission(
            root=self.root, config={}, claim=self.claim, stage=stage, agent_id=agent_id,
        )

    def test_zero_exit_without_submission_is_not_completion(self) -> None:
        with self.assertRaisesRegex(run_agents.RunnerError, "without a published producer submission"):
            self.verify()

    def test_runner_records_failure_instead_of_success_when_submission_is_missing(self) -> None:
        claim = {**self.claim, "role_path": "agents/architecture.md"}
        candidate = {**claim, "stage": "producer", "kind": "prompt"}
        process = Mock(returncode=0, stdin=io.StringIO(), stdout=io.StringIO("Please confirm.\n"))
        process.poll.return_value = 0
        tools = self.root / "tools"
        tools.mkdir()
        (tools / "pf-fail").touch()
        recorder = run_agents.RunRecorder(self.root / "record.txt")
        with (
            redirect_stdout(io.StringIO()),
            patch.object(run_agents, "claim_candidate", return_value=claim),
            patch.object(run_agents, "make_prompt", return_value="Work on this claim"),
            patch.object(run_agents, "invocation_command", return_value=(["codex", "-"], {})),
            patch.object(run_agents.subprocess, "Popen", return_value=process),
            patch.object(run_agents, "LeaseHeartbeat") as heartbeat,
            patch.object(run_agents, "verify_submission", side_effect=run_agents.RunnerError("missing submission")),
            patch.object(run_agents, "run_json", return_value={}) as fail_tool,
        ):
            heartbeat.return_value.error = None
            result = run_agents.execute_agent(
                args=run_agents.parse_args([str(self.root)]), root=self.root, tools_dir=tools,
                code_dir=self.root, candidate=candidate,
                runtime={"provider": "codex", "model": ""}, agent_id="producer-1", config={},
                recorder=recorder, scheduler=run_agents.ScheduleClock(300, recorder),
            )
        recorder.close()
        self.assertEqual(result, 1)
        failure_command = fail_tool.call_args.args[0]
        self.assertIn(str(tools / "pf-fail"), failure_command)
        self.assertIn("lease-1", failure_command)
        output = (self.root / "record.txt").read_text()
        self.assertNotIn("SUCCESS", output)
        self.assertIn("FAILURE RECORDED", output)

    def test_unpublished_manifest_is_not_completion(self) -> None:
        self.write("reviews/pending/review-1.json", self.manifest)
        self.git("add", "-A")
        self.git("commit", "-m", "Unpublished submission")
        with self.assertRaises(run_agents.RunnerError):
            self.verify()

    def test_previous_lease_submission_does_not_complete_current_lease(self) -> None:
        self.manifest["producer_lease_id"] = "old-lease"
        self.write("reviews/pending/review-1.json", self.manifest)
        self.publish()
        with self.assertRaises(run_agents.RunnerError):
            self.verify()

    def test_published_submission_is_found_after_leaving_work_branch(self) -> None:
        self.write("reviews/pending/review-1.json", self.manifest)
        self.publish()
        self.git("switch", "--detach", "HEAD~1")
        self.assertEqual(self.verify(), "review-1")

    def test_review_requires_published_report_for_current_reviewer_generation(self) -> None:
        self.claim = {"review_id": "review-1", "generation": 2}
        self.manifest.update({
            "reviewer_agent_id": "reviewer-1", "review_lease_generation": 2,
            "status": "reviewed", "phase": "awaiting-human",
            "review_report_json_path": "reviews/reports/review-1/report.json",
        })
        self.write("reviews/mandatory/review-1.json", self.manifest)
        self.publish()
        with self.assertRaises(run_agents.RunnerError):
            self.verify(stage="review", agent_id="reviewer-1")
        self.write("reviews/reports/review-1/report.json", {
            "review_id": "review-1", "reviewer_agent_id": "reviewer-1", "verdict": "needs-human",
        })
        self.publish()
        self.assertEqual(self.verify(stage="review", agent_id="reviewer-1"), "review-1")
        self.claim["generation"] = 3
        with self.assertRaises(run_agents.RunnerError):
            self.verify(stage="review", agent_id="reviewer-1")


if __name__ == "__main__":
    unittest.main()
