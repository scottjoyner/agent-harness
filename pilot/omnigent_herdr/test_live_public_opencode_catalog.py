"""Offline public catalog contract tests, never a provider API request."""
import json
import unittest
from pathlib import Path

from live_public_opencode_catalog import model_ids, exact_id_witness, public_probe, URL

REGISTRY = json.loads((Path(__file__).parent/"free_api_candidates.json").read_text())


class PublicConsoleModelsTests(unittest.TestCase):
    def test_four_exact_console_models(self):
        ids = model_ids(REGISTRY)
        self.assertEqual(len(ids), 4)
        self.assertIn("glm-5.3-flash-free", ids)
        self.assertIn("mimo-v2.6-flash-free", ids)
        self.assertIn("longcat-2.5-free", ids)

    def test_missing_and_duplicate_ids_are_not_admitted(self):
        ids = model_ids(REGISTRY)
        baseline = [{"id": item} for item in ids]
        for rows in ([], baseline[:-1], baseline + [baseline[0]], [{"id": 1}]):
            with self.subTest(rows=rows):
                report = exact_id_witness(REGISTRY, {"data": rows})
                self.assertFalse(report["all_exact_ids_present"])
                self.assertEqual(report["decision"], "HOLD")
                self.assertFalse(report["agent_dispatch_authorized"])

    def test_positive_catalog_does_not_mean_account(self):
        rows = [{"id": x} for x in model_ids(REGISTRY)]
        report = exact_id_witness(REGISTRY, {"data": rows})
        self.assertTrue(report["all_exact_ids_present"])
        self.assertFalse(any(r["authenticated_account_eligibility_verified"] for r in report["models"]))
        self.assertEqual(report["provider_inference_requests"], 0)

    def test_public_request_never_uses_credentials_or_prompts(self):
        ids = model_ids(REGISTRY)
        class FakeResponse:
            status = 200
            url = URL
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self, size): return json.dumps({"data": [{"id": x} for x in ids]}).encode()
        class FakeOpener:
            def open(self, request, timeout):
                self_check = request
                assert request.full_url == URL
                assert request.get_method() == "GET"
                assert "Authorization" not in request.headers
                assert timeout <= 8
                return FakeResponse()
        report = public_probe(REGISTRY, opener=FakeOpener())
        self.assertTrue(report["all_exact_ids_present"])
        self.assertEqual(report["http_get_count"], 1)
        self.assertFalse(report["credential_used"])
        self.assertEqual(report["decision"], "HOLD")


if __name__ == "__main__":
    unittest.main()
