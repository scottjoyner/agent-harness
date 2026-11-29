"""Hermetic contract tests for synergistic_harness.extract_tool_call.

Pure in-memory string inputs only: no model, network, filesystem or DB I/O.
"""
from __future__ import annotations

import importlib.util
import os
import unittest
from pathlib import Path

_MODULE_PATH = Path(
    os.environ.get(
        "R57_HARNESS_PATH",
        str(Path(__file__).resolve().parent / "synergistic_harness.py"),
    )
)


def _load_extract_tool_call():
    spec = importlib.util.spec_from_file_location("r57_synergistic_harness", _MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.extract_tool_call


class ExtractToolCallTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # staticmethod avoids instance binding (the function takes only content).
        cls.extract = staticmethod(_load_extract_tool_call())

    def test_single_param(self):
        self.assertEqual(
            self.extract('<function name="bash"><param name="command">echo hi</param></function>'),
            {"name": "bash", "arguments": {"command": "echo hi"}},
        )

    def test_multiple_params_with_surrounding_prose(self):
        content = (
            'Sure, here is the call: <function name="write">'
            '<param name="path">/tmp/x</param>'
            '<param name="content">hello</param>'
            '</function> done.'
        )
        self.assertEqual(
            self.extract(content),
            {"name": "write", "arguments": {"path": "/tmp/x", "content": "hello"}},
        )

    def test_no_function_token_fails_closed(self):
        for content in (
            "plain prose with no call at all",
            'a <param name="x">y</param> fragment without a function tag',
            "",
        ):
            with self.subTest(content=content):
                self.assertIsNone(self.extract(content))

    def test_function_without_params_has_empty_arguments(self):
        self.assertEqual(
            self.extract('<function name="search"></function>'),
            {"name": "search", "arguments": {}},
        )

    def test_malformed_function_name_is_taken_from_first_name_attribute(self):
        # Observed contract (latent defect flagged in r57 report): the parser
        # reads the first name="..." in the string, so a <function> lacking its
        # own name attribute borrows the first <param>'s name here.
        self.assertEqual(
            self.extract('<function><param name="command">id</param></function>'),
            {"name": "command", "arguments": {"command": "id"}},
        )


if __name__ == "__main__":
    unittest.main()
