from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


class ModelDriver(Protocol):
    def generate(self, messages: list[dict[str, Any]], max_new_tokens: int = 512) -> str: ...


@dataclass(frozen=True)
class ModelSpec:
    name: str
    endpoint: str
    model: str
    role: str = "agent"
    parser: str = "native"
    temperature: float = 0.0
    max_tokens: int = 512
    timeout: float = 180.0
    api_key_env: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: dict[str, Any]
    call_id: str = ""
    raw: Any = None
    error: str = ""


@dataclass
class ChatResponse:
    content: str
    reasoning: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class ToolResult:
    name: str
    output: str
    call_id: str = ""
    error: str = ""
    returncode: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "call_id": self.call_id,
            "output": self.output,
            "error": self.error,
            "returncode": self.returncode,
        }


@dataclass
class StepResult:
    turn: int
    assistant: str
    calls: list[ToolCall] = field(default_factory=list)
    results: list[ToolResult] = field(default_factory=list)
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "turn": self.turn,
            "assistant": self.assistant,
            "calls": [
                {"name": call.name, "arguments": call.arguments, "call_id": call.call_id}
                for call in self.calls
            ],
            "results": [result.to_dict() for result in self.results],
            "error": self.error,
        }


@dataclass
class TaskResult:
    task_id: str
    model: str
    runner: str
    prompt: str
    success: bool
    completed: bool
    checks_passed: int = 0
    checks_total: int = 0
    turns: int = 0
    error: str = ""
    usage: dict[str, Any] = field(default_factory=dict)
    steps: list[StepResult] = field(default_factory=list)
    transcript: list[dict[str, Any]] = field(default_factory=list)
    started_at: str = ""
    finished_at: str = ""
    duration_seconds: float = 0.0
    checks: list[dict[str, Any]] = field(default_factory=list)
    check_results: list[dict[str, Any]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "model": self.model,
            "runner": self.runner,
            "prompt": self.prompt,
            "success": self.success,
            "completed": self.completed,
            "checks_passed": self.checks_passed,
            "checks_total": self.checks_total,
            "turns": self.turns,
            "error": self.error,
            "usage": self.usage,
            "steps": [step.to_dict() for step in self.steps],
            "transcript": self.transcript,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "duration_seconds": self.duration_seconds,
            "checks": self.checks,
            "check_results": self.check_results,
            "metadata": self.metadata,
        }


@dataclass(frozen=True)
class HarnessConfig:
    system_prompt: str
    max_turns: int = 20
    max_tokens: int = 512
    timeout: float = 180.0
    tools: tuple[str, ...] = ("bash", "read", "write", "edit", "list")
    stop: tuple[str, ...] | None = None
    cleanup_sandbox: bool = True
    require_completion_marker: bool = True
