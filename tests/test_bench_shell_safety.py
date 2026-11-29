"""Command-injection and compatibility tests for the remaining legacy bench scripts.

Covers the last wave of hardened ``shell=True`` scripts:

- ``native_toolcall_bench.py``: ``run_command`` / ``_split_chained`` / ``_run_chained``
- ``toolcall_harness.py``: ``run_command`` / ``_split_chained`` / ``_run_chained``
- ``baremetal_bench.py``: ``run_command`` / ``_split_chained`` / ``_run_chained``
- ``cpm_tb2_bench.py``: ``run_tool`` bash / ``_split_chained`` / ``_run_chained`` /
  ``_run_argv`` / ``_track_cwd`` persistence / argv auto-run of written scripts

Goals verified here:

1. No ``shell=True``: subprocesses are invoked argv-based, never through a shell.
2. ``timeout`` is always enforced and ``stdin=subprocess.DEVNULL`` is passed.
3. Command-injection attempts (quotes, spaces, shell metacharacters such as
   ``;``, ``||``, ``|``, ``>``, ``>>``, ``$()``, backticks, newlines) cannot
   smuggle extra commands or alter argument boundaries.
4. `a && b` chaining (a documented feature) is preserved by sequential argv
   execution in Python with short-circuit; `;`, `|`, `>`, `$()`, backticks and
   newlines are NOT interpreted.
5. Normal behavior is unchanged: outputs and `(stdout + stderr, returncode)`
   return shapes are compatible.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import native_toolcall_bench
import toolcall_harness
import baremetal_bench
import cpm_tb2_bench


RUN_COMMAND_MODULES = (native_toolcall_bench, toolcall_harness, baremetal_bench)
ALL_MODULES = RUN_COMMAND_MODULES + (cpm_tb2_bench,)

# Injection payloads appended around/inside otherwise-inert arguments.
# NOTE: `&&` is intentionally absent: `a && b` chaining is a documented,
# preserved feature implemented as sequential argv execution (no shell).
INJECTION_SUFFIXES = (
    "; touch {marker}",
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
    "\ntouch {marker}",
    " ; touch {marker} ; ",
)


class TempDirMixin(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="bench-shell-")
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


def _run(module, command, timeout=30):
    """Unified call: `(output, returncode)` for every hardened module."""
    if module is cpm_tb2_bench:
        return module.run_tool("bash", {"command": command}, timeout=timeout)
    return module.run_command(command, timeout=timeout)


# ---------------------------------------------------------------------------
# run_command / run_tool("bash") shared shape + behavior
# ---------------------------------------------------------------------------


class RunCommandShapeTests(TempDirMixin):
    def test_normal_command_unchanged_shape(self) -> None:
        for module in ALL_MODULES:
            with self.subTest(module=module.__name__):
                output, returncode = _run(module, "echo hello world")
                self.assertIsInstance(output, str)
                self.assertIsInstance(returncode, int)
                self.assertEqual(output, "hello world\n")
                self.assertEqual(returncode, 0)

    def test_quotes_and_spaces_in_arguments_unchanged(self) -> None:
        for module in ALL_MODULES:
            with self.subTest(module=module.__name__):
                output, returncode = _run(module, "echo 'a b' \"c d\" 'e;f' 'g|h' 'i&&j' 'k>l'")
                self.assertTrue(returncode == 0, output)
                self.assertEqual(output.strip(), "a b c d e;f g|h i&&j k>l")

    def test_stderr_is_appended_and_returncode_maps_through(self) -> None:
        for module in ALL_MODULES:
            with self.subTest(module=module.__name__):
                output, returncode = _run(module, "ls /definitely/not/a/real/dir")
                self.assertNotEqual(returncode, 0)
                self.assertTrue(output)  # stderr text preserved

    def test_nonzero_exit_is_not_a_crash(self) -> None:
        for module in ALL_MODULES:
            with self.subTest(module=module.__name__):
                output, returncode = _run(module, "false")
                self.assertNotEqual(returncode, 0)

    def test_empty_command_is_noop(self) -> None:
        for module in ALL_MODULES:
            with self.subTest(module=module.__name__):
                output, returncode = _run(module, "")
                self.assertEqual(output, "")
                self.assertEqual(returncode, 0)
                output, returncode = _run(module, "   ")
                self.assertEqual(output, "")
                self.assertEqual(returncode, 0)

    def test_malformed_quoting_returns_error_not_raise(self) -> None:
        for module in ALL_MODULES:
            with self.subTest(module=module.__name__):
                output, returncode = _run(module, "echo 'unterminated")
                self.assertEqual(returncode, -1)
                self.assertTrue(output)

    def test_timeout_returns_timeout_sentinel(self) -> None:
        for module in ALL_MODULES:
            with self.subTest(module=module.__name__):
                output, returncode = _run(module, "sleep 30", timeout=1)
                self.assertEqual(output, "TIMEOUT")
                self.assertEqual(returncode, -1)

    def test_unknown_command_returns_error_not_raise(self) -> None:
        for module in ALL_MODULES:
            with self.subTest(module=module.__name__):
                output, returncode = _run(module, "definitely-not-a-real-command-xyz")
                self.assertEqual(returncode, -1)
                self.assertTrue(output)


class ArgvNoShellTests(TempDirMixin):
    def test_argv_list_no_shell_timeout_stdin_devnull(self) -> None:
        for module in ALL_MODULES:
            with self.subTest(module=module.__name__):
                with patch.object(module.subprocess, "run", return_value=_completed("")) as mock_run:
                    _run(module, "echo a; touch b", timeout=10)
                self.assertTrue(mock_run.called)
                for call in mock_run.call_args_list:
                    args, kwargs = call
                    argv = args[0] if args else kwargs.get("args")
                    self.assertIsInstance(argv, list, argv)
                    self.assertTrue(all(isinstance(a, str) for a in argv))
                    self.assertIs(kwargs.get("shell", False), False)
                    self.assertIn("timeout", kwargs)
                    self.assertIsNotNone(kwargs["timeout"])
                    self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)

    def test_capture_output_text_preserved(self) -> None:
        for module in ALL_MODULES:
            with self.subTest(module=module.__name__):
                with patch.object(module.subprocess, "run", return_value=_completed("out", "err")) as mock_run:
                    _run(module, "echo hi")
                args, kwargs = mock_run.call_args
                self.assertTrue(kwargs.get("capture_output"))
                self.assertTrue(kwargs.get("text"))


# ---------------------------------------------------------------------------
# Injection: metacharacters cannot smuggle extra commands
# ---------------------------------------------------------------------------


class InjectionTests(TempDirMixin):
    def test_injection_attempts_do_not_execute_extra_commands(self) -> None:
        for module in ALL_MODULES:
            for suffix in INJECTION_SUFFIXES:
                with self.subTest(module=module.__name__, suffix=suffix):
                    payload = suffix.format(marker=str(self.marker))
                    _run(module, f"echo safe{payload}")
                    self.assert_marker_absent()

    def test_injection_inside_quotes_does_not_escape(self) -> None:
        for module in ALL_MODULES:
            with self.subTest(module=module.__name__):
                _run(module, f"echo safe'; touch {self.marker}; '")
                self.assert_marker_absent()
                _run(module, f'echo safe"; touch {self.marker}; "')
                self.assert_marker_absent()
                _run(module, f"echo safe'\" touch {self.marker} #")
                self.assert_marker_absent()

    def test_redirection_is_not_interpreted(self) -> None:
        for module in ALL_MODULES:
            with self.subTest(module=module.__name__):
                _run(module, f"echo safe > {self.marker}")
                self.assert_marker_absent()
                _run(module, f"echo safe >> {self.marker}")
                self.assert_marker_absent()

    def test_pipe_is_not_interpreted(self) -> None:
        for module in ALL_MODULES:
            with self.subTest(module=module.__name__):
                _run(module, f"echo safe | touch {self.marker}")
                self.assert_marker_absent()

    def test_command_substitution_is_not_interpreted(self) -> None:
        for module in ALL_MODULES:
            with self.subTest(module=module.__name__):
                _run(module, f"echo safe $(touch {self.marker})")
                self.assert_marker_absent()
                _run(module, f"echo safe `touch {self.marker}`")
                self.assert_marker_absent()

    def test_semicolon_and_newline_are_not_interpreted(self) -> None:
        for module in ALL_MODULES:
            with self.subTest(module=module.__name__):
                _run(module, f"echo safe; touch {self.marker}")
                self.assert_marker_absent()
                _run(module, f"echo safe\ntouch {self.marker}")
                self.assert_marker_absent()
                _run(module, f"echo safe ; touch {self.marker} ; echo done")
                self.assert_marker_absent()

    def test_quotes_spaces_metacharacters_in_paths_are_literal(self) -> None:
        tricky_dir = self.root / "space dir;$(x)`y` & |"
        tricky_dir.mkdir()
        target = tricky_dir / "file name;.txt"
        target.write_text("contents\n")
        for module in ALL_MODULES:
            with self.subTest(module=module.__name__):
                output, returncode = _run(module, f"cat '{target}'")
                self.assertEqual(returncode, 0, output)
                self.assertEqual(output, "contents\n")


# ---------------------------------------------------------------------------
# `a && b` chaining: sequential argv, short-circuit, no shell
# ---------------------------------------------------------------------------


class ChainedTests(TempDirMixin):
    def setUp(self) -> None:
        super().setUp()
        # cpm_tb2_bench tracks cwd in a module global; isolate tests.
        self._cpm_cwd = cpm_tb2_bench._CWD
        cpm_tb2_bench._CWD = str(self.root)
        self.addCleanup(self._restore_cpm_cwd)

    def _restore_cpm_cwd(self) -> None:
        cpm_tb2_bench._CWD = self._cpm_cwd

    def test_split_chained_basic_and_quoted(self) -> None:
        for module in ALL_MODULES:
            with self.subTest(module=module.__name__):
                self.assertEqual(
                    module._split_chained("echo a && echo b"),
                    [["echo", "a"], ["echo", "b"]],
                )
                self.assertEqual(module._split_chained("echo 'a && b'"), [["echo", "a && b"]])
                self.assertEqual(module._split_chained('echo "a && b"'), [["echo", "a && b"]])
                self.assertEqual(module._split_chained("echo a&&echo b"), [["echo", "a"], ["echo", "b"]])
                self.assertEqual(module._split_chained("echo a"), [["echo", "a"]])
                self.assertEqual(module._split_chained(""), [])

    def test_split_chained_semicolon_pipe_substitution_not_separators(self) -> None:
        for module in ALL_MODULES:
            with self.subTest(module=module.__name__):
                self.assertEqual(module._split_chained("echo a; echo b"), [["echo", "a;", "echo", "b"]])
                self.assertEqual(len(module._split_chained(f"echo safe; touch {self.marker}")), 1)
                self.assertEqual(len(module._split_chained(f"echo safe | touch {self.marker}")), 1)
                self.assertEqual(len(module._split_chained(f"echo safe > {self.marker}")), 1)

    def test_chained_sequential_short_circuit(self) -> None:
        for module in ALL_MODULES:
            with self.subTest(module=module.__name__):
                a = self.root / f"{module.__name__}_a"
                b = self.root / f"{module.__name__}_b"
                output, returncode = _run(module, f"touch {a} && touch {b}")
                self.assertEqual(returncode, 0, output)
                self.assertTrue(a.exists())
                self.assertTrue(b.exists())

    def test_chained_short_circuits_on_failure(self) -> None:
        for module in ALL_MODULES:
            with self.subTest(module=module.__name__):
                marker = self.root / f"{module.__name__}_short_circuit"
                output, returncode = _run(module, f"false && touch {marker}")
                self.assertNotEqual(returncode, 0)
                self.assertFalse(marker.exists())

    def test_chained_whole_sequence_timeout(self) -> None:
        for module in ALL_MODULES:
            with self.subTest(module=module.__name__):
                output, returncode = _run(module, f"sleep 30 && touch {self.marker}", timeout=1)
                self.assertEqual(output, "TIMEOUT")
                self.assertEqual(returncode, -1)
                self.assert_marker_absent()

    def test_chained_no_shell_timeout_stdin_devnull(self) -> None:
        for module in ALL_MODULES:
            with self.subTest(module=module.__name__):
                with patch.object(module.subprocess, "run", return_value=_completed("")) as mock_run:
                    _run(module, "echo a && echo b", timeout=30)
                self.assertEqual(mock_run.call_count, 2)
                for call in mock_run.call_args_list:
                    args, kwargs = call
                    argv = args[0] if args else kwargs.get("args")
                    self.assertIsInstance(argv, list)
                    self.assertIs(kwargs.get("shell", False), False)
                    self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
                    self.assertIn("timeout", kwargs)

    def test_chained_semicolon_pipe_substitution_are_not_interpreted(self) -> None:
        for module in ALL_MODULES:
            with self.subTest(module=module.__name__):
                _run(module, f"echo safe; touch {self.marker}")
                self.assert_marker_absent()
                _run(module, f"echo safe | touch {self.marker}")
                self.assert_marker_absent()
                _run(module, f"echo safe > {self.marker}")
                self.assert_marker_absent()
                _run(module, f"echo $(touch {self.marker})")
                self.assert_marker_absent()
                _run(module, f"echo `touch {self.marker}`")
                self.assert_marker_absent()
                _run(module, f"echo safe\ntouch {self.marker}")
                self.assert_marker_absent()

    def test_cd_chained_segment_works_without_shell(self) -> None:
        sub = self.root / "sub dir"
        sub.mkdir()
        for module in ALL_MODULES:
            with self.subTest(module=module.__name__):
                output, returncode = _run(module, f"cd '{sub}' && pwd")
                self.assertEqual(returncode, 0, output)
                self.assertEqual(output.strip(), str(sub))


# ---------------------------------------------------------------------------
# cpm_tb2_bench.py specifics
# ---------------------------------------------------------------------------


class CpmTb2Tests(TempDirMixin):
    def test_cwd_persistence_across_calls(self) -> None:
        sub = self.root / "persistent dir"
        sub.mkdir()
        original = cpm_tb2_bench._CWD
        try:
            out, rc = cpm_tb2_bench.run_tool("bash", {"command": f"cd '{sub}'"})
            self.assertEqual(rc, 0, out)
            self.assertEqual(cpm_tb2_bench._CWD, str(sub))
            out, rc = cpm_tb2_bench.run_tool("bash", {"command": "pwd"})
            self.assertEqual(rc, 0, out)
            self.assertEqual(out.strip(), str(sub))
        finally:
            cpm_tb2_bench._CWD = original

    def test_cwd_not_interpolated_into_shell_string(self) -> None:
        # a working directory containing shell metacharacters cannot inject
        nasty = self.root / "nasty;$(touch X)`id` dir"
        nasty.mkdir()
        original = cpm_tb2_bench._CWD
        try:
            cpm_tb2_bench._CWD = str(nasty)
            out, rc = cpm_tb2_bench.run_tool("bash", {"command": "pwd"})
            self.assertEqual(rc, 0, out)
            self.assertEqual(out.strip(), str(nasty))
            self.assertFalse((self.root / "X").exists())
        finally:
            cpm_tb2_bench._CWD = original

    def test_track_cwd_and_cd_builtin(self) -> None:
        original = cpm_tb2_bench._CWD
        try:
            cpm_tb2_bench._CWD = str(self.root)
            cpm_tb2_bench._track_cwd("cd /tmp && echo hi")
            self.assertEqual(cpm_tb2_bench._CWD, "/tmp")
        finally:
            cpm_tb2_bench._CWD = original

    def test_write_file_then_argv_auto_run_safe_path(self) -> None:
        # write_file writes content verbatim; no shell parsing of content
        payload = "print('hi')\n"
        target = self.root / "sp ace;$(x) script.py"
        out, rc = cpm_tb2_bench.run_tool("write_file", {"path": str(target), "content": payload})
        self.assertEqual(rc, 0, out)
        self.assertEqual(target.read_text(), payload)
        self.assertEqual(oct(target.stat().st_mode & 0o777), "0o755")

    def test_run_argv_direct_no_shell(self) -> None:
        marker = self.root / "PWNED_ARGV"
        out, rc = cpm_tb2_bench._run_argv(["echo", f"safe; touch {marker}"])
        self.assertEqual(rc, 0, out)
        self.assertFalse(marker.exists())
        out, rc = cpm_tb2_bench._run_argv(["echo", "a b", "c;d", "e|f"])
        self.assertEqual(out.strip(), "a b c;d e|f")
        out, rc = cpm_tb2_bench._run_argv(["definitely-not-a-real-command-xyz"])
        self.assertEqual(rc, -1)
        out, rc = cpm_tb2_bench._run_argv(["sleep", "30"], timeout=1)
        self.assertEqual((out, rc), ("TIMEOUT", -1))

    def test_run_argv_passes_literal_spaces_in_paths(self) -> None:
        sub = self.root / "sp ace"
        sub.mkdir()
        target = sub / "file name.txt"
        target.write_text("x\n")
        out, rc = cpm_tb2_bench._run_argv(["cat", str(target)])
        self.assertEqual(rc, 0, out)
        self.assertEqual(out, "x\n")

    def test_run_argv_no_shell_timeout_stdin_devnull(self) -> None:
        with patch.object(cpm_tb2_bench.subprocess, "run", return_value=_completed("")) as mock_run:
            cpm_tb2_bench._run_argv(["echo", "hi"], timeout=5)
        args, kwargs = mock_run.call_args
        self.assertEqual(args[0], ["echo", "hi"])
        self.assertIs(kwargs.get("shell", False), False)
        self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
        self.assertEqual(kwargs["timeout"], 5)

    def test_bash_n_precheck_still_argv(self) -> None:
        with patch.object(cpm_tb2_bench.subprocess, "run", return_value=_completed("")) as mock_run:
            cpm_tb2_bench.run_tool("write_file", {"path": str(self.root / "s.sh"), "content": "echo hi\n"})
        for call in mock_run.call_args_list:
            args, kwargs = call
            argv = args[0] if args else kwargs.get("args")
            self.assertIsInstance(argv, list)
            self.assertIs(kwargs.get("shell", False), False)
            self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)


# ---------------------------------------------------------------------------
# Cross-cutting: no shell=True anywhere in the remediated scripts
# ---------------------------------------------------------------------------


class NoShellTrueTests(unittest.TestCase):
    BENCH_FILES = (
        "native_toolcall_bench.py",
        "toolcall_harness.py",
        "cpm_tb2_bench.py",
        "baremetal_bench.py",
    )

    def test_no_shell_true_in_remediated_bench_scripts(self) -> None:
        for name in self.BENCH_FILES:
            with self.subTest(name=name):
                text = (ROOT / name).read_text()
                self.assertNotIn("shell=True", text)

    def test_no_remaining_shell_true_in_repo(self) -> None:
        for path in ROOT.glob("*.py"):
            self.assertNotIn("shell=True", path.read_text(), path.name)


# ---------------------------------------------------------------------------
# Stdlib-only environments: optional third-party HTTP client
# ---------------------------------------------------------------------------


class OptionalRequestsTests(unittest.TestCase):
    """Guard the deferred ``requests`` imports in the bench modules.

    CI installs only pytest. A regression that moves ``import requests`` back
    to module scope would break importing these helpers in a stdlib-only
    environment, so exercise that environment in a clean interpreter.
    """

    def test_modules_import_without_requests_installed(self) -> None:
        code = (
            "import sys\n"
            "sys.modules['requests'] = None\n"  # any import of requests now fails
            "import native_toolcall_bench, toolcall_harness, baremetal_bench, cpm_tb2_bench\n"
            "print('ok')\n"
        )
        completed = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("ok", completed.stdout)

    def test_call_model_returns_error_result_without_requests(self) -> None:
        # ``sys.modules[name] = None`` makes the import fail even when the
        # package is installed, without reaching any real endpoint.
        with patch.dict(sys.modules, {"requests": None}):
            result = baremetal_bench.call_model("say hi", timeout=1)
            self.assertTrue(isinstance(result, str) and result.startswith("ERROR:"), result)

            result = native_toolcall_bench.call_model("test-model", "say hi", timeout=1)
            self.assertIsInstance(result, dict)
            self.assertIn("error", result, result)
            self.assertIn("time", result)

            result = toolcall_harness.call_model("say hi", timeout=1)
            self.assertIsInstance(result, dict)
            self.assertIn("error", result, result)
            self.assertIn("time", result)


if __name__ == "__main__":
    unittest.main()
