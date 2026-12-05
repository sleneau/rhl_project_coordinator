from __future__ import annotations

import argparse
import io
import unittest
from contextlib import redirect_stdout
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch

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


if __name__ == "__main__":
    unittest.main()
