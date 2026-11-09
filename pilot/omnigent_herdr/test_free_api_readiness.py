#!/usr/bin/env python3
"""Synthetic-only tests; never call network or providers."""
import copy
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
from free_api_readiness import validate_registry, report

REGISTRY = json.loads((HERE / "free_api_candidates.json").read_text(encoding="utf-8"))


class FreeAPIReadinessTests(unittest.TestCase):
    def test_baseline_never_admits(self):
        out = report(REGISTRY)
        self.assertEqual(out["decision"], "HOLD")
        self.assertFalse(out["agent_dispatch_authorized"])
        self.assertFalse(out["independent_inference_verified"])
        self.assertEqual(out["provider_requests_sent"], 0)
        self.assertEqual(out["public_free_candidate_quota_group_count"], 10)
        self.assertEqual(len(out["published_zero_text_rate_groups"]), 5)
        self.assertEqual(out["free_account_plan_groups"], ["groq-free-plan"])
        self.assertEqual(out["daily_free_allowance_groups"], ["cloudflare-workers-ai-neurons"])
        self.assertEqual(out["development_trial_endpoint_groups"], ["nvidia-build-trial"])
        self.assertEqual(out["anonymous_public_test_groups"], ["ovh-anonymous-2rpm"])
        self.assertEqual(out["community_volunteer_groups"], ["aihorde-community-volunteer"])
        self.assertEqual(out["anonymous_dynamic_catalog_groups"], ["blockrun-free-ip"])
        self.assertNotIn("nvidia-build-trial", out["public_free_candidate_quota_groups"])
        self.assertEqual(out["account_entitlement_proven_free_groups"], [])
        self.assertEqual(out["independently_confirmed_herdr_active_groups"], [])
        self.assertEqual(out["unverified_products"], ["xai-direct"])
        self.assertEqual(set(out["aggregator_only_products"]), {"9router", "omniroute", "kilo"})
        self.assertTrue(all(c["decision"] == "HOLD" for c in out["candidates"]))

    def test_console_and_zen_are_distinct(self):
        rows = validate_registry(REGISTRY)
        self.assertNotEqual(
            next(r["quota_pool"] for r in rows if r["product"] == "opencode-console"),
            next(r["quota_pool"] for r in rows if r["product"] == "opencode-zen")
        )

    def test_openrouter_models_share_physical_quota(self):
        out = report(REGISTRY)
        rows = [x for x in out["candidates"] if x["product"] == "openrouter"]
        self.assertGreaterEqual(len(rows), 2)
        self.assertEqual(len(set(x["quota_pool"] for x in rows)), 1)

    def test_aggregators_never_claim_independent_free_capacity(self):
        rows = validate_registry(REGISTRY)
        self.assertTrue(all(not r["public_free_text"] for r in rows if r["kind"] == "aggregator"))

    def test_rate_card_wrong_domain_rejected(self):
        damaged = copy.deepcopy(REGISTRY)
        damaged["candidates"][0]["primary_urls"] = ["https://wrong.example.com/free"]
        with self.assertRaises(ValueError):
            validate_registry(damaged)

    def test_cloudflare_daily_allowance_is_not_zero_price(self):
        rows = validate_registry(REGISTRY)
        cf = next(x for x in rows if x["product"] == "cloudflare-workers-ai")
        self.assertEqual(cf["free_mechanism"], "daily_free_allowance")
        self.assertFalse(cf["public_free_text"])
        self.assertTrue(cf["free_allowance"])
        out = report(REGISTRY)
        self.assertNotIn(cf["quota_pool"], out["published_zero_text_rate_groups"])

    def test_false_zero_price_mechanism_rejected(self):
        damaged = copy.deepcopy(REGISTRY)
        cf = next(x for x in damaged["candidates"] if x["product"] == "cloudflare-workers-ai")
        cf["public_free_text"] = True
        with self.assertRaises(ValueError):
            validate_registry(damaged)

    def test_blockrun_dynamic_catalog_is_not_permanent_zero_price(self):
        row=next(r for r in validate_registry(REGISTRY) if r["product"]=="blockrun-anonymous")
        self.assertEqual(row["model_id"],"poolside/laguna-xs-2.1")
        self.assertEqual(row["free_mechanism"],"anonymous_dynamic_catalog_free")
        self.assertFalse(row["public_free_text"])
        self.assertEqual(row["quota_pool"],"blockrun-free-ip")
        out=report(REGISTRY)
        self.assertIn("blockrun-free-ip",out["anonymous_dynamic_catalog_groups"])
        self.assertNotIn("blockrun-free-ip",out["published_zero_text_rate_groups"])

    def test_anonymous_and_volunteer_are_not_zero_token_price(self):
        rows = validate_registry(REGISTRY)
        ovh = next(r for r in rows if r["product"] == "ovh-anonymous")
        horde = next(r for r in rows if r["product"] == "aihorde-community")
        self.assertEqual(ovh["free_mechanism"], "anonymous_public_access")
        self.assertEqual(horde["free_mechanism"], "community_volunteer_free")
        self.assertFalse(ovh["public_free_text"])
        self.assertFalse(horde["public_free_text"])
        self.assertEqual(ovh["model_id"], "Mistral-Small-3.2-24B-Instruct-2506")
        self.assertEqual(horde["model_id"], "koboldcpp/Llama-3.2-1B-Instruct")

    def test_nvidia_trial_is_not_permanent_zero_price(self):
        row = next(x for x in validate_registry(REGISTRY) if x["product"] == "nvidia-build")
        self.assertEqual(row["model_id"], "z-ai/glm-5.3-flash")
        self.assertEqual(row["free_mechanism"], "dev_trial_free_endpoint")
        self.assertFalse(row["public_free_text"])
        self.assertTrue(row["free_allowance"])

    def test_console_extra_models_share_quota_pool(self):
        rows = [r for r in validate_registry(REGISTRY) if r["product"] == "opencode-console"]
        self.assertGreaterEqual(len(rows), 4)
        self.assertEqual({r["quota_pool"] for r in rows}, {"opencode-console"})

    def test_groq_free_plan_is_not_published_zero_model_price(self):
        row = next(x for x in validate_registry(REGISTRY) if x["product"] == "groq-direct")
        self.assertEqual(row["free_mechanism"], "account_free_plan")
        self.assertFalse(row["public_free_text"])

    def test_invalid_paid_fallback_rejected(self):
        damaged = copy.deepcopy(REGISTRY)
        damaged["allow_paid_fallback"] = True
        with self.assertRaises(ValueError):
            validate_registry(damaged)

    def test_console_free_external_api_rejected(self):
        damaged = copy.deepcopy(REGISTRY)
        row = next(r for r in damaged["candidates"] if r["product"] == "opencode-console")
        row["kind"] = "direct"
        row["client"] = "api"
        with self.assertRaises(ValueError):
            validate_registry(damaged)

    def test_dynamic_alias_rejected(self):
        damaged = copy.deepcopy(REGISTRY)
        row = next(r for r in damaged["candidates"] if r["product"] == "openrouter")
        row["model_id"] = "openrouter/free"
        with self.assertRaises(ValueError):
            validate_registry(damaged)

    def test_repeated_products_are_not_duplicate_exact_ids(self):
        damaged = copy.deepcopy(REGISTRY)
        damaged["candidates"].append(copy.deepcopy(damaged["candidates"][0]))
        with self.assertRaises(ValueError):
            validate_registry(damaged)

    def test_spoofed_usage_claims_do_not_raise_admission(self):
        out = report(REGISTRY, [
            {"product": "cohere-direct", "model_id": "north-mini-code-1.0", "status": "succeeded",
             "provider_witness": "UNTRUSTED_STRING", "charged_usd": 0},
            {"product": "openrouter", "model_id": "openrouter/free", "status": "succeeded"},
        ])
        model = next(x for x in out["candidates"] if x["product"] == "cohere-direct")
        self.assertEqual(model["claimed_successes"], 1)
        self.assertFalse(model["independent_inference_verified"])
        self.assertFalse(model["account_free_entitlement_verified"])
        self.assertEqual(out["rejected_claims"], 1)
        self.assertEqual(out["verified_free_account_quota_pools"], 0)

    def test_aggregator_success_cannot_count_as_api_capacity(self):
        out = report(REGISTRY, [{"product": "kilo", "model_id": "kilo/kilo-auto/free",
                                 "status": "succeeded", "charged_usd": 0}])
        self.assertEqual(out["rejected_claims"], 1)
        self.assertEqual(out["candidates"][-1]["claimed_successes"], 0)

    def test_console_requires_client_identity_for_claim(self):
        out = report(REGISTRY, [{"product": "opencode-console", "model_id": "deepseek-v4.1-flash-free",
                                 "client": "external-harness", "status": "succeeded"}])
        self.assertEqual(out["rejected_claims"], 1)

    def test_positive_charge_claim_never_admits(self):
        out = report(REGISTRY, [{"product": "cohere-direct", "model_id": "north-mini-code-1.0",
                                 "status": "succeeded", "charged_usd": 1}])
        self.assertEqual(out["positive_charge_claims_need_independent_review"], 1)
        self.assertEqual(out["decision"], "HOLD")

    def test_missing_fresh_rate_rejected(self):
        damaged = copy.deepcopy(REGISTRY)
        damaged["candidates"][0]["public_free_text"] = False
        with self.assertRaises(ValueError):
            validate_registry(damaged)

    def test_jsonl_duplicate_fields_and_nan_are_rejected(self):
        import tempfile
        from free_api_readiness import load_claims
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "untrusted.jsonl"
            for line in ('{"product":"cohere-direct","product":"openrouter"}',
                         '{"status":NaN}'):
                path.write_text(line + "\n", encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_claims([path])

    def test_malformed_claim_identity_does_not_crash(self):
        from free_api_readiness import report
        malformed = [
            {"product": ["cohere-direct"], "model_id": "north-mini-code-1.0", "status": "succeeded"},
            {"product": "cohere-direct", "model_id": {}, "status": "succeeded"},
            {"product": "cohere-direct", "model_id": "north-mini-code-1.0", "status": []},
        ]
        out = report(REGISTRY, malformed)
        self.assertEqual(out["rejected_claims"], 3)
        self.assertFalse(out["independent_inference_verified"])


if __name__ == "__main__":
    unittest.main()
