"""Regression tests for the harness-registry known issues fixed in this wave.

Covers docs/HARNESS-REGISTRY.md claims that were previously left out:

(a) ``simple_dual.py`` ``extract_bash`` off-by-one / garbage slice on a miss.
(b) always-zero token totals in legacy harness result reporting
    (``synergistic_harness.py``): executor-step token counts were dropped from
    ``total_tokens`` because the summed ``results`` dicts have no ``tokens`` key.
(c) hardcoded SOTA values in ``run_terminal_bench.py`` printed as fact.
(d) ``fast_bench_v7.py`` hardcoded correct-command fallback on model failure.

Each test pins the fixed behavior while preserving output shapes.
"""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import simple_dual
import synergistic_harness
import run_terminal_bench
import fast_bench_v7


# ---------------------------------------------------------------------------
# (a) simple_dual.extract_bash
# ---------------------------------------------------------------------------
class ExtractBashTests(unittest.TestCase):
    """Off-by-one / garbage slice on a miss must be gone; shape preserved."""

    def test_param_command_prefix_is_22_chars(self):
        # Registry says '+ 22 on a 21-character prefix'. The real marker is
        # 22 characters; offset is now derived from len(), not a magic number.
        self.assertEqual(len('<param name="command">'), 22)
        self.assertEqual(simple_dual.PARAM_COMMAND_PREFIX, '<param name="command">')
        self.assertEqual(len(simple_dual.PARAM_COMMAND_PREFIX), 22)

    def test_well_formed_function_returns_exact_command(self):
        content = '<function name="bash"><param name="command">ls -la</param></function>'
        self.assertEqual(simple_dual.extract_bash(content), "ls -la")

    def test_well_formed_with_leading_and_trailing_text(self):
        content = 'thinking...\n<function name="bash"><param name="command">echo hi</param></function>\ndone'
        self.assertEqual(simple_dual.extract_bash(content), "echo hi")

    def test_command_after_other_params(self):
        content = (
            '<function name="bash">'
            '<param name="other">x</param>'
            '<param name="command">pwd</param>'
            '</function>'
        )
        self.assertEqual(simple_dual.extract_bash(content), "pwd")

    def test_empty_command_returns_empty_string(self):
        content = '<function name="bash"><param name="command"></param></function>'
        self.assertEqual(simple_dual.extract_bash(content), "")

    def test_no_function_tag_returns_none(self):
        self.assertIsNone(simple_dual.extract_bash("plain text, no tags at all"))

    def test_miss_no_command_param_returns_none_not_garbage(self):
        # '<function' present but no <param name="command">: previously
        # find() -> -1 (+22 -> 21) sliced unrelated content.
        content = '<function name="bash"><param name="other">x</param></function>'
        self.assertIsNone(simple_dual.extract_bash(content))

    def test_miss_command_param_name_prefix_collision_returns_none(self):
        content = '<function name="bash"><param name="command_extra">x</param></function>'
        self.assertIsNone(simple_dual.extract_bash(content))

    def test_miss_returns_none_not_garbage_slice(self):
        # Even if '</param>' exists, a missing start marker must not slice.
        content = '<function name="bash">no command param here</param></function>'
        self.assertIsNone(simple_dual.extract_bash(content))

    def test_unterminated_param_returns_none_not_truncated(self):
        # Missing '</param>': find() -> -1 previously produced content[start:-1]
        # which silently dropped the final character.
        content = '<function name="bash"><param name="command">ls -la'
        self.assertIsNone(simple_dual.extract_bash(content))

    def test_no_garbage_slice_on_arbitrary_miss(self):
        for bad in (
            "<function",
            "<function name=\"bash\">",
            "<function name=\"bash\"><param name=\"command\">",  # no close, empty
            "<function name=\"bash\"><param name=\"x\">y</param></function>",
        ):
            with self.subTest(bad=bad):
                result = simple_dual.extract_bash(bad)
                if result is not None:
                    # Only the explicitly empty, well-formed case returns "".
                    self.assertEqual(result, "")


