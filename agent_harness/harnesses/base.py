from __future__ import annotations

import re
import tempfile
from datetime import datetime, timezone
from typing import Any, Callable

from ..core import HarnessConfig, ModelDriver, StepResult, TaskResult, ToolCall, ToolResult
from ..tools import Sandbox

_COMPLETION_MARKERS = ("done", "completed", "complete", "finished")
# Word-boundary matching: "not done" / "incomplete" must NOT count as done.
_COMPLETION_PATTERN = re.compile(
    r"\b(?:" + "|".join(re.escape(marker) for marker in _COMPLETION_MARKERS) + r")\b",
    re.IGNORECASE,
)
# Negation words appearing (with optional intervening words) right before a marker.
_NEGATION_PATTERN = re.compile(
    r"(?:\b(?:not|never|no|nor|cannot|can't|cant|wont|won't|wouldnt|wouldn't|"
    r"isnt|isn't|arent|aren't|wasnt|wasn't|werent|weren't|incomplete|"
    r"unfinished|undone)\b|n't\b)[\w\s'-]*$",
    re.IGNORECASE,
)
_REFUSAL_MARKERS = (
    "i can't", "cannot", "unable to", "i am not able", "i'm not able",
    "i will not", "i won't", "refuse", "as an ai", "as a language model",
)


def _is_completion(text: str) -> bool:
    """True if `text` signals completion with an un-negated marker word."""
    for match in _COMPLETION_PATTERN.finditer(text):
        prefix = text[max(0, match.start() - 48): match.start()]
        if _NEGATION_PATTERN.search(prefix):
            continue
        return True
    return False


