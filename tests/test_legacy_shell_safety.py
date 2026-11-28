"""Command-injection and compatibility tests for legacy shell-execution remediation.

Covers the legacy harness scripts that were deliberately left untouched by the
prior remediation slice and are now hardened:

- ``terminal_bench_harness.py``: ``_execute_tool`` bash / ``search_files`` / ``check_state``
- ``synergistic_harness.py``: ``execute_tool`` bash / ``search`` / tool-call JSON parsing
- ``simple_dual.py``: ``_run_shell_free``
- ``fast_bench*.py``: ``_run_shell_free`` / ``_run_chained`` / ``run_command``

Goals verified here:

1. No ``shell=True``: subprocesses are invoked argv-based, never through a shell.
2. ``timeout`` is always enforced and ``stdin=subprocess.DEVNULL`` is passed.
3. Command-injection attempts (quotes, spaces, shell metacharacters such as
   ``;``, ``&&``, ``||``, ``|``, ``>``, ``>>``, ``$(...)``, backticks) in paths
   and patterns cannot smuggle extra commands or alter argument boundaries.
4. Normal behavior is unchanged: outputs and return shapes are compatible.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import terminal_bench_harness
import synergistic_harness
import simple_dual
import fast_bench
import fast_bench_v2
import fast_bench_v3
import fast_bench_v4
import fast_bench_v5
import fast_bench_v6
import fast_bench_v7


FAST_BENCH_V1_V4 = (fast_bench, fast_bench_v2, fast_bench_v3, fast_bench_v4)
FAST_BENCH_CHAINED = (fast_bench_v5, fast_bench_v6, fast_bench_v7)

# Injection payloads appended around/inside otherwise-inert arguments.
INJECTION_SUFFIXES = (
    "; touch {marker}",
    "&& touch {marker}",
    "|| touch {marker}",
    "| touch {marker}",
    "> {marker}",
    ">> {marker}",
    "$(touch {marker})",
    "`touch {marker}`",
    "\n touch {marker}",
    "'; touch {marker}; '",
    '"; touch {marker}; "',
    "'; touch {marker} #",
    '" ; touch {marker} #',
)


class TempDirMixin(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="legacy-shell-")
        self.root = Path(self.temporary.name)
        self.marker = self.root / "PWNED_INJECTED"
        self.addCleanup(self.temporary.cleanup)

    def assert_marker_absent(self) -> None:
        self.assertFalse(
            self.marker.exists(),
            f"command injection created marker file: {self.marker}",
        )


def _completed(stdout: str = "", stderr: str = "", returncode: int = 0) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)


# ---------------------------------------------------------------------------
# terminal_bench_harness.py
# ---------------------------------------------------------------------------


class TerminalBenchBashTests(TempDirMixin):
    def setUp(self) -> None:
        super().setUp()
        self.harness = terminal_bench_harness.TerminalBenchHarness()

    def _bash(self, command: str):
        call = terminal_bench_harness.ToolCall(name="bash", arguments={"command": command}, confidence=1.0)
        return self.harness._execute_tool(call)

    def test_normal_command_unchanged(self) -> None:
        output, success = self._bash("echo hello world")
        self.assertTrue(success)
        self.assertEqual(output, "hello world\n")

    def test_quotes_and_spaces_in_arguments_unchanged(self) -> None:
        output, success = self._bash("echo 'a b' \"c d\" 'e;f' 'g|h' 'i&&j' 'k>l'")
        self.assertTrue(success)
        self.assertEqual(output.strip(), "a b c d e;f g|h i&&j k>l")

    def test_stderr_is_appended_and_returncode_maps_to_success(self) -> None:
        output, success = self._bash("ls /definitely/not/a/real/dir")
        self.assertFalse(success)
        self.assertTrue(output)  # stderr text preserved

    def test_nonzero_exit_is_failure_not_crash(self) -> None:
        output, success = self._bash("false")
        self.assertFalse(success)

    def test_empty_command_is_noop_success(self) -> None:
        output, success = self._bash("")
        self.assertTrue(success)
        self.assertEqual(output, "")

    def test_unbalanced_quotes_do_not_raise(self) -> None:
        output, success = self._bash("echo 'unterminated")
        self.assertFalse(success)  # shlex ValueError -> ("Error: ...", False)
        self.assertTrue(output.startswith("Error:"))

    def test_command_injection_attempts_do_not_execute_extra_commands(self) -> None:
        for suffix in INJECTION_SUFFIXES:
            with self.subTest(suffix=suffix):
                payload = suffix.format(marker=str(self.marker))
                output, success = self._bash(f"echo safe{payload}")
                self.assert_marker_absent()

    def test_metacharacter_command_separators_are_literal_arguments(self) -> None:
        # No shell: `;`, `&&`, `|`, `>` in the command cannot chain/redirect.
        for command in (
            f"echo safe; touch {self.marker}",
            f"echo safe && touch {self.marker}",
            f"echo safe || touch {self.marker}",
            f"echo safe | touch {self.marker}",
            f"echo safe > {self.marker}",
            f"echo safe >> {self.marker}",
            f"echo $(touch {self.marker})",
            f"echo `touch {self.marker}`",
        ):
            with self.subTest(command=command):
                self._bash(command)
                self.assert_marker_absent()

    def test_argv_based_subprocess_no_shell_timeout_stdin_devnull(self) -> None:
        with patch.object(terminal_bench_harness.subprocess, "run", return_value=_completed("ok")) as mock_run:
            output, success = self._bash("echo hi there")
        self.assertTrue(success)
        self.assertEqual(output, "ok")
        args, kwargs = mock_run.call_args
        argv = args[0] if args else kwargs.get("args")
        self.assertIsInstance(argv, list, "must pass argv list, not a shell string")
        self.assertEqual(argv, ["echo", "hi", "there"])
        self.assertIs(kwargs.get("shell", False), False, "shell=True must not be used")
        self.assertIn("timeout", kwargs)
        self.assertEqual(kwargs["timeout"], 30)
        self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)

    def test_return_shape_is_tuple_str_bool(self) -> None:
        output, success = self._bash("echo x")
        self.assertIsInstance(output, str)
        self.assertIsInstance(success, bool)


class TerminalBenchSearchFilesTests(TempDirMixin):
    def setUp(self) -> None:
        super().setUp()
        self.harness = terminal_bench_harness.TerminalBenchHarness()
        self.search_dir = self.root / "search root with spaces"
        self.search_dir.mkdir()
        (self.search_dir / "alpha.py").write_text("print('a')\n")
        (self.search_dir / "beta.py").write_text("print('b')\n")
        (self.search_dir / "gamma.txt").write_text("text\n")
        nested = self.search_dir / "nested dir"
        nested.mkdir()
        (nested / "delta.py").write_text("print('d')\n")

    def _search(self, pattern: str, path: str):
        call = terminal_bench_harness.ToolCall(
            name="search_files", arguments={"pattern": pattern, "path": path}, confidence=1.0
        )
        return self.harness._execute_tool(call)

    def test_normal_pattern_unchanged(self) -> None:
        output, success = self._search("*.py", str(self.search_dir))
        self.assertTrue(success)
        self.assertIn("alpha.py", output)
        self.assertIn("beta.py", output)
        self.assertIn("delta.py", output)
        self.assertNotIn("gamma.txt", output)
        # -type f only files; output shape = raw find stdout string
        self.assertIsInstance(output, str)

    def test_default_pattern_and_path_still_work(self) -> None:
        call = terminal_bench_harness.ToolCall(name="search_files", arguments={}, confidence=1.0)
        output, success = self.harness._execute_tool(call)
        self.assertIsInstance(output, str)
        self.assertIsInstance(success, bool)

    def test_path_with_spaces_and_metacharacters_is_literal(self) -> None:
        tricky = self.root / "dir with space;touch x"
        tricky.mkdir()
        (tricky / "needle.py").write_text("x = 1\n")
        output, success = self._search("*.py", str(tricky))
        self.assertTrue(success)
        self.assertIn("needle.py", output)
        self.assert_marker_absent()

    def test_pattern_injection_attempts_do_not_execute_commands(self) -> None:
        patterns = (
            "*.py'; touch {marker}; echo '",
            "*.py'; touch {marker}; '",
            '*.py"; touch {marker}; "',
            "*.py; touch {marker}",
            "*.py && touch {marker}",
            "*.py || touch {marker}",
            "*.py | touch {marker}",
            "$(touch {marker})",
            "`touch {marker}`",
            "*.py -or -name * ; touch {marker}",
            "*.py\n touch {marker}",
            "*.py' -o -name '*",
        )
        for pattern in patterns:
            with self.subTest(pattern=pattern):
                output, success = self._search(pattern.format(marker=str(self.marker)), str(self.search_dir))
                self.assert_marker_absent()
                self.assertIsInstance(output, str)

    def test_path_injection_attempts_do_not_execute_commands(self) -> None:
        paths = (
            str(self.search_dir) + "; touch {marker}",
            str(self.search_dir) + " && touch {marker}",
            str(self.search_dir) + " || touch {marker}",
            str(self.search_dir) + " | touch {marker}",
            str(self.search_dir) + "' ; touch {marker} ; '",
            str(self.search_dir) + '" ; touch {marker} ; "',
            str(self.search_dir) + "/$(touch {marker})",
            str(self.search_dir) + "/`touch {marker}`",
            str(self.search_dir) + "; touch {marker}; #",
        )
        for path in paths:
            with self.subTest(path=path):
                output, success = self._search("*.py", path.format(marker=str(self.marker)))
                self.assert_marker_absent()

    def test_argv_based_find_no_shell_timeout_stdin_devnull(self) -> None:
        with patch.object(terminal_bench_harness.subprocess, "run", return_value=_completed("")) as mock_run:
            self._search("*.py; rm -rf /", str(self.search_dir) + " x;y")
        args, kwargs = mock_run.call_args
        argv = args[0] if args else kwargs.get("args")
        self.assertIsInstance(argv, list)
        self.assertEqual(argv[0], "find")
        self.assertEqual(argv[1], str(self.search_dir) + " x;y")
        self.assertEqual(argv[2:], ["-name", "*.py; rm -rf /", "-type", "f"])
        self.assertIs(kwargs.get("shell", False), False)
        self.assertEqual(kwargs["timeout"], 10)
        self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)

    def test_injection_pattern_cannot_alter_find_arguments(self) -> None:
        # A hostile pattern must arrive as a single literal `-name` argument.
        seen = {}

        def spy(argv, **kwargs):
            seen["argv"] = list(argv)
            return _completed("")

        with patch.object(terminal_bench_harness.subprocess, "run", side_effect=spy):
            self._search("*.py' -or -name '* ; touch {marker}".format(marker=str(self.marker)), str(self.search_dir))
        argv = seen["argv"]
        name_idx = argv.index("-name")
        self.assertEqual(argv[name_idx + 1], "*.py' -or -name '* ; touch {marker}".format(marker=str(self.marker)))
        self.assert_marker_absent()


class TerminalBenchCheckStateTests(TempDirMixin):
    def setUp(self) -> None:
        super().setUp()
        self.harness = terminal_bench_harness.TerminalBenchHarness()

    def _check(self, what: str):
        call = terminal_bench_harness.ToolCall(name="check_state", arguments={"what": what}, confidence=1.0)
        return self.harness._execute_tool(call)

    def test_files_and_processes_unchanged(self) -> None:
        output, success = self._check("files")
        self.assertTrue(success)
        self.assertIn("total", output)
        output, success = self._check("processes")
        self.assertTrue(success)
        self.assertIn("PID", output)

    def test_unknown_state_unchanged(self) -> None:
        output, success = self._check("bogus; touch {marker}".format(marker=str(self.marker)))
        self.assertTrue(success)
        self.assertEqual(output, "Unknown state: bogus; touch {marker}".format(marker=str(self.marker)))
        self.assert_marker_absent()

    def test_argv_based_no_shell_timeout_stdin_devnull(self) -> None:
        for what, expected_argv in (("files", ["ls", "-la"]), ("processes", ["ps", "aux"])):
            with self.subTest(what=what):
                with patch.object(terminal_bench_harness.subprocess, "run", return_value=_completed("")) as mock_run:
                    self._check(what)
                args, kwargs = mock_run.call_args
                argv = args[0] if args else kwargs.get("args")
                self.assertEqual(argv, expected_argv)
                self.assertIs(kwargs.get("shell", False), False)
                self.assertIn("timeout", kwargs, "check_state must have a timeout")
                self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)

    def test_env_redaction_unchanged(self) -> None:
        output, success = self._check("env")
        self.assertTrue(success)
        self.assertNotIn("API_KEY", output)


# ---------------------------------------------------------------------------
# synergistic_harness.py
# ---------------------------------------------------------------------------


class SynergisticExecuteToolTests(TempDirMixin):
    def test_bash_normal_unchanged(self) -> None:
        result = synergistic_harness.execute_tool({"name": "bash", "arguments": {"command": "echo hello world"}})
        self.assertEqual(result, "hello world\n")

    def test_bash_returns_stdout_plus_stderr_string(self) -> None:
        result = synergistic_harness.execute_tool({"name": "bash", "arguments": {"command": "ls /definitely/not/here"}})
        self.assertIsInstance(result, str)
        self.assertTrue(result)

    def test_bash_empty_command_unchanged(self) -> None:
        result = synergistic_harness.execute_tool({"name": "bash", "arguments": {"command": ""}})
        self.assertEqual(result, "")

    def test_bash_injection_attempts_do_not_execute_extra_commands(self) -> None:
        for suffix in INJECTION_SUFFIXES:
            with self.subTest(suffix=suffix):
                payload = suffix.format(marker=str(self.marker))
                synergistic_harness.execute_tool({"name": "bash", "arguments": {"command": f"echo safe{payload}"}})
                self.assert_marker_absent()

    def test_bash_argv_based_no_shell_timeout_stdin_devnull(self) -> None:
        with patch.object(synergistic_harness.subprocess, "run", return_value=_completed("ok")) as mock_run:
            result = synergistic_harness.execute_tool({"name": "bash", "arguments": {"command": "echo hi; touch x"}})
        self.assertEqual(result, "ok")
        args, kwargs = mock_run.call_args
        argv = args[0] if args else kwargs.get("args")
        self.assertIsInstance(argv, list)
        self.assertNotEqual(argv[0], "echo hi; touch x")  # not a shell string
        self.assertIs(kwargs.get("shell", False), False)
        self.assertEqual(kwargs["timeout"], 30)
        self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)

    def test_search_normal_unchanged(self) -> None:
        search_dir = self.root / "syn dir with spaces"
        search_dir.mkdir()
        (search_dir / "needle.py").write_text("x = 1\n")
        (search_dir / "other.txt").write_text("y\n")
        result = synergistic_harness.execute_tool(
            {"name": "search", "arguments": {"pattern": "*.py", "path": str(search_dir)}}
        )
        self.assertIn("needle.py", result)
        self.assertNotIn("other.txt", result)

    def test_search_injection_attempts_do_not_execute_commands(self) -> None:
        search_dir = self.root / "d"
        search_dir.mkdir()
        (search_dir / "a.py").write_text("x\n")
        payloads = (
            "*.py'; touch {marker}; echo '",
            "*.py'; touch {marker}; '",
            "*.py; touch {marker}",
            "*.py && touch {marker}",
            "$(touch {marker})",
            "`touch {marker}`",
            "*.py' -o -name '*",
        )
        for pattern in payloads:
            with self.subTest(pattern=pattern):
                synergistic_harness.execute_tool(
                    {"name": "search", "arguments": {"pattern": pattern.format(marker=str(self.marker)), "path": str(search_dir)}}
                )
                self.assert_marker_absent()
        # path injection too
        synergistic_harness.execute_tool(
            {"name": "search", "arguments": {"pattern": "*.py", "path": str(search_dir) + "; touch {marker}".format(marker=str(self.marker))}}
        )
        self.assert_marker_absent()

    def test_search_argv_based_find_no_shell_timeout_stdin_devnull(self) -> None:
        with patch.object(synergistic_harness.subprocess, "run", return_value=_completed("")) as mock_run:
            synergistic_harness.execute_tool(
                {"name": "search", "arguments": {"pattern": "*.py'; x", "path": "/tmp/a b;c"}}
            )
        args, kwargs = mock_run.call_args
        argv = args[0] if args else kwargs.get("args")
        self.assertEqual(argv, ["find", "/tmp/a b;c", "-name", "*.py'; x"])
        self.assertIs(kwargs.get("shell", False), False)
        self.assertEqual(kwargs["timeout"], 10)
        self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)

    def test_unknown_tool_unchanged(self) -> None:
        self.assertEqual(synergistic_harness.execute_tool({"name": "nope", "arguments": {}}), "Unknown tool: nope")

    def test_tool_errors_are_returned_not_raised(self) -> None:
        # shlex ValueError on unbalanced quotes -> "Error: ..." string
        result = synergistic_harness.execute_tool({"name": "bash", "arguments": {"command": "echo 'oops"}})
        self.assertTrue(result.startswith("Error:"))


class SynergisticToolCallJsonTests(TempDirMixin):
    """json.JSONDecodeError in tool-call argument parsing must be handled."""

    def _run_task_with_tool_call_arguments(self, arguments_raw, name: str = "bash"):
        canned = {
            "content": "",
            "reasoning": "",
            "tool_calls": [{"function": {"name": name, "arguments": arguments_raw}}],
            "tokens": 0,
            "time": 0.0,
        }
        with patch.object(synergistic_harness, "call_model", return_value=canned):
            return synergistic_harness.run_task("do something")

    def test_malformed_tool_call_arguments_json_does_not_crash(self) -> None:
        for bad in ("{not valid json", "", " ", "{'single': 'quotes'}", "[1,2,3", "null\x00", '"unterminated'):
            with self.subTest(bad=bad):
                result = self._run_task_with_tool_call_arguments(bad)
                # shape preserved; no exception propagated
                self.assertIn("results", result)
                self.assertTrue(result["results"], result)

    def test_malformed_arguments_falls_back_without_executing_tools(self) -> None:
        result = self._run_task_with_tool_call_arguments("{not valid json", name="bash")
        step = result["results"][0]
        self.assertEqual(step["tool"], "bash")
        self.assertIsInstance(step["result"], str)
        self.assertTrue(step["result"].startswith("Error:"))
        self.assert_marker_absent()

    def test_valid_arguments_still_work(self) -> None:
        result = self._run_task_with_tool_call_arguments(json.dumps({"command": "echo hi"}))
        step = result["results"][0]
        self.assertEqual(step["tool"], "bash")
        self.assertIn("hi", step["result"])

    def test_extract_tool_call_xml_unaffected(self) -> None:
        call = synergistic_harness.extract_tool_call(
            '<function name="bash"><param name="command">echo hi</param></function>'
        )
        self.assertEqual(call, {"name": "bash", "arguments": {"command": "echo hi"}})


# ---------------------------------------------------------------------------
# simple_dual.py
# ---------------------------------------------------------------------------


class SimpleDualTests(TempDirMixin):
    def test_run_shell_free_normal_unchanged(self) -> None:
        output = simple_dual._run_shell_free("echo hello world", timeout=10)
        self.assertEqual(output.stdout, "hello world\n")
        self.assertEqual(output.returncode, 0)

    def test_run_shell_free_argv_no_shell_timeout_stdin_devnull(self) -> None:
        with patch.object(simple_dual.subprocess, "run", return_value=_completed("")) as mock_run:
            simple_dual._run_shell_free("echo a; touch b", timeout=10)
        args, kwargs = mock_run.call_args
        argv = args[0] if args else kwargs.get("args")
        self.assertIsInstance(argv, list)
        self.assertIs(kwargs.get("shell", False), False)
        self.assertEqual(kwargs["timeout"], 10)
        self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)

    def test_run_shell_free_injection_attempts_do_not_execute_extra_commands(self) -> None:
        for suffix in INJECTION_SUFFIXES:
            with self.subTest(suffix=suffix):
                payload = suffix.format(marker=str(self.marker))
                simple_dual._run_shell_free(f"echo safe{payload}", timeout=10)
                self.assert_marker_absent()

    def test_run_shell_free_empty_command_noop(self) -> None:
        output = simple_dual._run_shell_free("", timeout=10)
        self.assertEqual(output.returncode, 0)
        self.assertEqual(output.stdout, "")

    def test_run_shell_free_quotes_and_spaces(self) -> None:
        output = simple_dual._run_shell_free("echo 'a b;c' \"d e\"", timeout=10)
        self.assertEqual(output.stdout.strip(), "a b;c d e")


# ---------------------------------------------------------------------------
# fast_bench*.py
# ---------------------------------------------------------------------------


class FastBenchTests(TempDirMixin):
    def test_run_shell_free_normal_unchanged_v1_v4(self) -> None:
        for module in FAST_BENCH_V1_V4:
            with self.subTest(module=module.__name__):
                output = module._run_shell_free("echo hello world", timeout=10)
                self.assertEqual(output.stdout, "hello world\n")
                self.assertEqual(output.returncode, 0)

    def test_run_shell_free_argv_no_shell_timeout_stdin_devnull_v1_v4(self) -> None:
        for module in FAST_BENCH_V1_V4:
            with self.subTest(module=module.__name__):
                with patch.object(module.subprocess, "run", return_value=_completed("")) as mock_run:
                    module._run_shell_free("echo a; touch b", timeout=10)
                args, kwargs = mock_run.call_args
                argv = args[0] if args else kwargs.get("args")
                self.assertIsInstance(argv, list)
                self.assertIs(kwargs.get("shell", False), False)
                self.assertIn("timeout", kwargs)
                self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)

    def test_run_shell_free_injection_attempts_do_not_execute_extra_commands_v1_v4(self) -> None:
        for module in FAST_BENCH_V1_V4:
            for suffix in INJECTION_SUFFIXES:
                with self.subTest(module=module.__name__, suffix=suffix):
                    payload = suffix.format(marker=str(self.marker))
                    module._run_shell_free(f"echo safe{payload}", timeout=10)
                    self.assert_marker_absent()

    def test_run_shell_free_quotes_spaces_metacharacters_in_paths_v1_v4(self) -> None:
        tricky_dir = self.root / "space dir;$(x)`y` & |"
        tricky_dir.mkdir()
        target = tricky_dir / "file name;.txt"
        target.write_text("contents\n")
        for module in FAST_BENCH_V1_V4:
            with self.subTest(module=module.__name__):
                output = module._run_shell_free(f"cat '{target}'", timeout=10)
                self.assertEqual(output.stdout, "contents\n")

    def test_extract_command_shapes_unchanged(self) -> None:
        # extraction helpers unaffected by shell hardening
        for module in FAST_BENCH_V1_V4:
            with self.subTest(module=module.__name__):
                extracted = module.extract_command('<function name="bash"><param name="command">echo hi; touch x</param></function>')
                self.assertEqual(extracted, "echo hi; touch x")


class FastBenchChainedTests(TempDirMixin):
    """fast_bench v5-v7 chain multiple commands with `&&` semantics, no shell."""

    def test_split_chained_basic_and_quoted(self) -> None:
        for module in FAST_BENCH_CHAINED:
            with self.subTest(module=module.__name__):
                self.assertEqual(
                    module._split_chained("echo a && echo b"),
                    [["echo", "a"], ["echo", "b"]],
                )
                self.assertEqual(module._split_chained("echo 'a && b'"), [["echo", "a && b"]])
                self.assertEqual(module._split_chained('echo "a && b"'), [["echo", "a && b"]])
                self.assertEqual(module._split_chained("echo a&&echo b"), [["echo", "a"], ["echo", "b"]])

    def test_run_chained_sequential_and_short_circuit(self) -> None:
        out = self.root / "chained_out.txt"
        for module in FAST_BENCH_CHAINED:
            with self.subTest(module=module.__name__):
                result = module._run_chained(["echo first", f"echo second > {out}"], timeout=10)
                # `>` is NOT shell redirection in no-shell mode; second command prints.
                self.assertEqual(result.returncode, 0)
                self.assertIn("first", result.stdout)
        # now genuine two-command sequencing
        result = fast_bench_v5._run_chained([f"touch {self.root / 'a'}", f"touch {self.root / 'b'}"], timeout=10)
        self.assertTrue((self.root / "a").exists())
        self.assertTrue((self.root / "b").exists())
        # short-circuit on failure
        result = fast_bench_v5._run_chained(["false", f"touch {self.root / 'c'}"], timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / "c").exists())

    def test_semicolon_pipe_and_substitution_are_not_interpreted_chained(self) -> None:
        for module in FAST_BENCH_CHAINED:
            with self.subTest(module=module.__name__):
                module._run_chained([f"echo safe; touch {self.marker}"], timeout=10)
                self.assert_marker_absent()
                module._run_chained([f"echo safe | touch {self.marker}"], timeout=10)
                self.assert_marker_absent()
                module._run_chained([f"echo $(touch {self.marker})"], timeout=10)
                self.assert_marker_absent()
                module._run_chained([f"echo `touch {self.marker}`"], timeout=10)
                self.assert_marker_absent()

    def test_extracted_commands_injection_do_not_escape_chained_runner(self) -> None:
        # A hostile extracted command cannot smuggle a second command via `;`.
        result = fast_bench_v5._run_chained(["echo safe; touch {marker}".format(marker=str(self.marker))], timeout=10)
        self.assert_marker_absent()
        self.assertIn("safe", result.stdout)

    def test_amp_amp_chaining_public_behavior_preserved_v5_v6_v7(self) -> None:
        # `a && b` chaining is these scripts' documented feature: preserved
        # by running commands sequentially in Python (no shell). Everything
        # after a `&&` separator is a normal argument boundary; `;`, `|`,
        # `>`, `$()`, backticks and newlines are NOT interpreted.
        for module in FAST_BENCH_CHAINED:
            with self.subTest(module=module.__name__):
                if hasattr(module, "_run_chained"):
                    result = module._run_chained(["echo first", "echo second"], timeout=10)
                else:  # pragma: no cover - all chained modules expose _run_chained
                    result = None
                self.assertIsNotNone(result)

    def test_run_command_v6_v7_unchanged_shape_and_safe(self) -> None:
        for module in (fast_bench_v6, fast_bench_v7):
            with self.subTest(module=module.__name__):
                result = module.run_command("echo hello")
                self.assertEqual(
                    set(result.keys()), {"stdout", "stderr", "returncode", "success"}
                )
                self.assertIn("hello", result["stdout"])
                self.assertTrue(result["success"])
                # injection attempts
                result = module.run_command(f"echo safe; touch {self.marker}")
                self.assert_marker_absent()
                result = module.run_command(f"echo safe | touch {self.marker}")
                self.assert_marker_absent()
                # malformed command -> error shape, no raise
                result = module.run_command("echo 'unterminated")
                self.assertFalse(result["success"])
                self.assertEqual(result["returncode"], -1)

    def test_run_command_netstat_rewrite_unchanged_v6_v7(self) -> None:
        for module in (fast_bench_v6, fast_bench_v7):
            with self.subTest(module=module.__name__):
                with patch.object(module, "_run_chained", return_value=_completed("")) as mock_chained:
                    module.run_command("netstat -tuln")
                called_cmd = mock_chained.call_args[0][0][0]
                self.assertEqual(called_cmd, "ss -tuln")

    def test_chained_argv_no_shell_timeout_stdin_devnull_v5(self) -> None:
        with patch.object(fast_bench_v5.subprocess, "run", return_value=_completed("")) as mock_run:
            fast_bench_v5._run_chained(["echo a", "echo b"], timeout=30)
        self.assertEqual(mock_run.call_count, 2)
        for call in mock_run.call_args_list:
            args, kwargs = call
            argv = args[0] if args else kwargs.get("args")
            self.assertIsInstance(argv, list)
            self.assertIs(kwargs.get("shell", False), False)
            self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
            self.assertIn("timeout", kwargs)


# ---------------------------------------------------------------------------
# Cross-cutting: no shell=True anywhere in the remediated legacy scripts
# ---------------------------------------------------------------------------


class NoShellTrueTests(unittest.TestCase):
    LEGACY_FILES = (
        "terminal_bench_harness.py",
        "synergistic_harness.py",
        "simple_dual.py",
        "fast_bench.py",
        "fast_bench_v2.py",
        "fast_bench_v3.py",
        "fast_bench_v4.py",
        "fast_bench_v5.py",
        "fast_bench_v6.py",
        "fast_bench_v7.py",
    )

    def test_no_shell_true_in_remediated_legacy_scripts(self) -> None:
        for name in self.LEGACY_FILES:
            with self.subTest(name=name):
                text = (ROOT / name).read_text()
                self.assertNotIn("shell=True", text)

if __name__ == "__main__":
    unittest.main()
