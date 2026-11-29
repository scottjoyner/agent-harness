"""Hermetic stdlib tests for the pure taxonomy helpers and their fail-closed boundary.

No network, no endpoints, no fleet, no runtime behavior changes: these exercise
only the deterministic, side-effect-free helpers in ``realtask.taxonomy``.
"""
import unittest

from realtask.taxonomy import (
    OUTCOME_PRECEDENCE,
    Outcome,
    explain,
    first_matching,
    is_failure,
)


class FirstMatchingBoundaryTests(unittest.TestCase):
    def test_empty_observation_fails_open_only_as_documented(self):
        # Documented contract: empty input reduces to SUCCESS; callers that must
        # fail closed are responsible for checking emptiness first. Pin it so a
        # future change to this boundary is visible rather than silent.
        self.assertIs(first_matching([]), Outcome.SUCCESS)

    def test_success_alone_is_success(self):
        self.assertIs(first_matching([Outcome.SUCCESS]), Outcome.SUCCESS)
        self.assertIs(first_matching(["SUCCESS"]), Outcome.SUCCESS)

    def test_a_concrete_failure_is_not_masked_by_success(self):
        self.assertIs(
            first_matching([Outcome.SUCCESS, Outcome.TARGETED_TEST_FAILURE]),
            Outcome.TARGETED_TEST_FAILURE,
        )
        self.assertIs(
            first_matching([Outcome.REVIEW_REJECTED, Outcome.SUCCESS]),
            Outcome.REVIEW_REJECTED,
        )

    def test_result_is_the_highest_precedence_observed(self):
        for idx, expected in enumerate(OUTCOME_PRECEDENCE):
            observed = list(OUTCOME_PRECEDENCE[idx:])
            # reverse order to prove selection is by precedence, not position
            observed.reverse()
            self.assertIs(first_matching(observed), expected)

    def test_accepts_mixed_string_and_enum_inputs(self):
        self.assertIs(first_matching(["TIMEOUT", Outcome.SOURCE_MISMATCH]), Outcome.SOURCE_MISMATCH)
        self.assertIs(first_matching(["SUCCESS", "INVALID_PATCH"]), Outcome.INVALID_PATCH)


class MalformedInputFailClosedTests(unittest.TestCase):
    def test_unknown_outcome_strings_raise_instead_of_silently_grading(self):
        # Every helper coerces its input through Outcome(...). An unrecognised
        # string must raise ValueError rather than being dropped or downgraded to
        # SUCCESS, so a malformed label can never masquerade as a clean result.
        for helper in (first_matching, explain, is_failure):
            with self.assertRaises(ValueError):
                helper("NOT_AN_OUTCOME")
        # Even alongside a valid, higher-precedence outcome the unknown label is
        # still rejected: fail-closed is not "skip the bad entry and continue".
        with self.assertRaises(ValueError):
            first_matching([Outcome.TIMEOUT, "NOT_AN_OUTCOME"])


class PureHelperTests(unittest.TestCase):
    def test_is_failure(self):
        self.assertFalse(is_failure(Outcome.SUCCESS))
        self.assertFalse(is_failure("SUCCESS"))
        self.assertTrue(is_failure(Outcome.REVIEW_REJECTED))
        self.assertTrue(is_failure("SOURCE_MISMATCH"))

    def test_every_outcome_has_a_nonempty_explanation(self):
        for outcome in Outcome:
            self.assertTrue(explain(outcome).strip(), outcome.value)


if __name__ == "__main__":
    unittest.main()
