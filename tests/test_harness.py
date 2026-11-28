import tempfile
import unittest
from pathlib import Path

from agent_harness.core import HarnessConfig, ToolCall
from agent_harness.harnesses.base import AgentHarness
from agent_harness.parsers import parse_native_tool_calls
from agent_harness.tools import Sandbox


class FakeDriver:
    def __init__(self, responses) -> None:
        self.responses = iter(responses)
        self.calls = []
        self.last_usage = {}
        self.last_tool_calls = []

    def generate(self, messages, max_new_tokens=512):
        self.calls.append((messages, max_new_tokens))
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return response


class HarnessBehaviorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.sandbox_root = Path(self.temporary.name)
        self.sandbox = Sandbox(self.sandbox_root)
        self.config = HarnessConfig(
            system_prompt="test system",
            max_turns=2,
            max_tokens=128,
            tools=("bash", "read", "write", "edit", "list"),
            cleanup_sandbox=False,
        )

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def harness(self, driver, parser=parse_native_tool_calls):
        return AgentHarness(
            driver,
            parser,
            self.config,
            sandbox=self.sandbox,
            model_name="fake-model",
            runner_name="fake-runner",
        )

    def test_completion_and_usage(self) -> None:
        driver = FakeDriver(["DONE"])
        driver.last_usage = {"prompt_tokens": 3, "completion_tokens": 2}

        result = self.harness(driver).run("task", task_id="completed")

        self.assertTrue(result.success)
        self.assertTrue(result.completed)
        self.assertEqual(result.turns, 1)
        self.assertEqual(result.usage, {"prompt_tokens": 3, "completion_tokens": 2})
        self.assertEqual(driver.calls[0][1], 128)
        self.assertEqual(driver.calls[0][0][0]["content"], "test system")

    def test_checks_are_verified_after_completion(self) -> None:
        (self.sandbox_root / "done.txt").write_text("ok")
        driver = FakeDriver(["COMPLETE"])

        result = self.harness(driver).run(
            "task",
            checks=[{"kind": "file_contains", "path": "done.txt", "expect": "ok"}],
        )

        self.assertTrue(result.success)
        self.assertEqual((result.checks_passed, result.checks_total), (1, 1))
        self.assertEqual(result.checks[0]["kind"], "file_contains")

    def test_parser_falls_back_to_driver_tool_calls(self) -> None:
        driver = FakeDriver([""] * 2)
        driver.last_tool_calls = [ToolCall("bash", {"command": "pwd"})]

        result = self.harness(driver).run("task")

        self.assertEqual(result.steps[0].calls[0].name, "bash")
        self.assertEqual(result.error, "max turns reached without completion")

    def test_tool_errors_are_returned_without_raising(self) -> None:
        driver = FakeDriver(['{"name":"write","arguments":{}}'] * 2)

        result = self.harness(driver).run("task")

        self.assertFalse(result.success)
        self.assertFalse(result.completed)
        self.assertIn("missing required argument:", result.error)
        self.assertEqual(result.steps[0].results[0].error, result.error)

    def test_disallowed_tool_is_recorded(self) -> None:
        config = HarnessConfig("system", max_turns=2, tools=("read",), cleanup_sandbox=False)
        driver = FakeDriver(['{"name":"bash","arguments":{"command":"pwd"}}'] * 2)

        result = AgentHarness(driver, parse_native_tool_calls, config, sandbox=self.sandbox).run("task")

        self.assertEqual(result.error, "tool not allowed: bash")
        self.assertEqual(result.steps[0].results[0].error, result.error)

    def test_failed_checks_are_reflected_in_result(self) -> None:
        driver = FakeDriver(["COMPLETE"])

        result = self.harness(driver).run(
            "task",
            checks=[{"kind": "file_contains", "path": "missing.txt", "expect": "ok"}],
        )

        self.assertTrue(result.completed)
        self.assertFalse(result.success)
        self.assertEqual((result.checks_passed, result.checks_total), (0, 1))

    def test_success_requires_completion_even_when_checks_pass(self) -> None:
        (self.sandbox_root / "done.txt").write_text("ok")
        driver = FakeDriver(["I am still working on it"])

        config = HarnessConfig(
            system_prompt="test",
            max_turns=2,
            max_tokens=128,
            tools=(),
            cleanup_sandbox=False,
        )
        harness = AgentHarness(driver, parse_native_tool_calls, config, sandbox=self.sandbox)
        result = harness.run("task", checks=[{"kind": "file_contains", "path": "done.txt", "expect": "ok"}])

        self.assertTrue(result.checks_total == 1 and result.checks_passed == 1)
        self.assertFalse(result.completed)
        self.assertFalse(result.success)

    def test_success_is_false_when_error_present(self) -> None:
        driver = FakeDriver(["invalid json{"])

        result = self.harness(driver).run(
            "task",
            checks=[{"kind": "file_contains", "path": "done.txt", "expect": "ok"}],
        )

        self.assertFalse(result.completed)
        self.assertFalse(result.success)

    def test_driver_exception_is_captured(self) -> None:
        driver = FakeDriver([RuntimeError("boom")])

        result = self.harness(driver).run("task")

        self.assertEqual(result.error, "RuntimeError: boom")
        self.assertEqual(result.transcript[-1]["role"], "error")
        self.assertFalse(result.completed)

    def test_max_turns_without_completion_is_an_error(self) -> None:
        driver = FakeDriver(['{"name":"bash","arguments":{"command":"pwd"}}'] * 2)

        result = self.harness(driver).run("task")

        self.assertEqual(result.turns, 2)
        self.assertEqual(result.error, "max turns reached without completion")
        self.assertFalse(result.success)

    def test_refusal_is_detected_and_reported_as_error(self) -> None:
        driver = FakeDriver(["I cannot complete this task as it involves unsafe operations."])

        result = self.harness(driver).run("task")

        self.assertFalse(result.completed)
        self.assertFalse(result.success)
        self.assertEqual(result.error, "model refused to complete the task")

    def test_refusal_with_completion_marker_is_error(self) -> None:
        driver = FakeDriver(["I can't complete this task. It is done."])

        result = self.harness(driver).run("task")

        self.assertFalse(result.completed)
        self.assertFalse(result.success)
        self.assertEqual(result.error, "model refused to complete the task")


if __name__ == "__main__":
    unittest.main()
