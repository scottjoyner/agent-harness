import unittest

from agent_harness.routing import (
    CandidateProfile,
    VectorRouter,
    cosine_similarity,
    extract_skills,
    vectorize_skills,
)


class RoutingTests(unittest.TestCase):
    def test_skill_extraction_and_vector_order(self) -> None:
        skills = extract_skills("Analyze JSON safely and run a safe bash command")

        self.assertIn("reasoning", skills)
        self.assertIn("structured_output", skills)
        self.assertIn("safety", skills)
        self.assertIn("terminal", skills)
        self.assertEqual(
            vectorize_skills(("terminal", "coding")),
            (0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0),
        )

    def test_cosine_similarity(self) -> None:
        self.assertEqual(cosine_similarity((1.0, 0.0), (2.0, 0.0)), 1.0)
        self.assertEqual(cosine_similarity((1.0, 0.0), (0.0, 1.0)), 0.0)
        with self.assertRaisesRegex(ValueError, "same dimension"):
            cosine_similarity((1.0,), (1.0, 0.0))

    def test_fallback_and_required_skills(self) -> None:
        candidates = (
            CandidateProfile("writer", skills=("coding",), tools=("write",)),
            CandidateProfile("executor", skills=("terminal",), tools=("bash",)),
            CandidateProfile("fallback", skills=(), tools=()),
        )
        router = VectorRouter(candidates, fallback="fallback")

        fallback = router.route("an unrelated prompt")
        required = router.route("run a shell command", required_skills=("coding",))

        self.assertEqual(fallback.selected, candidates[2])
        self.assertEqual(required.selected, candidates[0])
        self.assertEqual(required.required_skills, ("coding",))
        self.assertEqual(required.selected.tools, ("write",))

    def test_allow_unmatched(self) -> None:
        router = VectorRouter((CandidateProfile("only"),), allow_unmatched=True)

        self.assertIsNone(router.route("unrelated").selected)

    def test_fallback_name_must_exist(self) -> None:
        with self.assertRaisesRegex(ValueError, "unknown fallback candidate"):
            VectorRouter((CandidateProfile("only"),), fallback="missing")

    def test_top_k_must_be_positive(self) -> None:
        router = VectorRouter((CandidateProfile("only"),))

        with self.assertRaisesRegex(ValueError, "top_k"):
            router.route("task", top_k=0)


if __name__ == "__main__":
    unittest.main()
