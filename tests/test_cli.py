import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class CliSmokeTests(unittest.TestCase):
    def test_package_help_cli_smoke(self) -> None:
        completed = subprocess.run(
            [sys.executable, "-m", "agent_harness", "--help"],
            cwd=ROOT,
            text=True,
            capture_output=True,
            timeout=10,
            check=False,
        )

        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("usage: agent-harness", completed.stdout)
        for command in ("health", "route", "run", "benchmark"):
            self.assertIn(command, completed.stdout)

    def test_package_route_cli_smoke(self) -> None:
        completed = subprocess.run(
            [sys.executable, "-m", "agent_harness", "route", "--prompt", "run a bash command", "--json"],
            cwd=ROOT,
            text=True,
            capture_output=True,
            timeout=10,
            check=False,
        )

        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn('"selected":', completed.stdout)

    def test_legacy_router_cli_smoke(self) -> None:
        completed = subprocess.run(
            [sys.executable, str(ROOT / "router.py"), "list files"],
            cwd=ROOT,
            text=True,
            capture_output=True,
            timeout=10,
            check=False,
        )

        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("Type: tool", completed.stdout)

    def test_legacy_harness_usage_smoke(self) -> None:
        completed = subprocess.run(
            [sys.executable, str(ROOT / "synergistic_harness.py")],
            cwd=ROOT,
            text=True,
            capture_output=True,
            timeout=10,
            check=False,
        )

        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("Usage:", completed.stdout)

    def test_benchmark_uses_routing_candidate(self) -> None:
        from agent_harness.routing import VectorRouter, default_candidates

        router = VectorRouter(default_candidates())
        decision = router.route("run a bash command to list files")

        self.assertIsNotNone(decision.selected)
        self.assertIn("terminal", decision.selected.skills)


if __name__ == "__main__":
    unittest.main()