# ---------------------------------------------------------------------------
# (b) synergistic_harness total_tokens / total_time are not always zero
# ---------------------------------------------------------------------------
class SynergisticTokenTotalsTests(unittest.TestCase):
    def _fake_call_model_factory(self, plan_tokens=11, exec_tokens=5, eval_tokens=7,
                                 plan_time=0.1, exec_time=0.3, eval_time=0.2):
        def fake(url, messages, tools=False, max_tokens=500):
            sys_msg = messages[0]["content"].lower()
            if "planning" in sys_msg or "analysis" in sys_msg:
                return {
                    "content": json.dumps({
                        "analysis": "a",
                        "steps": [{"action": "do x", "tool": "bash", "params": {"command": "true"}}],
                        "success_criteria": "s",
                    }),
                    "reasoning": "", "tool_calls": [], "tokens": plan_tokens, "time": plan_time,
                }
            if "evaluation" in sys_msg:
                return {
                    "content": '{"complete": true, "summary": "ok"}',
                    "reasoning": "", "tool_calls": [], "tokens": eval_tokens, "time": eval_time,
                }
            return {
                "content": '<function name="bash"><param name="command">true</param></function>',
                "reasoning": "", "tool_calls": [], "tokens": exec_tokens, "time": exec_time,
            }
        return fake

    def test_total_tokens_not_always_zero(self):
        with patch.object(synergistic_harness, "call_model",
                          self._fake_call_model_factory(plan_tokens=11, exec_tokens=5, eval_tokens=7)):
            with redirect_stdout(io.StringIO()):
                result = synergistic_harness.run_task("test task")
        # plan + executor + evaluation, not just plan + eval, not always zero.
        self.assertEqual(result["total_tokens"], 11 + 5 + 7)
        self.assertNotEqual(result["total_tokens"], 0)

    def test_executor_step_tokens_are_counted(self):
        # The executor half was silently contributing 0: the summed `results`
        # dicts have no 'tokens' key.
        with patch.object(synergistic_harness, "call_model",
                          self._fake_call_model_factory(plan_tokens=0, exec_tokens=5, eval_tokens=0)):
            with redirect_stdout(io.StringIO()):
                result = synergistic_harness.run_task("test task")
        self.assertEqual(result["total_tokens"], 5)

    def test_executor_step_time_is_counted(self):
        with patch.object(synergistic_harness, "call_model",
                          self._fake_call_model_factory(plan_time=0.1, exec_time=0.3, eval_time=0.2)):
            with redirect_stdout(io.StringIO()):
                result = synergistic_harness.run_task("test task")
        self.assertAlmostEqual(result["total_time"], 0.6, places=6)

    def test_result_shape_preserved(self):
        with patch.object(synergistic_harness, "call_model",
                          self._fake_call_model_factory()):
            with redirect_stdout(io.StringIO()):
                result = synergistic_harness.run_task("test task")
        self.assertEqual(
            sorted(result.keys()),
            ["evaluation", "plan", "results", "task", "total_time", "total_tokens"],
        )
        # per-step results keep their existing shape (no tokens key added)
        step = result["results"][0]
        self.assertEqual(sorted(step.keys()), ["result", "step", "tool"])

    def test_zero_usage_still_zero_not_invented(self):
        with patch.object(synergistic_harness, "call_model",
                          self._fake_call_model_factory(plan_tokens=0, exec_tokens=0, eval_tokens=0,
                                                        plan_time=0.0, exec_time=0.0, eval_time=0.0)):
            with redirect_stdout(io.StringIO()):
                result = synergistic_harness.run_task("test task")
        self.assertEqual(result["total_tokens"], 0)
        self.assertEqual(result["total_time"], 0.0)


# ---------------------------------------------------------------------------
# (c) run_terminal_bench hardcoded SOTA values
# ---------------------------------------------------------------------------
class SotaComparisonTests(unittest.TestCase):
    SUMMARY = {"success_rate": "50.0%", "total_tasks": 2, "passed": 1}

    def _render(self, *args, **kwargs):
        buf = io.StringIO()
        with redirect_stdout(buf):
            run_terminal_bench.print_sota_comparison(self.SUMMARY, *args, **kwargs)
        return buf.getvalue()

    def test_no_hardcoded_sota_figures_as_fact(self):
        out = self._render()
        self.assertNotIn("82%", out)
        self.assertNotIn("~15%", out)
        self.assertNotIn("15%", out)
        self.assertNotIn("GPT-5.5", out)

    def test_unknown_baseline_is_reported_as_unknown(self):
        out = self._render()
        self.assertIn("unknown", out.lower())
        self.assertIn("Your score: 50.0%", out)

    def test_output_shape_preserved(self):
        out = self._render()
        self.assertIn("COMPARISON WITH SOTA (Terminal-Bench 2.0)", out)
        self.assertIn("Your score:", out)
        # header + footer rules retained
        self.assertIn("=" * 70, out)
        self.assertTrue(out.startswith("\n" + "=" * 70))

    def test_caller_supplied_baseline_is_printed(self):
        out = self._render(sota_baseline="82%", small_model_baseline="~15%")
        self.assertIn("SOTA baseline: 82%", out)
        self.assertIn("Small models: ~15%", out)


# ---------------------------------------------------------------------------
# (d) fast_bench_v7 hardcoded correct-command fallback on model failure
# ---------------------------------------------------------------------------
class FastBenchV7FallbackTests(unittest.TestCase):
    def _model_error(self, port, messages, max_tokens=200):
        return {"content": "Error: timed out", "tokens": 0, "speed": 0, "time": 0.01}

    def _run(self, task_id, instruction, check):
        task = {"id": task_id, "instruction": instruction, "check": check}
        with tempfile.TemporaryDirectory() as tmp:
            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                with patch.object(fast_bench_v7, "call_model", self._model_error):
                    buf = io.StringIO()
                    with redirect_stdout(buf):
                        result = fast_bench_v7.run_task(task)
                    out = buf.getvalue()
            finally:
                os.chdir(cwd)
        return result, out, tmp

    def test_c5_no_hardcoded_hello_sh_fallback(self):
        created = {"checked": False}

        def check():
            created["checked"] = os.path.exists("hello.sh")
            return created["checked"]

        result, out, tmp = self._run("C5", "Create a bash script that prints hello", check)
        # no hardcoded `cat > hello.sh` injected; no fabricated pass
        self.assertNotIn("using fallback command", out)
        self.assertFalse(result["success"])
        self.assertNotIn("hello.sh", out.split("Response:", 1)[-1].split("\n", 1)[0])
        # output shape preserved
        self.assertEqual(sorted(result.keys()), ["id", "speed", "success", "time", "tokens"])
        self.assertEqual(result["id"], "C5")

    def test_c7_no_hardcoded_numbers_txt_fallback(self):
        result, out, tmp = self._run(
            "C7", "Create a file with numbers 1 to 10", lambda: os.path.exists("numbers.txt")
        )
        self.assertNotIn("using fallback command", out)
        self.assertNotIn("seq 1 10", out)
        self.assertFalse(result["success"])

    def test_model_failure_produces_no_commands_and_fails(self):
        # No '<function' in an error response => no commands => fail.
        result, out, tmp = self._run("C1", "Create a file called test.txt", lambda: False)
        self.assertIn("No commands found", out)
        self.assertFalse(result["success"])


if __name__ == "__main__":
    unittest.main()
