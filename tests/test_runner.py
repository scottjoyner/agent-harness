import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_harness.core import TaskResult
from agent_harness.runner import BenchmarkRun, BenchmarkRunner, BenchmarkTask, load_tasks


class FakeHarness:
    def __init__(self, task) -> None:
        self.task = task

    def run(self, prompt, **kwargs):
        return TaskResult(
            task_id=self.task.id,
            model="fake",
            runner="fake",
            prompt=prompt,
            success=True,
            completed=True,
            checks_passed=len(self.task.checks),
            checks_total=len(self.task.checks),
            turns=1,
        )


class RunnerTests(unittest.TestCase):
    def test_task_validation_and_normalization(self) -> None:
        invalid = ({}, {"id": "only-id"}, {"prompt": "only-prompt"})
        for value in invalid:
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "id and prompt"):
                BenchmarkTask.from_dict(value)

        with self.assertRaisesRegex(ValueError, "checks must be an array"):
            BenchmarkTask.from_dict({"id": "1", "prompt": "task", "checks": "bad"})
        with self.assertRaisesRegex(ValueError, "tools must be an array"):
            BenchmarkTask.from_dict({"id": "1", "prompt": "task", "tools": "bad"})

        task = BenchmarkTask.from_dict(
            {
                "task_id": "normalized",
                "instruction": "do the work",
                "checks": [{"kind": "file_exists", "path": "out"}],
                "tools": ["bash"],
                "max_turns": "3",
                "skills": ["terminal"],
                "difficulty": "hard",
                "source": "fixture",
                "metadata": {"key": "value"},
            }
        )

        self.assertEqual(task.id, "normalized")
        self.assertEqual(task.prompt, "do the work")
        self.assertEqual(task.max_turns, 3)
        self.assertEqual(task.tools, ("bash",))
        self.assertEqual(task.metadata, {"key": "value"})

    def test_load_tasks_from_json_and_jsonl(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "tasks.json").write_text(
                json.dumps({"tasks": [{"id": "json", "prompt": "one", "checks": [{"kind": "file_exists", "path": "out"}], "tools": ["bash"]}]})
            )
            (root / "tasks.jsonl").write_text(
                '{"id":"jsonl","prompt":"two","checks":[{"kind":"file_exists","path":"out"}],"tools":["bash"]}\n{"id":"jsonl2","prompt":"three","checks":[{"kind":"file_exists","path":"out"}],"tools":["bash"]}\n'
            )

            tasks = load_tasks(root)

        self.assertEqual([task.id for task in tasks], ["json", "jsonl", "jsonl2"])

    def test_suite_runs_tasks_and_records_provenance(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "repo"
            runner = BenchmarkRunner(FakeHarness, repo_root=repo)
            task = BenchmarkTask("task-1", "prompt", tools=("bash",))
            provenance = {
                "revision": "abc123",
                "branch": "main",
                "dirty": False,
            }

            with patch("agent_harness.runner._git_metadata", return_value=provenance) as git_metadata:
                run = runner.run_suite([task], suite_id="suite", model="model")

            git_metadata.assert_called_once_with(repo)
            self.assertEqual(run.metadata["source"], provenance)

        self.assertEqual(run.results[0].task_id, "task-1")
        self.assertEqual(run.results[0].success, True)
        self.assertEqual(run.metadata["tasks"], [task.metadata])
        self.assertEqual(run.summary()["passed"], 1)

    def test_write_run_requires_output_dir(self) -> None:
        runner = BenchmarkRunner(FakeHarness)
        run = BenchmarkRun(
            schema_version=1,
            suite_id="suite",
            model="model",
            runner="runner",
            started_at="2026-01-01T00:00:00+00:00",
            finished_at="2026-01-01T00:00:00+00:00",
            duration_seconds=0.0,
            results=[],
        )

        with self.assertRaises(ValueError):
            runner.write_run(run)

    def test_output_path_cannot_escape_output_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "output"
            runner = BenchmarkRunner(FakeHarness, output_dir=output)
            run = BenchmarkRun(
                schema_version=1,
                suite_id="../escape",
                model="model",
                runner="runner",
                started_at="2026-01-01T00:00:00+00:00",
                finished_at="2026-01-01T00:00:00+00:00",
                duration_seconds=0.0,
                results=[],
            )

            with self.assertRaises(ValueError):
                runner.write_run(run)
            escaped = list(root.glob("escape_model_*.json"))
            self.assertEqual(escaped, [])


if __name__ == "__main__":
    unittest.main()
