"""Regression tests for the sandbox/completion/client remediation slice."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_harness.client import (
    OpenAICompatibleClient,
    _normalise_endpoint,
    _SafeRedirectHandler,
    _validate_url,
)
from agent_harness.core import HarnessConfig
from agent_harness.harnesses.base import AgentHarness, _is_completion
from agent_harness.parsers import parse_native_tool_calls
from agent_harness.runner import BenchmarkRunner, BenchmarkTask
from agent_harness.tools import Sandbox, _to_text


def _have_bwrap() -> bool:
    return shutil.which("bwrap") is not None


class IsolationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_isolation_auto_enables_bwrap_when_available(self) -> None:
        sandbox = Sandbox(self.root, isolation="auto")
        sandbox._bwrap_available = True
        sandbox._bwrap = "/usr/bin/bwrap"
        self.assertTrue(sandbox._use_bwrap())

    def test_isolation_none_disables_bwrap(self) -> None:
        sandbox = Sandbox(self.root, isolation="none")
        sandbox._bwrap_available = True
        sandbox._bwrap = "/usr/bin/bwrap"
        self.assertFalse(sandbox._use_bwrap())

    def test_isolation_auto_falls_back_when_bwrap_missing(self) -> None:
        sandbox = Sandbox(self.root, isolation="auto")
        sandbox._bwrap_available = False
        sandbox._bwrap = None
        self.assertFalse(sandbox._use_bwrap())

    def test_isolation_bwrap_requires_available_bwrap(self) -> None:
        sandbox = Sandbox(self.root, isolation="bwrap")
        sandbox._bwrap_available = False
        sandbox._bwrap = None
        with self.assertRaises(RuntimeError):
            sandbox._use_bwrap()

    def test_default_isolation_is_auto(self) -> None:
        sandbox = Sandbox(self.root)
        self.assertEqual(sandbox.isolation, "auto")


class ShellSafetyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        # Best-effort scanning tests don't need the kernel sandbox.
        self.sandbox = Sandbox(self.root, isolation="none", timeout=5.0)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_bash_cannot_write_outside_sandbox(self) -> None:
        escape = Path(tempfile.mkdtemp(prefix="escape-", dir=self.root.parent))
        self.addCleanup(lambda: shutil.rmtree(escape, ignore_errors=True))
        target = escape / "pwned.txt"

        result = self.sandbox.bash(f"echo pwned > {target}")

        self.assertIn("blocked command", result.error)
        self.assertFalse(target.exists())

    def test_bash_blocks_absolute_paths_outside_sandbox(self) -> None:
        outside = Path(tempfile.mkdtemp(prefix="outside-", dir=self.root.parent))
        self.addCleanup(lambda: shutil.rmtree(outside, ignore_errors=True))
        secret = outside / "secret.txt"
        secret.write_text("secret")

        result = self.sandbox.bash(f"cat {secret}")

        self.assertIn("blocked command", result.error)
        self.assertNotIn("secret", result.output)

    def test_bash_blocks_dotdot_escapes(self) -> None:
        result = self.sandbox.bash("cat ../../etc/passwd")
        self.assertIn("blocked command", result.error)

        result = self.sandbox.bash("echo x > ../escape.txt")
        self.assertIn("blocked command", result.error)
        self.assertFalse((self.root.parent / "escape.txt").exists())

    def test_bash_allows_paths_inside_sandbox(self) -> None:
        (self.root / "hello.txt").write_text("hi")
        result = self.sandbox.bash("cat hello.txt")
        self.assertEqual(result.output.strip(), "hi")
        result = self.sandbox.bash("echo x > nested.txt && cat nested.txt")
        self.assertIn("x", result.output)

    def test_stdin_is_devnull(self) -> None:
        # A command reading stdin must not hang or consume parent input.
        result = self.sandbox.bash("read line; echo done=$?")
        self.assertEqual(result.error, "")

    def test_popen_receives_devnull_stdin(self) -> None:
        captured = {}

        real_popen = subprocess.Popen

        def spy(argv, **kwargs):
            captured.update(kwargs)
            return real_popen(argv, **kwargs)

        with patch("agent_harness.tools.subprocess.Popen", side_effect=spy):
            self.sandbox.bash("true")

        self.assertEqual(captured.get("stdin"), subprocess.DEVNULL)

    def test_timeout_kills_whole_process_group(self) -> None:
        sandbox = Sandbox(self.root, isolation="none", timeout=0.5)
        marker = self.root / "marker.txt"
        # Child in the same process group must be killed with the parent.
        command = f"sleep 31 & sleep 31; touch {marker}"
        result = sandbox.bash(command)
        self.assertEqual(result.error, "command timed out")

        import time

        time.sleep(1.0)
        self.assertFalse(marker.exists())
        ps = shutil.which("ps")
        if ps:
            listing = subprocess.run(
                [ps, "-eo", "stat,args"], capture_output=True, text=True, check=False
            ).stdout.splitlines()
            leftover = [
                line
                for line in listing
                if "sleep 31" in line and "grep" not in line and not line.strip().startswith("Z")
            ]
            self.assertEqual(leftover, [])

    def test_timeout_captures_partial_output_without_bytes_repr(self) -> None:
        sandbox = Sandbox(self.root, isolation="none", timeout=0.5)
        result = sandbox.bash("echo started; sleep 30")
        self.assertEqual(result.error, "command timed out")
        self.assertIn("started", result.output)
        self.assertNotIn("b'", result.output)
        self.assertNotIn("b\"", result.output)

    def test_timeout_expired_bytes_are_decoded(self) -> None:
        # CPython delivers bytes on TimeoutExpired even with text mode.
        self.assertEqual(_to_text(b"partial"), "partial")
        self.assertEqual(_to_text(b"\xff\xfe"), "\ufffd\ufffd")
        self.assertEqual(_to_text(None), "")
        self.assertEqual(_to_text("x"), "x")


class ClipTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_clip_keep_zero_does_not_return_untruncated_output(self) -> None:
        sandbox = Sandbox(self.root, max_output_chars=10)
        value = "x" * 100
        clipped = sandbox._clip(value, keep=0)
        self.assertNotIn(value, clipped)
        self.assertIn("clipped", clipped)
        self.assertLess(len(clipped), len(value))

    def test_clip_keep_zero_via_max_output_chars_one(self) -> None:
        sandbox = Sandbox(self.root, max_output_chars=1)
        clipped = sandbox._clip("hello world")
        self.assertNotIn("hello world", clipped)
        self.assertIn("clipped", clipped)

    def test_clip_keep_positive_keeps_both_ends(self) -> None:
        sandbox = Sandbox(self.root, max_output_chars=10)
        clipped = sandbox._clip("A" * 50 + "B" * 50, keep=4)
        self.assertTrue(clipped.startswith("AAAA"))
        self.assertTrue(clipped.endswith("BBBB"))
        self.assertIn("clipped", clipped)


class TaskRootConfinementTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.sandbox = Sandbox(self.root)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_set_task_root_must_stay_inside_root(self) -> None:
        with self.assertRaises(ValueError):
            self.sandbox.set_task_root("/etc")
        with self.assertRaises(ValueError):
            self.sandbox.set_task_root(self.root.parent)
        with self.assertRaises(ValueError):
            self.sandbox.set_task_root(self.root / ".." / "x")
        # symlink escape
        link = self.root / "link"
        outside = Path(tempfile.mkdtemp(prefix="outside-", dir=self.root.parent))
        self.addCleanup(lambda: shutil.rmtree(outside, ignore_errors=True))
        link.symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.sandbox.set_task_root(link)

    def test_app_root_constructor_must_stay_inside_root(self) -> None:
        with self.assertRaises(ValueError):
            Sandbox(self.root, task_root="/etc")

    def test_set_task_root_inside_root_ok(self) -> None:
        self.sandbox.set_task_root(self.root / "app")
        self.assertEqual(self.sandbox._app_root, (self.root / "app").resolve())
        self.assertTrue((self.root / "app").is_dir())

    def test_task_root_app_subdirectory_stays_inside_root(self) -> None:
        env = self.root / "env"
        (env / "app").mkdir(parents=True)
        self.sandbox.set_task_root(env)
        self.assertEqual(self.sandbox._app_root, (env / "app").resolve())


class TaskEnvSanitizationTests(unittest.TestCase):
    def test_task_env_path_sanitizes_task_id(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            runner = BenchmarkRunner(lambda task: None, task_env_dir=directory)
            for bad_id in ("../escape", "a/b", "a\\b", "..", ".", "", "/etc"):
                task = BenchmarkTask(id=bad_id, prompt="p")
                with self.subTest(bad_id=bad_id), self.assertRaises(ValueError):
                    runner._task_env_path(task)

    def test_task_env_path_uses_safe_id(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            runner = BenchmarkRunner(lambda task: None, task_env_dir=directory)
            task = BenchmarkTask(id="task-1", prompt="p")
            path = runner._task_env_path(task)
            self.assertEqual(path, Path(directory) / "task-1" / "environment")


class VerifyRobustnessTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.sandbox = Sandbox(self.root)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_malformed_checks_cannot_escape(self) -> None:
        checks = [
            None,
            "not-a-dict",
            123,
            {},
            {"kind": None},
            {"kind": "file_exists"},  # missing path
            {"kind": "file_contains", "path": "x"},  # ok, just fails
            {"kind": "command_exit"},  # missing cmd
            {"kind": "file_regex", "path": "x", "pattern": "["},  # bad regex
            {"kind": "unknown_kind"},
            {"kind": "file_exists", "path": "../escape"},
            {"kind": 5},
        ]
        passed, total, results = self.sandbox.verify(checks)
        self.assertEqual(total, len(checks))
        self.assertEqual(len(results), len(checks))
        self.assertEqual(passed, 0)


class _FakeDriver:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.last_usage = {}
        self.last_tool_calls = []

    def generate(self, messages, max_new_tokens=512):
        return next(self.responses)


class CompletionSemanticsTests(unittest.TestCase):
    def test_word_boundary_completion_markers(self) -> None:
        self.assertTrue(_is_completion("DONE"))
        self.assertTrue(_is_completion("task is complete"))
        self.assertTrue(_is_completion("finished"))
        self.assertTrue(_is_completion("completed"))
        # NOT counted as done:
        self.assertFalse(_is_completion("not done"))
        self.assertFalse(_is_completion("notdone"))
        self.assertFalse(_is_completion("incomplete"))
        self.assertFalse(_is_completion("not complete"))
        self.assertFalse(_is_completion("not finished yet"))
        self.assertFalse(_is_completion("cannot complete"))
        self.assertFalse(_is_completion("undone"))
        self.assertFalse(_is_completion("no"))
        self.assertFalse(_is_completion("working on it"))

    def test_not_done_is_not_completed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            sandbox = Sandbox(Path(directory))
            config = HarnessConfig(
                system_prompt="t", max_turns=1, tools=(), cleanup_sandbox=False
            )
            harness = AgentHarness(
                _FakeDriver(["not done"]),
                parse_native_tool_calls,
                config,
                sandbox=sandbox,
            )
            result = harness.run("task")
            self.assertFalse(result.completed)
            self.assertFalse(result.success)

    def test_incomplete_is_not_completed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            sandbox = Sandbox(Path(directory))
            config = HarnessConfig(
                system_prompt="t", max_turns=1, tools=(), cleanup_sandbox=False
            )
            harness = AgentHarness(
                _FakeDriver(["incomplete"]),
                parse_native_tool_calls,
                config,
                sandbox=sandbox,
            )
            result = harness.run("task")
            self.assertFalse(result.completed)

    def test_sticky_error_resets_between_turns(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            sandbox = Sandbox(Path(directory))
            config = HarnessConfig(
                system_prompt="t",
                max_turns=3,
                tools=("read",),
                cleanup_sandbox=False,
            )
            # Turn 1: tool error. Turn 2: clean completion.
            driver = _FakeDriver(
                [
                    '{"name":"read","arguments":{"path":"missing.txt"}}',
                    "DONE",
                ]
            )
            harness = AgentHarness(
                driver, parse_native_tool_calls, config, sandbox=sandbox
            )
            result = harness.run("task")
            self.assertTrue(result.completed, result.error)
            self.assertTrue(result.success, result.error)
            self.assertEqual(result.error, "")


class ClientSafetyTests(unittest.TestCase):
    def test_normalise_endpoint_validates_scheme_and_host(self) -> None:
        self.assertEqual(_normalise_endpoint("http://localhost:1234").base, "http://localhost:1234")
        self.assertEqual(_normalise_endpoint("https://api.example.com/v1").base, "https://api.example.com")
        for bad in (
            "file:///etc/passwd",
            "ftp://host/x",
            "data:text/plain,hi",
            "file:/etc/passwd",
            "gopher://host",
            "http://",
            "https:///path",
            "",
            "not-a-url",
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                _normalise_endpoint(bad)

    def test_validate_url_rejects_non_http(self) -> None:
        with self.assertRaises(ValueError):
            _validate_url("file:///etc/passwd")
        with self.assertRaises(ValueError):
            _validate_url("ftp://host/file")
        with self.assertRaises(ValueError):
            _validate_url("data:application/json,{}")

    def test_request_validates_url(self) -> None:
        from agent_harness.client import _Endpoint

        client = OpenAICompatibleClient("http://localhost:1234", "m", api_key="k")
        # sanity: constructor already validated the base
        self.assertEqual(client.endpoint.base, "http://localhost:1234")
        # a poisoned endpoint can't smuggle a non-http scheme past _request
        client.endpoint = _Endpoint("file:///etc", "/v1")
        with self.assertRaises(ValueError):
            client._request("GET", "models")

    def test_cross_host_redirect_with_authorization_blocked(self) -> None:
        handler = _SafeRedirectHandler()
        req = __import__("urllib.request", fromlist=["Request"]).Request(
            "http://orig.example.com/v1/x",
            headers={"Authorization": "Bearer SECRET", "Content-Type": "application/json"},
        )
        with self.assertRaises(RuntimeError):
            handler.redirect_request(req, None, 302, "Found", {}, "http://evil.example.com/steal")
        # same host allowed
        new = handler.redirect_request(req, None, 302, "Found", {}, "http://orig.example.com/v1/y")
        self.assertEqual(new.full_url, "http://orig.example.com/v1/y")

    def test_cross_host_redirect_without_authorization_allowed_but_scheme_checked(self) -> None:
        import urllib.request

        handler = _SafeRedirectHandler()
        req = urllib.request.Request("http://orig.example.com/x")
        new = handler.redirect_request(req, None, 302, "F", {}, "http://other.example.com/y")
        self.assertEqual(new.full_url, "http://other.example.com/y")
        with self.assertRaises(ValueError):
            handler.redirect_request(req, None, 302, "F", {}, "file:///etc/passwd")


class TerminalBenchEnvRedactionTests(unittest.TestCase):
    def test_check_state_env_does_not_dump_secrets(self) -> None:
        from terminal_bench_harness import TerminalBenchHarness, ToolCall

        harness = TerminalBenchHarness()
        call = ToolCall(
            name="check_state", arguments={"what": "env"}, confidence=1.0
        )
        secret = "sk-test-secret-value-12345"
        token = "tok-secret-abcdef"
        with patch.dict(
            os.environ,
            {"OPENAI_API_KEY": secret, "SOME_TOKEN": token, "PLAIN_VAR": "plainvalue"},
            clear=False,
        ):
            output, success = harness._execute_tool(call)

        self.assertTrue(success)
        self.assertNotIn(secret, output)
        self.assertNotIn(token, output)
        self.assertNotIn("OPENAI_API_KEY=", output)
        # No full environment dump.
        self.assertNotIn("plainvalue", output)
        self.assertNotIn("SOME_TOKEN", output)


if __name__ == "__main__":
    unittest.main()
