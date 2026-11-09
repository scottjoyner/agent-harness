import copy
import json
import unittest
from pathlib import Path
from free_egress_shadow import decide, DENIED, pending_canary_matrix

REGISTRY = json.loads((Path(__file__).parent/"free_api_candidates.json").read_text())
UID = 4242


def query(product="cohere-direct", model="north-mini-code-1.0", op="candidate"):
    return {"schema": 1, "op": op, "product": product, "model_id": model}


class ShadowAdmissionTests(unittest.TestCase):
    def decide(self, request, peer=UID):
        return decide(request, REGISTRY, peer_uid=peer, expected_uid=UID)

    def test_exact_direct_candidate_has_no_dispatch(self):
        r=self.decide(query())
        self.assertEqual(r["status"], "candidate_hold")
        self.assertEqual(r["quota_pool"], "cohere-direct-trial")
        self.assertFalse(r["model_egress_authorized"])
        self.assertFalse(r["agent_dispatch_authorized"])
        self.assertFalse(r["account_entitlement_verified"])
        self.assertFalse(r["free_billing_verified"])

    def test_console_is_client_restricted(self):
        r=self.decide(query("opencode-console", "glm-5.3-flash-free"))
        self.assertEqual(r["status"], "candidate_hold")
        self.assertEqual(r["client"], "opencode")
        self.assertFalse(r["model_egress_authorized"])

    def test_separate_zen_pool(self):
        r=self.decide(query("opencode-zen", "big-pickle"))
        self.assertEqual(r["quota_pool"], "opencode-zen")

    def test_disallowed_operations_and_aliases(self):
        for req in (query(op="dispatch"), query(op="completions"),
                    query("openrouter","openrouter/free"),
                    query("9router","proxy/alias"),
                    query("omniroute","fallback"),
                    query("xai-direct","grok"),
                    query("opencode-zen","glm-5.3-flash-free"),
                    {"schema":1,"op":"candidate","product":"cohere-direct","model_id":"north-mini-code-1.0","approved":True},
                    {"schema":True,"op":"candidate","product":"cohere-direct","model_id":"north-mini-code-1.0"},
                    {"schema":1,"op":"candidate","product":["cohere-direct"],"model_id":"north-mini-code-1.0"},
                    {"schema":1,"op":"candidate","product":"cohere-direct","model_id":{}},
                    {"schema":1,"op":"candidate","product":"cohere-direct","model_id":"north-mini-code-1.0","prompt":"secret"}):
            with self.subTest(req=req):
                self.assertEqual(self.decide(req), DENIED)

    def test_exact_canary_matrix_covers_all_seven_groups_without_calls(self):
        matrix = pending_canary_matrix(REGISTRY)
        self.assertEqual(matrix["candidate_quota_group_count"], 10)
        self.assertEqual(matrix["model_requests_sent"], 0)
        self.assertFalse(matrix["agent_dispatch_authorized"])
        self.assertEqual(len({x["quota_pool"] for x in matrix["canaries"]}), 10)
        self.assertTrue(all(x["decision"] == "HOLD" for x in matrix["canaries"]))
        self.assertEqual(len([x for x in matrix["canaries"]
                              if x["product"] == "openrouter"]), 1)

    def test_every_supported_model_is_candidate_only(self):
        for row in REGISTRY["candidates"]:
            if row["kind"] in {"direct", "client_restricted"}:
                with self.subTest(row=row["product"]):
                    out = self.decide(query(row["product"], row["model_id"]))
                    self.assertEqual(out["status"], "candidate_hold")
                    self.assertFalse(out["model_egress_authorized"])
            else:
                with self.subTest(row=row["product"]):
                    out = self.decide(query(row["product"], row["model_id"]))
                    self.assertEqual(out, DENIED)

    def test_wrong_peer_uid_denied(self):
        self.assertEqual(self.decide(query(), peer=UID+1), DENIED)

    def test_missing_or_invalid_policy_refuses(self):
        other=copy.deepcopy(REGISTRY)
        other["allow_auto_topup"]=True
        with self.assertRaises(ValueError):
            decide(query(), other, peer_uid=UID, expected_uid=UID)


if __name__ == "__main__":
    unittest.main()
