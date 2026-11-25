from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable, Protocol

from .core import TaskResult
from .routing import RoutingDecision, VectorRouter


@dataclass(frozen=True)
class SubagentSpec:
    name: str
    role: str
    adapter: str
    prompt: str
    tools: tuple[str, ...] = ("bash", "read", "write", "edit", "list")
    checks: tuple[dict[str, Any], ...] = ()
    max_turns: int = 8
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ChallengerVerdict:
    challenger: str
    passed: bool
    confidence: float = 0.0
    detail: str = ""
    evidence: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "challenger": self.challenger,
            "passed": self.passed,
            "confidence": self.confidence,
            "detail": self.detail,
            "evidence": list(self.evidence),
        }


@dataclass
class OrchestrationResult:
    goal: str
    expected_outcome: str
    success: bool
    completed: bool
    rounds: int
    selected_routes: list[RoutingDecision]
    subagent_results: list[TaskResult]
    challenger_verdicts: list[ChallengerVerdict]
    error: str = ""
    started_at: str = ""
    finished_at: str = ""
    duration_seconds: float = 0.0
    context: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "goal": self.goal,
            "expected_outcome": self.expected_outcome,
            "success": self.success,
            "completed": self.completed,
            "rounds": self.rounds,
            "selected_routes": [route.to_dict() for route in self.selected_routes],
            "subagent_results": [result.to_dict() for result in self.subagent_results],
            "challenger_verdicts": [verdict.to_dict() for verdict in self.challenger_verdicts],
            "error": self.error,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "duration_seconds": self.duration_seconds,
            "context": self.context,
        }


class SubagentRunner(Protocol):
    def __call__(
        self,
        spec: SubagentSpec,
        prompt: str,
        context: dict[str, Any],
    ) -> TaskResult: ...


class Challenger(Protocol):
    def judge(
        self,
        goal: str,
        expected_outcome: str,
        result: TaskResult,
        context: dict[str, Any],
    ) -> ChallengerVerdict: ...


@dataclass(frozen=True)
class OutcomeChallenger:
    name: str = "outcome"
    require_checks: bool = True

    def judge(
        self,
        goal: str,
        expected_outcome: str,
        result: TaskResult,
        context: dict[str, Any],
    ) -> ChallengerVerdict:
        checks_passed = (
            result.checks_total > 0
            and result.checks_passed == result.checks_total
        ) if self.require_checks else result.checks_passed == result.checks_total
        passed = result.success and result.completed and checks_passed and not result.error
        evidence = (
            f"result.success={result.success}",
            f"result.completed={result.completed}",
            f"checks={result.checks_passed}/{result.checks_total}",
            f"error={result.error or 'none'}",
        )
        return ChallengerVerdict(
            challenger=self.name,
            passed=passed,
            confidence=1.0 if passed else 0.0,
            detail="expected outcome verified" if passed else "expected outcome not verified",
            evidence=evidence,
        )