class AgentHarness:
    def __init__(
        self,
        driver: ModelDriver,
        parser: Callable[[str], list[ToolCall]],
        config: HarnessConfig,
        sandbox: Sandbox | None = None,
        model_name: str = "model",
        runner_name: str = "agent-harness",
        format_tool_result: Callable[[ToolResult], str] | None = None,
    ) -> None:
        self.driver = driver
        self.parser = parser
        self.config = config
        self.sandbox = sandbox or Sandbox(tempfile.mkdtemp(prefix="agent-harness-"))
        self._owns_sandbox = sandbox is None
        self.model_name = model_name
        self.runner_name = runner_name
        self.format_tool_result = format_tool_result or (
            lambda result: (
                f"<tool_result>{result.output}</tool_result>"
                + (f"<tool_error>{result.error}</tool_error>" if result.error else "")
                + (
                    f"<returncode>{result.returncode}</returncode>"
                    if result.returncode is not None
                    else ""
                )
            )
        )

    def _messages(self, prompt: str, replay_context: list[dict[str, Any]]) -> list[dict[str, Any]]:
        messages = [dict(message) for message in replay_context]
        messages.insert(0, {"role": "system", "content": self.config.system_prompt})
        messages.append({"role": "user", "content": prompt})
        return messages

    @staticmethod
    def _merge_usage(total: dict[str, Any], usage: dict[str, Any]) -> None:
        for key, value in usage.items():
            if isinstance(value, int) and isinstance(total.get(key), int):
                total[key] += value
            else:
                total[key] = value

    def run(
        self,
        prompt: str,
        *,
        task_id: str = "task",
        checks: list[dict[str, Any]] | None = None,
        tools: list[str] | None = None,
        max_turns: int | None = None,
        max_tokens: int | None = None,
        replay_context: list[dict[str, Any]] | None = None,
    ) -> TaskResult:
        checks = list(checks or [])
        allowed_tools = set(self.config.tools if tools is None else tools)
        turns_limit = int(self.config.max_turns if max_turns is None else max_turns)
        token_limit = int(self.config.max_tokens if max_tokens is None else max_tokens)
        if turns_limit < 1 or token_limit < 1:
            raise ValueError("max_turns and max_tokens must be at least 1")
        messages = self._messages(prompt, list(replay_context or []))
        steps: list[StepResult] = []
        transcript: list[dict[str, Any]] = []
        completed = False
        error = ""
        usage: dict[str, Any] = {}
        started = datetime.now(timezone.utc)
        try:
            for turn in range(1, turns_limit + 1):
                # Reset sticky per-turn state so earlier errors don't leak forward.
                error = ""
                text = self.driver.generate(messages, max_new_tokens=token_limit)
                turn_usage = dict(getattr(self.driver, "last_usage", {}) or {})
                self._merge_usage(usage, turn_usage)
                transcript.append({"role": "assistant", "content": text})
                calls = self.parser(text)
                if not calls:
                    calls = list(getattr(self.driver, "last_tool_calls", []) or [])
                step = StepResult(turn=turn, assistant=text, calls=calls)
                if not calls:
                    if any(
                        marker in text.lower()
                        for marker in _REFUSAL_MARKERS
                    ):
                        error = "model refused to complete the task"
                        completed = False
                    else:
                        completed = bool(text.strip()) and (
                            not self.config.require_completion_marker
                            or _is_completion(text)
                        )
                    messages.append({"role": "assistant", "content": text})
                    steps.append(step)
                    break
                results: list[ToolResult] = []
                messages.append({"role": "assistant", "content": text})
                for call in calls:
                    if call.error:
                        result = ToolResult(
                            call.name,
                            "",
                            call_id=call.call_id,
                            error=call.error,
                        )
                    elif call.name not in allowed_tools:
                        result = ToolResult(
                            call.name,
                            "",
                            call_id=call.call_id,
                            error=f"tool not allowed: {call.name}",
                        )
                    elif call.arguments is None:
                        result = ToolResult(
                            call.name,
                            "",
                            call_id=call.call_id,
                            error="could not parse arguments",
                        )
                    else:
                        result = self.sandbox.execute(call.name, call.arguments)
                        result.call_id = call.call_id
                    results.append(result)
                    transcript.append(
                        {
                            "role": "tool",
                            "name": call.name,
                            "content": result.output,
                            "error": result.error,
                        }
                    )
                    messages.append(
                        {
                            "role": "user",
                            "content": self.format_tool_result(result),
                        }
                    )
                step.results = results
                steps.append(step)
                if any(result.error for result in results):
                    error = next(
                        (result.error for result in results if result.error),
                        "",
                    )
            if not completed and not error:
                error = "max turns reached without completion"
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            transcript.append({"role": "error", "content": error})
        finally:
            finished = datetime.now(timezone.utc)
            passed, total, check_results = self.sandbox.verify(checks)
            if self._owns_sandbox and self.config.cleanup_sandbox:
                import shutil

                shutil.rmtree(self.sandbox.root, ignore_errors=True)
            success = completed and not error and (passed == total if total else True)
        result = TaskResult(
            task_id=str(task_id),
            model=self.model_name,
            runner=self.runner_name,
            prompt=prompt,
            success=success,
            completed=completed,
            checks_passed=passed,
            checks_total=total,
            turns=len(steps),
            error=error,
            usage=usage,
            steps=steps,
            transcript=transcript,
            started_at=started.isoformat(),
            finished_at=finished.isoformat(),
            duration_seconds=(finished - started).total_seconds(),
            checks=checks,
            check_results=[result.to_dict() for result in check_results],
            metadata={"sandbox": str(self.sandbox.root)},
        )
        return result


def run_task(
    driver: ModelDriver,
    parser: Callable[[str], list[ToolCall]],
    prompt: str,
    config: HarnessConfig,
    *,
    sandbox: Sandbox | None = None,
    model_name: str = "model",
    runner_name: str = "agent-harness",
    format_tool_result: Callable[[ToolResult], str] | None = None,
    checks: list[dict[str, Any]] | None = None,
    task_id: str = "task",
    **kwargs: Any,
) -> TaskResult:
    return AgentHarness(
        driver,
        parser,
        config,
        sandbox=sandbox,
        model_name=model_name,
        runner_name=runner_name,
        format_tool_result=format_tool_result,
    ).run(prompt, task_id=task_id, checks=checks, **kwargs)


def format_bench_results(results: list[TaskResult]) -> str:
    lines = [
        "## Task-completion benchmark",
        "",
        "| task | success | checks | turns | completed |",
        "| --- | --- | --- | --- | --- |",
    ]
    for result in results:
        lines.append(
            f"| {result.task_id} | {'yes' if result.success else 'no'} | "
            f"{result.checks_passed}/{result.checks_total} | {result.turns} | "
            f"{'yes' if result.completed else 'no'} |"
        )
    passed = sum(result.success for result in results)
    lines += [
        "",
        f"**completion: {passed}/{len(results)} tasks fully passed "
        f"({(passed / len(results) * 100) if results else 0:.0f}%)**",
    ]
    return "\n".join(lines)
