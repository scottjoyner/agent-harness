import unittest

from agent_harness.core import ToolCall
from agent_harness.parsers import (
    parse_lfm25_tool_calls,
    parse_minicpm5_tool_calls,
    parse_native_tool_calls,
    parse_notools_tool_calls,
    parse_openai_tool_calls,
    parse_refined_tool_calls,
    parse_tool_calls,
)


class ParserTests(unittest.TestCase):
    def test_native_json_and_function_wrappers(self) -> None:
        calls = parse_native_tool_calls(
            '{"name":"write","arguments":{"filePath":"out.txt","content":"hello"}}'
            '{"function":{"name":"read","parameters":{"path":"out.txt"}}}'
        )
        self.assertEqual(
            calls,
            [
                ToolCall("write", {"filePath": "out.txt", "content": "hello"}),
                ToolCall("read", {"path": "out.txt"}),
            ],
        )

    def test_refined_and_canonical_dialects(self) -> None:
        refined = parse_refined_tool_calls(
            '<tool_call name="write">{"filePath":"out.txt","content":"hello"}</tool_call>'
        )
        canonical = parse_refined_tool_calls(
            '<tool_call> {"name":"read","arguments":{"path":"out.txt"}} </tool_call>'
        )
        self.assertEqual(
            [(call.name, call.arguments) for call in refined],
            [("write", {"filePath": "out.txt", "content": "hello"})],
        )
        self.assertEqual(
            [(call.name, call.arguments) for call in canonical],
            [("read", {"path": "out.txt"})],
        )

    def test_minicpm5_xml_and_shell_fallbacks(self) -> None:
        xml = parse_minicpm5_tool_calls(
            '<function name="write">'
            '<param name="filePath"><![CDATA[out.txt]]></param>'
            '<param name="content"><![CDATA[hello]]></param>'
            '</' 'function>'
        )
        bad_bash = parse_minicpm5_tool_calls('<bash command="printf ok" />')
        code = parse_minicpm5_tool_calls('```bash\nprintf ok\n```')
        self.assertEqual(
            [(call.name, call.arguments) for call in xml],
            [("write", {"filePath": "out.txt", "content": "hello"})],
        )
        self.assertEqual(
            [(call.name, call.arguments) for call in bad_bash],
            [("bash", {"command": "printf ok"})],
        )
        self.assertEqual(
            [(call.name, call.arguments) for call in code],
            [("bash", {"command": "printf ok"})],
        )

    def test_lfm25_native_markers(self) -> None:
        calls = parse_lfm25_tool_calls(
            '<|tool_call_start|>[write(filePath="out.txt", content="hello")]<|tool_call_end|>'
        )
        self.assertEqual(
            [(call.name, call.arguments) for call in calls],
            [("write", {"filePath": "out.txt", "content": "hello"})],
        )

    def test_lfm25_rejects_non_literal_arguments(self) -> None:
        calls = parse_lfm25_tool_calls(
            '<|tool_call_start|>[write(filePath="out.txt", content=UNKNOWN)]<|tool_call_end|>'
        )
        self.assertEqual(calls, [])

    def test_native_malformed_arguments_are_ignored(self) -> None:
        self.assertEqual(
            parse_native_tool_calls('{"name":"read","arguments":"not-json"}'),
            [],
        )

    def test_openai_malformed_arguments_are_reported(self) -> None:
        calls = parse_openai_tool_calls(
            {
                "tool_calls": [
                    {
                        "id": "call-1",
                        "function": {"name": "read", "arguments": "not-json"},
                    },
                    {
                        "id": "call-2",
                        "function": {"name": "read", "arguments": []},
                    },
                    {
                        "id": "call-3",
                        "function": {"name": "write", "arguments": '{"filePath":"out.txt"}'},
                    },
                ]
            }
        )
        self.assertEqual(
            [call.error for call in calls],
            ["invalid tool arguments", "invalid tool arguments", ""],
        )
        self.assertEqual(calls[2].name, "write")

    def test_notools_positional_args(self) -> None:
        calls = parse_notools_tool_calls(
            '<|tool_call_start|>[readFile("/app/test.txt")]<|tool_call_end|>'
        )
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].name, "read")
        self.assertEqual(calls[0].arguments.get("path"), "/app/test.txt")

    def test_notools_bash_command(self) -> None:
        calls = parse_notools_tool_calls(
            '<|tool_call_start|>[bash("ls -la")]<|tool_call_end|>'
        )
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].name, "bash")
        self.assertEqual(calls[0].arguments.get("command"), "ls -la")

    def test_notools_write_with_two_args(self) -> None:
        calls = parse_notools_tool_calls(
            '<|tool_call_start|>[writeFile("test.txt", "hello")]<|tool_call_end|>'
        )
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].name, "write")
        self.assertEqual(calls[0].arguments.get("path"), "test.txt")
        self.assertEqual(calls[0].arguments.get("content"), "hello")

    def test_unknown_dialect_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "unknown tool-call dialect"):
            parse_tool_calls("{}", "unknown")


if __name__ == "__main__":
    unittest.main()