class OrchestrationHarness:
    def __init__(
        self,
        router: VectorRouter,
        runner: SubagentRunner,
        challengers: Iterable[Challenger] = (),
        *,
        max_rounds: int = 3,
        planner: SubagentRunner | None = None,
        executor_max_turns: int = 8,
    ) -> None:
        if max_rounds < 1:
            raise ValueError("max_rounds must be at least 1")
        if executor_max_turns < 1:
            raise ValueError("executor_max_turns must be at least 1")
        self.router = router
        self.runner = runner
        self.challengers = tuple(challengers) or (OutcomeChallenger(),)
        self.max_rounds = max_rounds
        self.planner = planner
        self.executor_max_turns = executor_max_turns

    @staticmethod
    def _plan_text(result: TaskResult) -> str:
        if result.steps:
            text = result.steps[-1].assistant.strip()
            if text:
                return text
        for message in reversed(result.transcript):
            if message.get("role") == "assistant" and message.get("content"):
                return str(message["content"]).strip()
        return result.error.strip() or "No plan returned"

    def _prompt(self, goal: str, context: dict[str, Any]) -> str:
        parts = [goal]
        plan = context.get("plan")
        if isinstance(plan, dict) and plan.get("text"):
            parts.append(f"Plan:\n{plan['text']}")
        attempts = context.get("attempts", [])
        if attempts:
            history = []
            for attempt in attempts[-3:]:
                result = attempt.get("result", {})
                verdicts = attempt.get("verdicts", [])
                verdict_text = ", ".join(
                    f"{verdict.get('challenger', 'challenger')}={verdict.get('passed', False)}"
                    for verdict in verdicts
                    if isinstance(verdict, dict)
                ) or "none"
                history.append(
                    "Attempt "
                    f"{attempt.get('round', '?')}: candidate={attempt.get('candidate', '?')}; "
                    f"success={result.get('success', False)}; "
                    f"completed={result.get('completed', False)}; "
                    f"checks={result.get('checks_passed', 0)}/{result.get('checks_total', 0)}; "
                    f"error={result.get('error', 'none')}; verdicts={verdict_text}"
                )
            parts.append("Previous attempts:\n" + "\n".join(history))
        return "\n\n".join(parts)

    def _run_planner(
        self,
        selected_name: str,
        goal: str,
        expected_outcome: str,
        checks: list[dict[str, Any]],
        context: dict[str, Any],
    ) -> TaskResult | None:
        if self.planner is None:
            return None
        spec = SubagentSpec(
            name=f"{selected_name}-planner",
            role="planner",
            adapter=selected_name,
            prompt=goal,
            tools=(),
            max_turns=2,
        )
        prompt = (
            f"Plan how to achieve this goal: {goal}\n\n"
            f"Expected outcome: {expected_outcome}\n\n"
            f"Verification checks: {json.dumps(checks, sort_keys=True)}"
        )
        return self.planner(spec, prompt, context)

    def run(
        self,
        goal: str,
        expected_outcome: str,
        *,
        checks: Iterable[dict[str, Any]] = (),
        context: dict[str, Any] | None = None,
        required_skills: Iterable[str] = (),
    ) -> OrchestrationResult:
        if not goal.strip():
            raise ValueError("goal is required")
        if not expected_outcome.strip():
            raise ValueError("expected_outcome is required")
        started = datetime.now(timezone.utc)
        working_context = dict(context or {})
        attempts = working_context.setdefault("attempts", [])
        if not isinstance(attempts, list):
            attempts = []
            working_context["attempts"] = attempts
        working_context.setdefault("expected_outcome", expected_outcome)
        check_list = list(checks)
        skill_list = tuple(required_skills)
        working_context["checks"] = check_list
        selected_routes: list[RoutingDecision] = []
        subagent_results: list[TaskResult] = []
        final_verdicts: list[ChallengerVerdict] = []
        error = ""
        completed = False
        for round_number in range(1, self.max_rounds + 1):
            prompt = self._prompt(goal, working_context)
            decision = self.router.route(prompt, required_skills=skill_list)
            selected_routes.append(decision)
            selected = decision.selected
            if selected is None:
                error = "no routing candidate matched the goal"
                break
            planner_result = self._run_planner(
                selected.name,
                goal,
                expected_outcome,
                check_list,
                working_context,
            )
            if planner_result is not None:
                subagent_results.append(planner_result)
                plan_text = self._plan_text(planner_result)
                working_context["plan"] = {
                    "success": planner_result.success,
                    "completed": planner_result.completed,
                    "error": planner_result.error,
                    "text": plan_text,
                }
                if (
                    not planner_result.success
                    or not planner_result.completed
                    or planner_result.error
                ):
                    error = "planner did not produce a valid plan"
                    break
            executor_prompt = self._prompt(goal, working_context)
            spec = SubagentSpec(
                name=f"{selected.name}-executor",
                role=selected.role or "executor",
                adapter=selected.name,
                prompt=executor_prompt,
                tools=selected.tools,
                checks=tuple(check_list),
                max_turns=self.executor_max_turns,
                metadata=dict(selected.metadata),
            )
            attempt_started = datetime.now(timezone.utc)
            try:
                result = self.runner(spec, executor_prompt, working_context)
            except Exception as exc:
                finished = datetime.now(timezone.utc)
                result = TaskResult(
                    task_id=spec.name,
                    model=selected.name,
                    runner="orchestration",
                    prompt=executor_prompt,
                    success=False,
                    completed=False,
                    error=f"{type(exc).__name__}: {exc}",
                    started_at=attempt_started.isoformat(),
                    finished_at=finished.isoformat(),
                    duration_seconds=(finished - attempt_started).total_seconds(),
                    checks=check_list,
                )
            subagent_results.append(result)
            attempt_record = {
                "round": round_number,
                "candidate": selected.name,
                "result": result.to_dict(),
                "verdicts": [],
            }
            attempts.append(attempt_record)
            verdicts = [
                challenger.judge(goal, expected_outcome, result, working_context)
                for challenger in self.challengers
            ]
            attempt_record["verdicts"] = [verdict.to_dict() for verdict in verdicts]
            final_verdicts = verdicts
            if all(verdict.passed for verdict in verdicts):
                completed = True
                break
            error = "challenger consensus not reached"
        finished = datetime.now(timezone.utc)
        success = completed and bool(final_verdicts) and all(
            verdict.passed for verdict in final_verdicts
        )
        return OrchestrationResult(
            goal=goal,
            expected_outcome=expected_outcome,
            success=success,
            completed=completed,
            rounds=len(selected_routes),
            selected_routes=selected_routes,
            subagent_results=subagent_results,
            challenger_verdicts=final_verdicts,
            error=error,
            started_at=started.isoformat(),
            finished_at=finished.isoformat(),
            duration_seconds=(finished - started).total_seconds(),
            context=working_context,
        )


MultiAgentOrchestrator = OrchestrationHarness


__all__ = [
    "Challenger",
    "ChallengerVerdict",
    "MultiAgentOrchestrator",
    "OrchestrationHarness",
    "OrchestrationResult",
    "OutcomeChallenger",
    "SubagentRunner",
    "SubagentSpec",
]
