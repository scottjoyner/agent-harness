"""Regression tests for ``simple_dual.extract_bash`` parse misses.

A malformed or incomplete ``<function>`` payload must not yield a garbage
slice of unrelated model output that could then be executed as a command.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import simple_dual


class ExtractBashTests(unittest.TestCase):
    def test_well_formed_xml_returns_exact_command(self) -> None:
        content = '<function name="bash"><param name="command">ls -la</param></function>'
        self.assertEqual(simple_dual.extract_bash(content), "ls -la")

    def test_well_formed_xml_with_surrounding_text(self) -> None:
        content = (
            "Sure, here is the command:\n"
            '<function name="bash"><param name="command">echo hi</param></function>\n'
            "Done."
        )
        self.assertEqual(simple_dual.extract_bash(content), "echo hi")

    def test_no_function_tag_returns_none(self) -> None:
        self.assertIsNone(simple_dual.extract_bash('{"command": "echo hi"}'))

    def test_function_tag_without_command_param_returns_none(self) -> None:
        content = '<function name="bash"><param name="path">/tmp</param></function>'
        self.assertIsNone(simple_dual.extract_bash(content))

    def test_unterminated_param_returns_none(self) -> None:
        # The old code used content.find("</param>", start) == -1 as an end
        # index, truncating everything after the marker.
        content = '<function name="bash"><param name="command">echo hi'
        self.assertIsNone(simple_dual.extract_bash(content))

    def test_empty_command_keeps_existing_shape(self) -> None:
        content = '<function name="bash"><param name="command"></param></function>'
        self.assertEqual(simple_dual.extract_bash(content), "")


if __name__ == "__main__":
    unittest.main()
