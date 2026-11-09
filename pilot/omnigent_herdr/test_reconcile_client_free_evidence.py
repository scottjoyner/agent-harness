import json
import unittest
from pathlib import Path

from reconcile_client_free_evidence import reconcile

REGISTRY = json.loads((Path(__file__).parent/"free_api_candidates.json").read_text())


def observed():
    return {
        "source": "local_opencode_legacy_session_table",
        "decision": "HOLD",
        "independently_verified_herdr_usage": False,
        "independently_verified_provider_billing": False,
        "herdr_marker_session_count": 0, "omnigent_marker_session_count": 0,
        "group_inventory_truncated": False,
        "auth_presence": {"auth_source_inspected": True,
            "credential_entry_present": {"openrouter": True, "google": True, "opencode": False}},
        "model_groups": [
            {"provider_id": "openrouter", "model_id": "thinkingmachines/inkling:free", "session_count": 20},
            {"provider_id": "openrouter", "model_id": "liquid/lfm-3-1.7b:free", "session_count": 2},
            {"provider_id": "opencode", "model_id": "big-pickle", "session_count": 7},
        ],
    }


class ReconcileTests(unittest.TestCase):
    def test_routing_is_never_admitted_from_local_history(self):
        out = reconcile(REGISTRY, observed())
        self.assertEqual(out["quota_group_count"], 11)
        self.assertEqual(out["provider_requests_sent"], 0)
        self.assertFalse(out["agent_dispatch_authorized"])
        self.assertTrue(all(x["decision"] == "HOLD" for x in out["candidate_quota_groups"]))

    def test_exact_openrouter_model_but_not_herdr(self):
        out = reconcile(REGISTRY, observed())
        pool = next(x for x in out["candidate_quota_groups"] if x["product"] == "openrouter")
        self.assertTrue(pool["credential_entry_present"])
        self.assertEqual(pool["related_client_sessions"], 22)
        self.assertEqual(pool["exact_product_model_sessions"], 2)
        self.assertFalse(pool["herdr_usage_verified"])

    def test_console_zen_cannot_be_conflated(self):
        out = reconcile(REGISTRY, observed())
        for product in ("opencode-zen", "opencode-console"):
            row = next(x for x in out["candidate_quota_groups"] if x["product"] == product)
            self.assertIsNone(row["exact_product_model_sessions"])
            self.assertEqual(row["related_client_sessions"], 7)
            self.assertIn("unresolved", row["observation_scope"])

    def test_google_credentials_are_not_usage(self):
        out = reconcile(REGISTRY, observed())
        row = next(x for x in out["candidate_quota_groups"] if x["product"] == "gemini-direct")
        self.assertTrue(row["credential_entry_present"])
        self.assertIsNone(row["related_client_sessions"])
        self.assertFalse(row["account_free_entitlement_verified"])

    def test_attempted_promotion_is_rejected(self):
        o = observed()
        o["independently_verified_herdr_usage"] = True
        with self.assertRaises(ValueError):
            reconcile(REGISTRY, o)

    def test_truncated_or_unknown_inventory_rejected(self):
        o = observed()
        o["group_inventory_truncated"] = True
        with self.assertRaises(ValueError):
            reconcile(REGISTRY, o)
        o = observed()
        del o["group_inventory_truncated"]
        with self.assertRaises(ValueError):
            reconcile(REGISTRY, o)

    def test_malformed_count_rejected(self):
        o = observed()
        o["model_groups"][0]["session_count"] = "20"
        with self.assertRaises(ValueError):
            reconcile(REGISTRY, o)


if __name__ == "__main__":
    unittest.main()
