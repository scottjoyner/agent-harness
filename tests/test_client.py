import io
import json
import os
import unittest
import urllib.error
from unittest.mock import patch

from agent_harness.client import OpenAICompatibleClient, _normalise_endpoint
from agent_harness.core import ToolCall


class FakeResponse:
    """Minimal stand-in for the context manager returned by urlopen."""

    def __init__(self, raw: bytes) -> None:
        self.raw = raw

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self) -> bytes:
        return self.raw


class ClientConfigurationTests(unittest.TestCase):
    def test_endpoint_normalisation(self) -> None:
        cases = {
            "http://model.test:8000": ("http://model.test:8000", "/v1"),
            "http://model.test:8000/": ("http://model.test:8000", "/v1"),
            "http://model.test:8000/v1": ("http://model.test:8000", "/v1"),
            "http://model.test:8000/v1/": ("http://model.test:8000", "/v1"),
            "http://model.test:8000/api": ("http://model.test:8000", "/api"),
            "http://model.test:8000/api/": ("http://model.test:8000", "/api"),
            "https://model.test/prefix/v1": ("https://model.test/prefix", "/v1"),
        }
        for url, expected in cases.items():
            with self.subTest(url=url):
                self.assertEqual(
                    (_normalise_endpoint(url).base, _normalise_endpoint(url).api_path),
                    expected,
                )

    def test_api_key_precedence_and_headers(self) -> None:
        with patch.dict(os.environ, {"HARNESS_TEST_KEY": "env-key"}):
            from_env = OpenAICompatibleClient("http://model.test", "m", api_key_env="HARNESS_TEST_KEY")
            explicit = OpenAICompatibleClient(
                "http://model.test", "m", api_key="arg-key", api_key_env="HARNESS_TEST_KEY"
            )
            disabled = OpenAICompatibleClient("http://model.test", "m", api_key_env="")

        self.assertEqual(from_env.api_key, "env-key")
        self.assertEqual(explicit.api_key, "arg-key")
        self.assertEqual(disabled.api_key, "")
        self.assertEqual(
            from_env._headers(),
            {"Content-Type": "application/json", "Authorization": "Bearer env-key"},
        )
        self.assertEqual(disabled._headers(), {"Content-Type": "application/json"})

    def test_defaults(self) -> None:
        client = OpenAICompatibleClient("http://model.test", "model-x")

        self.assertEqual(client.model, "model-x")
        self.assertEqual(client.timeout, 180.0)
        self.assertEqual(client.endpoint.api_path, "/v1")


