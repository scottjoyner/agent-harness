import unittest

from agent_harness.core import TaskResult
from agent_harness.orchestration import (
    ChallengerVerdict,
    OrchestrationHarness,
    OutcomeChallenger,
)
from agent_harness.routing import CandidateProfile, VectorRouter


class SequenceRunner:
    def __init__(self, responses) -> None:
        self.responses = iter(responses)
        self.calls = []

    def __call__(self, spec, prompt, context):
        self.calls.append((spec, prompt, dict(context)))
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return response


class PassAfter:
    def __init__(self, round_number) -> None:
        self.round_number = round_number
        self.calls = []

    def judge(self, goal, expected_outcome, result, context):
        self.calls.append(result)
        passed = len(context.get("attempts", [])) >= self.round_number
        return ChallengerVerdict(
            challenger="pass-after",
            passed=passed,
            confidence=1.0 if passed else 0.0,
            detail="passed" if passed else "retry",
        )


def task_result(success=True, completed=True, passed=0, total=0, error=""):
    return TaskResult(
        task_id="task",
        model="fake",
        runner="fake",
        prompt="goal",
        success=success,
        completed=completed,
        checks_passed=passed,
        checks_total=total,
        error=error,
    )


class OrchestrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.candidates = (
            CandidateProfile("writer", skills=("coding",), tools=("write",)),
            CandidateProfile("executor", skills=("terminal",), tools=("bash",)),
        )

    def result(self, *args, **kwargs):
        return task_result(*args, **kwargs)

    def test_challenger_retries_until_consensus(self) -> None:
        runner = SequenceRunner(
            [
                self.result(success=False, completed=True, error="first failure", passed=1, total=1),
                self.result(success=True, completed=True, passed=1, total=1),
            ]
        )
        challenger = PassAfter(2)
        harness = OrchestrationHarness(
            VectorRouter(self.candidates),
            runner,
            challengers=(challenger,),
            max_rounds=2,
        )

        result = harness.run("goal", "expected", required_skills=("coding",))

        self.assertTrue(result.success)
        self.assertEqual(result.rounds, 2)
        self.assertEqual(len(runner.calls), 2)
        self.assertIn("Previous attempts", runner.calls[1][1])
        self.assertEqual(challenger.calls[-1].success, True)

    def test_planner_runs_before_each_attempt(self) -> None:
        planner = SequenceRunner(
            [self.result(success=True, completed=True, passed=1, total=1)]
        )
        runner = SequenceRunner(
            [self.result(success=True, completed=True, passed=1, total=1)]
        )
        harness = OrchestrationHarness(
            VectorRouter(self.candidates),
            runner,
            planner=planner,
        )

        result = harness.run("goal", "expected")

        self.assertEqual(len(planner.calls), 1)
        self.assertEqual(planner.calls[0][0].role, "planner")
        self.assertEqual(result.context["plan"]["success"], True)
        self.assertEqual(result.subagent_results[0].runner, "fake")

    def test_runner_exception_is_converted_to_result_and_retried(self) -> None:
        runner = SequenceRunner(
            [
                RuntimeError("runner failed"),
                self.result(success=True, completed=True, passed=1, total=1),
            ]
        )
        harness = OrchestrationHarness(
            VectorRouter(self.candidates),
            runner,
            max_rounds=2,
        )

        result = harness.run("goal", "expected")

        self.assertTrue(result.success)
        self.assertEqual(result.subagent_results[0].error, "RuntimeError: runner failed")
        self.assertEqual(result.rounds, 2)

    def test_challenger_consensus_controls_success(self) -> None:
        runner = SequenceRunner([self.result(success=True, completed=True), self.result(success=True, completed=True)])
        harness = OrchestrationHarness(
            VectorRouter(self.candidates),
            runner,
            challengers=(PassAfter(1), PassAfter(99)),
            max_rounds=2,
        )

        result = harness.run("goal", "expected")

        self.assertFalse(result.success)
        self.assertEqual(result.rounds, 2)
        self.assertEqual(result.error, "challenger consensus not reached")

    def test_outcome_challenger_requires_completion_checks_and_no_error(self) -> None:
        challenger = OutcomeChallenger()
        passed = challenger.judge(
            "goal",
            "expected",
            self.result(success=True, completed=True, passed=2, total=2),
            {},
        )
        failed = challenger.judge(
            "goal",
            "expected",
            self.result(success=True, completed=True, passed=1, total=2),
            {},
        )

        self.assertTrue(passed.passed)
        self.assertFalse(failed.passed)

    def test_empty_goal_is_rejected(self) -> None:
        harness = OrchestrationHarness(VectorRouter(self.candidates), SequenceRunner([]))

        with self.assertRaisesRegex(ValueError, "goal is required"):
            harness.run("  ", "expected")


if __name__ == "__main__":
    unittest.main()
