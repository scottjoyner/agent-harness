from __future__ import annotations

import shutil
import tempfile
from typing import Any

from ..client import OpenAICompatibleClient
from ..core import HarnessConfig, ModelSpec
from ..parsers import parse_tool_calls
from ..tools import Sandbox
from .base import AgentHarness


_STANDARD_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "bash",
            "description": "Run a shell command in the task sandbox.",
            "parameters": {
                "type": "object",
                "properties": {"command": {"type": "string"}},
                "required": ["command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read",
            "description": "Read a file in the task sandbox.",
            "parameters": {
                "type": "object",
                "properties": {"filePath": {"type": "string"}, "path": {"type": "string"}},
                "required": ["filePath"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write",
            "description": "Write literal content to a file in the task sandbox.",
            "parameters": {
                "type": "object",
                "properties": {
                    "filePath": {"type": "string"},
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["filePath", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "edit",
            "description": "Replace one exact text span in a file.",
            "parameters": {
                "type": "object",
                "properties": {
                    "filePath": {"type": "string"},
                    "path": {"type": "string"},
                    "oldText": {"type": "string"},
                    "oldString": {"type": "string"},
                    "newText": {"type": "string"},
                    "newString": {"type": "string"},
                },
                "required": ["filePath"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list",
            "description": "List a directory in the task sandbox.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
]


MINICPM5_SYSTEM = """You are a terminal agent with bash, read, write, edit, and list tools.
Complete the task by calling exactly one tool per turn.
For bash, emit one command that performs the requested work.
Do not claim a file exists or invent command output; use a tool first."""
VIBETHINKER_SYSTEM = """You are a reasoning and planning model.
Analyze the request, produce a concise plan, and evaluate evidence from tool results.
Do not execute tools unless the caller explicitly enables them."""
LFM25_SYSTEM = """You are an autonomous terminal agent.
Use pythonic tool calls in this exact form:
<|tool_call_start|>[tool_name(arg="value", flag=True)]<|tool_call_end|>
Run commands and write outputs to files; never invent results."""
REFINED_SYSTEM = """You are a terminal agent using RefinedToolCallV5 tool syntax.
Emit one tool call per turn and stop after the call."""


class OpenAIAdapter:
    def __init__(
        self,
        spec: ModelSpec,
        *,
        client: OpenAICompatibleClient | None = None,
        sandbox: Sandbox | None = None,
        system_prompt: str = "You are a helpful autonomous agent. Use the available tools to complete the task.",
        parser_name: str | None = None,
        tools: list[dict[str, Any]] | None = None,
        enable_tools: bool = True,
        max_turns: int = 8,
        **kwargs: Any,
    ) -> None:
        if max_turns < 1:
            raise ValueError("max_turns must be at least 1")
        self.spec = spec
        self.client = client or OpenAICompatibleClient(
            spec.endpoint,
            spec.model,
            timeout=spec.timeout,
            api_key_env=spec.api_key_env or "OPENAI_API_KEY",
        )
        self.sandbox = sandbox or Sandbox(tempfile.mkdtemp(prefix="agent-harness-"))
        self._owns_sandbox = sandbox is None
        self.parser_name = parser_name or spec.parser
        self.tools = list(_STANDARD_TOOLS if tools is None else tools) if enable_tools else []
        self.last_usage: dict[str, Any] = {}
        self.last_tool_calls: list = []
        self.config = HarnessConfig(
            system_prompt=system_prompt,
            max_turns=max_turns,
            max_tokens=spec.max_tokens,
            timeout=spec.timeout,
            tools=tuple(
                tool["function"]["name"]
                for tool in self.tools
                if isinstance(tool, dict) and isinstance(tool.get("function"), dict)
            ),
            cleanup_sandbox=False,
        )

    def close(self) -> None:
        if self._owns_sandbox:
            shutil.rmtree(self.sandbox.root, ignore_errors=True)

    def __enter__(self) -> OpenAIAdapter:
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()

    def generate(self, messages: list[dict[str, Any]], max_new_tokens: int = 512) -> str:
        if max_new_tokens < 1:
            raise ValueError("max_new_tokens must be at least 1")
        self.last_tool_calls = []
        response = self.client.chat(
            messages,
            max_tokens=max_new_tokens,
            temperature=self.spec.temperature,
            tools=self.tools or None,
            stop=list(self.config.stop) if self.config.stop else None,
        )
        self.last_usage = dict(response.usage)
        self.last_tool_calls = list(response.tool_calls)
        return response.content

    def parse(self, text: str) -> list[Any]:
        return parse_tool_calls(text, self.parser_name)

    def harness(self, *, model_name: str | None = None, runner_name: str = "openai", sandbox: Sandbox | None = None) -> AgentHarness:
        return AgentHarness(
            self,
            self.parse,
            self.config,
            sandbox=sandbox or self.sandbox,
            model_name=model_name or self.spec.name,
            runner_name=runner_name,
        )


class MiniCPM5Adapter(OpenAIAdapter):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs.setdefault("parser_name", "minicpm5")
        kwargs.setdefault("system_prompt", MINICPM5_SYSTEM)
        super().__init__(*args, **kwargs)


class VibeThinkerAdapter(OpenAIAdapter):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs.setdefault("parser_name", "native")
        kwargs.setdefault("system_prompt", VIBETHINKER_SYSTEM)
        kwargs.setdefault("enable_tools", False)
        super().__init__(*args, **kwargs)


class LFM25Adapter(OpenAIAdapter):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs.setdefault("parser_name", "lfm25")
        kwargs.setdefault("system_prompt", LFM25_SYSTEM)
        super().__init__(*args, **kwargs)


class RefinedToolCallV5Adapter(OpenAIAdapter):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs.setdefault("parser_name", "refined")
        kwargs.setdefault("system_prompt", REFINED_SYSTEM)
        super().__init__(*args, **kwargs)


def minicpm5_x1_370(**kwargs: Any) -> MiniCPM5Adapter:
    spec = ModelSpec(
        name=kwargs.pop("name", "minicpm5-2b-fp16-x1-370"),
        endpoint=kwargs.pop("endpoint", "http://100.64.43.123:1234/v1"),
        model=kwargs.pop("model", "minicpm5-2b"),
        parser="minicpm5",
        metadata={**kwargs.pop("metadata", {}), "node": "x1-370", "quantization": "fp16", "backend": "dflash"},
    )
    return MiniCPM5Adapter(spec, **kwargs)


def minicpm5_local_tunnel(**kwargs: Any) -> MiniCPM5Adapter:
    spec = ModelSpec(
        name=kwargs.pop("name", "minicpm5-2b-fp16-x1-370-tunnel"),
        endpoint=kwargs.pop("endpoint", "http://127.0.0.1:1235/v1"),
        model=kwargs.pop("model", "minicpm5-2b"),
        parser="minicpm5",
        metadata={**kwargs.pop("metadata", {}), "node": "x1-370", "quantization": "fp16", "backend": "dflash", "transport": "ssh-tunnel"},
    )
    return MiniCPM5Adapter(spec, **kwargs)


def _spec_from_kwargs(name: str, parser: str, kwargs: dict[str, Any]) -> ModelSpec:
    endpoint = kwargs.pop("endpoint", None)
    model = kwargs.pop("model", None)
    if endpoint is None or model is None:
        raise ValueError(f"{name} requires endpoint and model")
    return ModelSpec(
        name=kwargs.pop("name", model),
        endpoint=endpoint,
        model=model,
        parser=parser,
        temperature=float(kwargs.pop("temperature", 0.0)),
        max_tokens=int(kwargs.pop("max_tokens", 512)),
        timeout=float(kwargs.pop("timeout", 180.0)),
        api_key_env=kwargs.pop("api_key_env", ""),
        metadata=dict(kwargs.pop("metadata", {}) or {}),
    )


def create_adapter(name: str, **kwargs: Any) -> OpenAIAdapter:
    normalized = name.lower()
    if normalized == "minicpm5":
        return MiniCPM5Adapter(_spec_from_kwargs(name, "minicpm5", kwargs), **kwargs)
    if normalized == "minicpm5-x1-370":
        return minicpm5_x1_370(**kwargs)
    if normalized == "minicpm5-tunnel":
        return minicpm5_local_tunnel(**kwargs)
    if normalized == "vibethinker":
        return VibeThinkerAdapter(_spec_from_kwargs(name, "native", kwargs), **kwargs)
    if normalized == "lfm25":
        return LFM25Adapter(_spec_from_kwargs(name, "lfm25", kwargs), **kwargs)
    if normalized == "refinedtoolcallv5":
        return RefinedToolCallV5Adapter(_spec_from_kwargs(name, "refined", kwargs), **kwargs)
    if normalized in {"openai", "generic"}:
        return OpenAIAdapter(_spec_from_kwargs(name, kwargs.pop("parser", "native"), kwargs), **kwargs)
    raise ValueError(f"unknown adapter: {name}")


__all__ = [
    "LFM25Adapter",
    "MiniCPM5Adapter",
    "OpenAIAdapter",
    "RefinedToolCallV5Adapter",
    "VibeThinkerAdapter",
    "create_adapter",
    "minicpm5_local_tunnel",
    "minicpm5_x1_370",
]
