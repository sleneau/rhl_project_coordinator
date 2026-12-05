from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from prompt_factory.gitops import git
from prompt_factory.setup import setup_workspace


class SetupWizardTests(unittest.TestCase):
    def test_wizard_clones_product_repository_to_default_independent_checkout(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            coordination_remote = root / "coordination.git"
            product_remote = root / "product.git"
            product_seed = root / "product-seed"
            working = root / "coordination-workspace"
            prompt = root / "application.md"
            prompt.write_text("Build a cloned example application.\n", encoding="utf-8")
            git(root, "init", "--bare", "--initial-branch=main", str(coordination_remote))
            git(root, "init", "--bare", "--initial-branch=main", str(product_remote))
            product_seed.mkdir()
            git(product_seed, "init", "-b", "main")
            git(product_seed, "config", "user.name", "Prompt Factory Test")
            git(product_seed, "config", "user.email", "prompt-factory-test@example.invalid")
            (product_seed / "README.md").write_text("Product source.\n", encoding="utf-8")
            git(product_seed, "add", "README.md")
            git(product_seed, "commit", "-m", "Initial product commit")
            git(product_seed, "remote", "add", "origin", str(product_remote))
            git(product_seed, "push", "-u", "origin", "main")

            answers = iter(
                [
                    str(working),
                    str(coordination_remote),
                    "1",
                    str(product_remote),
                    "",  # default working/code clone path
                    "",  # default product branch
                    str(prompt),
                    "y",
                    "y",
                    "n",
                ]
            )
            result = setup_workspace(input_fn=lambda _: next(answers), output_fn=lambda _: None)

            code_dir = working / "code"
            self.assertEqual(Path(str(result["code_dir"])), code_dir.resolve())
            self.assertTrue((code_dir / ".git").is_dir())
            self.assertEqual(git(code_dir, "remote", "get-url", "origin").stdout.strip(), str(product_remote))
            self.assertTrue(result["committed_and_pushed"])

    def test_wizard_initializes_registers_ingests_and_pushes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            coordination_remote = root / "coordination.git"
            product_remote = root / "product.git"
            product = root / "product-checkout"
            working = root / "coordination-workspace"
            prompt = root / "application.md"
            prompt.write_text("Build a small example application.\n", encoding="utf-8")

            git(root, "init", "--bare", "--initial-branch=main", str(coordination_remote))
            git(root, "init", "--bare", "--initial-branch=main", str(product_remote))
            product.mkdir()
            git(product, "init", "-b", "main")
            git(product, "config", "user.name", "Prompt Factory Test")
            git(product, "config", "user.email", "prompt-factory-test@example.invalid")
            (product / "README.md").write_text("Product source.\n", encoding="utf-8")
            git(product, "add", "README.md")
            git(product, "commit", "-m", "Initial product commit")
            git(product, "remote", "add", "origin", str(product_remote))
            git(product, "push", "-u", "origin", "main")

            answers = iter(
                [
                    str(working),
                    str(coordination_remote),
                    "2",
                    str(product),
                    str(product_remote),
                    "",  # default product branch
                    str(prompt),
                    "y",  # proceed with setup
                    "y",  # commit and push coordination workspace
                    "n",  # do not launch an unbounded loop in this test
                ]
            )
            messages: list[str] = []
            result = setup_workspace(input_fn=lambda _: next(answers), output_fn=messages.append)

            self.assertTrue(result["committed_and_pushed"])
            self.assertFalse(result["loop_started"])
            self.assertTrue((working / ".prompt-factory.json").is_file())
            self.assertTrue((working / "code-repositories.json").is_file())
            self.assertTrue((working / "prompt-dir" / "ledger" / f"{result['prompt_id']}.json").is_file())
            self.assertIn(
                "refs/heads/main",
                git(coordination_remote, "show-ref").stdout,
            )

    def test_cancelled_plan_does_not_create_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            prompt = root / "application.md"
            prompt.write_text("Build an app.\n", encoding="utf-8")
            answers = iter(
                [
                    str(root / "working"),
                    "ssh://example.invalid/coordination.git",
                    "1",
                    "ssh://example.invalid/product.git",
                    "",  # default clone path
                    "",
                    str(prompt),
                    "n",
                ]
            )
            result = setup_workspace(input_fn=lambda _: next(answers), output_fn=lambda _: None)
            self.assertTrue(result["cancelled"])
            self.assertFalse((root / "working").exists())


if __name__ == "__main__":
    unittest.main()