class RequestTests(unittest.TestCase):
    def client(self) -> OpenAICompatibleClient:
        return OpenAICompatibleClient("http://model.test:9/v1", "m", api_key="k", timeout=7.5)

    def test_request_builds_json_post_and_passes_timeout(self) -> None:
        client = self.client()
        with patch("agent_harness.client.urllib.request.urlopen", return_value=FakeResponse(b'{"ok": true}')) as urlopen:
            payload = client._request("POST", "/v1/chat/completions", {"prompt": "hi"})

        self.assertEqual(payload, {"ok": True})
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "http://model.test:9/v1/chat/completions")
        self.assertEqual(request.method, "POST")
        self.assertEqual(json.loads(request.data.decode("utf-8")), {"prompt": "hi"})
        self.assertEqual(request.headers["Authorization"], "Bearer k")
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 7.5)

    def test_get_request_has_no_body(self) -> None:
        with patch("agent_harness.client.urllib.request.urlopen", return_value=FakeResponse(b"{}")) as urlopen:
            self.client()._request("GET", "/v1/models")

        self.assertIsNone(urlopen.call_args.args[0].data)
        self.assertEqual(urlopen.call_args.args[0].method, "GET")

    def test_empty_response_is_an_empty_object(self) -> None:
        with patch("agent_harness.client.urllib.request.urlopen", return_value=FakeResponse(b"")):
            self.assertEqual(self.client()._request("GET", "/v1/models"), {})

    def test_http_error_includes_status_and_body(self) -> None:
        error = urllib.error.HTTPError(
            "http://model.test", 503, "busy", {}, io.BytesIO(b'{"error":"busy"}')
        )
        with patch("agent_harness.client.urllib.request.urlopen", side_effect=error):
            with self.assertRaises(RuntimeError) as caught:
                self.client()._request("GET", "/v1/models")

        message = str(caught.exception)
        self.assertIn("model endpoint returned 503", message)
        self.assertIn('{"error":"busy"}', message)
        self.assertIs(caught.exception.__cause__, error)

    def test_url_error_maps_reason(self) -> None:
        error = urllib.error.URLError("connection refused")
        with patch("agent_harness.client.urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(RuntimeError, "model endpoint unavailable: connection refused"):
                self.client()._request("GET", "/v1/models")

    def test_invalid_json_is_reported(self) -> None:
        with patch("agent_harness.client.urllib.request.urlopen", return_value=FakeResponse(b"not json")):
            with self.assertRaisesRegex(RuntimeError, "model endpoint returned invalid JSON"):
                self.client()._request("GET", "/v1/models")

    def test_non_object_json_is_reported(self) -> None:
        with patch("agent_harness.client.urllib.request.urlopen", return_value=FakeResponse(b"[1, 2]")):
            with self.assertRaisesRegex(RuntimeError, "model endpoint returned a non-object JSON response"):
                self.client()._request("GET", "/v1/models")


class ModelDiscoveryTests(unittest.TestCase):
    def client(self) -> OpenAICompatibleClient:
        return OpenAICompatibleClient("http://model.test:9/v1", "m")

    def test_models_filters_invalid_rows_and_stringifies_ids(self) -> None:
        payload = {
            "data": [{"id": "one"}, {"id": 42}, {"name": "no id"}, {}, "row", {"id": ""}]
        }
        client = self.client()
        with patch.object(client, "_request", return_value=payload) as request:
            models = client.models()

        self.assertEqual(models, ["one", "42"])
        request.assert_called_once_with("GET", "/v1/models")

    def test_models_handles_missing_or_non_list_data(self) -> None:
        for payload in ({}, {"data": {"id": "one"}}, {"data": None}):
            with self.subTest(payload=payload):
                client = self.client()
                with patch.object(client, "_request", return_value=payload):
                    self.assertEqual(client.models(), [])

    def test_health_reports_endpoint_and_models(self) -> None:
        client = self.client()
        with patch.object(client, "_request", return_value={"data": [{"id": "one"}]}):
            health = client.health()

        self.assertEqual(
            health,
            {"ok": True, "endpoint": "http://model.test:9", "models": ["one"]},
        )


class ToolCallParsingTests(unittest.TestCase):
    def parse(self, message):
        return OpenAICompatibleClient._tool_calls(message)

    def test_dict_and_json_string_arguments(self) -> None:
        raw = [
            {"id": "c1", "function": {"name": "bash", "arguments": {"command": "pwd"}}},
            {"id": "c2", "function": {"name": "read", "arguments": '{"path":"a.txt"}'}},
        ]
        calls = self.parse({"tool_calls": raw})

        self.assertEqual([call.name for call in calls], ["bash", "read"])
        self.assertEqual([call.arguments for call in calls], [{"command": "pwd"}, {"path": "a.txt"}])
        self.assertEqual([call.call_id for call in calls], ["c1", "c2"])
        self.assertEqual([call.error for call in calls], ["", ""])
        self.assertEqual([call.raw for call in calls], raw)

    def test_invalid_arguments_are_reported_not_raised(self) -> None:
        calls = self.parse(
            {
                "tool_calls": [
                    {"id": "bad-json", "function": {"name": "bash", "arguments": "{oops"}},
                    {"id": "bad-type", "function": {"name": "bash", "arguments": [1, 2]}},
                ]
            }
        )

        self.assertEqual(len(calls), 2)
        for call in calls:
            self.assertIsInstance(call, ToolCall)
            self.assertEqual(call.arguments, {})
            self.assertEqual(call.error, "invalid tool arguments")
        self.assertEqual([call.call_id for call in calls], ["bad-json", "bad-type"])

    def test_malformed_entries_are_skipped(self) -> None:
        for message in (
            {},
            {"tool_calls": None},
            {"tool_calls": "not a list"},
            {
                "tool_calls": [
                    "entry",
                    {"function": {}},
                    {"function": {"arguments": {}}},
                    {"function": "not a dict"},
                ]
            },
        ):
            with self.subTest(message=message):
                self.assertEqual(self.parse(message), [])


class ChatTests(unittest.TestCase):
    def client(self) -> OpenAICompatibleClient:
        return OpenAICompatibleClient("http://model.test:9", "fake-model", api_key="k")

    def send(self, client, payload, **kwargs):
        with patch.object(client, "_request", return_value=payload) as request:
            response = client.chat([{"role": "user", "content": "hi"}], **kwargs)
        return response, request.call_args

    def test_minimal_request_body_and_response_mapping(self) -> None:
        payload = {"choices": [{"message": {"content": "hello"}}], "usage": {"total_tokens": 4}}
        response, call = self.send(self.client(), payload)

        self.assertEqual(call.args[0], "POST")
        self.assertEqual(call.args[1], "/v1/chat/completions")
        self.assertEqual(
            call.args[2],
            {
                "model": "fake-model",
                "messages": [{"role": "user", "content": "hi"}],
                "max_tokens": 512,
                "stream": False,
            },
        )
        self.assertEqual(response.content, "hello")
        self.assertEqual(response.reasoning, "")
        self.assertEqual(response.tool_calls, [])
        self.assertEqual(response.usage, {"total_tokens": 4})
        self.assertIs(response.raw, payload)

    def test_optional_request_fields_and_extra_overrides(self) -> None:
        tools = [{"type": "function", "function": {"name": "bash"}}]
        _, call = self.send(
            self.client(),
            {"choices": [{"message": {"content": ""}}]},
            max_tokens=64,
            temperature=0.0,
            tools=tools,
            tool_choice="auto",
            stop=["END"],
            extra={"top_p": 0.9, "max_tokens": 32},
        )

        self.assertEqual(
            call.args[2],
            {
                "model": "fake-model",
                "messages": [{"role": "user", "content": "hi"}],
                "max_tokens": 32,
                "stream": False,
                "temperature": 0.0,
                "tools": tools,
                "tool_choice": "auto",
                "stop": ["END"],
                "top_p": 0.9,
            },
        )

    def test_reasoning_content_falls_back_when_content_is_empty(self) -> None:
        payload = {
            "choices": [{"message": {"content": "", "reasoning_content": "thought"}}],
            "usage": "not a dict",
        }
        response, _ = self.send(self.client(), payload)

        self.assertEqual(response.content, "thought")
        self.assertEqual(response.reasoning, "thought")
        self.assertEqual(response.usage, {})

    def test_tool_calls_from_chat_response(self) -> None:
        payload = {
            "choices": [
                {
                    "message": {
                        "tool_calls": [
                            {
                                "id": "c1",
                                "function": {"name": "bash", "arguments": '{"command":"pwd"}'},
                            }
                        ]
                    }
                }
            ]
        }
        response, _ = self.send(self.client(), payload)

        self.assertEqual(response.content, "")
        self.assertEqual(len(response.tool_calls), 1)
        self.assertEqual(response.tool_calls[0].name, "bash")
        self.assertEqual(response.tool_calls[0].arguments, {"command": "pwd"})

    def test_missing_or_malformed_choices_are_reported(self) -> None:
        for payload in ({}, {"choices": []}, {"choices": ["bad"]}):
            with self.subTest(payload=payload):
                with self.assertRaisesRegex(RuntimeError, "model endpoint returned no choices"):
                    self.send(self.client(), payload)

    def test_non_dict_message_is_treated_as_empty(self) -> None:
        response, _ = self.send(self.client(), {"choices": [{"message": "bad"}]})

        self.assertEqual(response.content, "")
        self.assertEqual(response.tool_calls, [])

    def test_chat_over_patched_urlopen(self) -> None:
        body = {
            "choices": [
                {"message": {"content": "done", "tool_calls": []}},
            ]
        }
        client = self.client()
        with patch(
            "agent_harness.client.urllib.request.urlopen",
            return_value=FakeResponse(json.dumps(body).encode("utf-8")),
        ) as urlopen:
            response = client.chat([{"role": "user", "content": "go"}])

        self.assertEqual(response.content, "done")
        self.assertEqual(urlopen.call_args.args[0].full_url, "http://model.test:9/v1/chat/completions")


if __name__ == "__main__":
    unittest.main()
