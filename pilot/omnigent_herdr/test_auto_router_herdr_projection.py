#!/usr/bin/env python3
"""Synthetic event-contract tests; absolutely no network or agent calls."""
from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from auto_router_herdr_projection import project

ROOT = Path(__file__).parent
REGISTRY = json.loads((ROOT / "free_api_candidates.json").read_text(encoding="utf-8"))


def valid_event():
    return {"event_type": "router.execution_stage.completed", "payload": {
        "agent": "herdr", "agent_run_id": "herdr-run-1", "request_id": "r-1",
        "correlation_id": "c-1", "provider_id": "cohere-direct",
        "provider_model": "north-mini-code-1.0", "stage": "final",
        "status": "completed", "status_code": 200,
        "token_usage_source": "provider_reported", "input_tokens": 10,
        "output_tokens": 4, "total_tokens": 14}}


class RouterProjectionTests(unittest.TestCase):
    def test_good_local_event_stays_untrusted(self):
        out = project(REGISTRY, [valid_event()])
        self.assertEqual(out["accepted_local_event_claims"], 1)
        self.assertEqual(out["decision"], "HOLD")
        self.assertFalse(out["independent_source_custody_verified"])
        self.assertFalse(out["provider_billing_verified_zero"])
        self.assertFalse(out["account_free_entitlement_verified"])

    def test_no_events_means_not_observed_not_no_real_usage(self):
        out = project(REGISTRY, [])
        self.assertEqual(out["accepted_local_event_claims"], 0)
        self.assertFalse(out["herdr_agent_process_witnessed"])

    def test_reject_false_positives(self):
        mutations = (
            ("event_type", "router.execution_stage.failed"),
            ("agent", "auto-router"),
            ("provider_model", "cohere/north-mini-code:free"),
            ("provider_id", "9router"),
            ("status_code", 403),
            ("status_code", None),
            ("status_code", True),
            ("stage", "initial"),
            ("token_usage_source", "quota_estimate"),
            ("output_tokens", 0),
            ("output_tokens", -1),
            ("output_tokens", True),
            ("total_tokens", 2),
            ("agent_run_id", None),
            ("correlation_id", ""),
            ("request_id", ""),
        )
        for key, value in mutations:
            ev = valid_event()
            if key == "event_type":
                ev[key] = value
            else:
                ev["payload"][key] = value
            with self.subTest(key=key, value=value):
                self.assertEqual(project(REGISTRY, [ev])["accepted_local_event_claims"], 0)

    def test_duplicate_event_does_not_inflate_usage(self):
        ev = valid_event()
        out = project(REGISTRY, [ev, copy.deepcopy(ev)])
        self.assertEqual(out["accepted_local_event_claims"], 1)
        self.assertEqual(out["rejection_counts"]["duplicate"], 1)

    def test_console_event_cannot_transfer_free_entitlement(self):
        ev = valid_event()
        ev["payload"]["provider_id"] = "opencode-console"
        ev["payload"]["provider_model"] = "glm-5.3-flash-free"
        out = project(REGISTRY, [ev])
        self.assertEqual(out["accepted_local_event_claims"], 0)
        self.assertEqual(out["rejection_counts"]["exact_model"], 1)

    def test_zen_console_are_never_interchangeable(self):
        ev = valid_event()
        ev["payload"]["provider_id"] = "opencode-zen"
        ev["payload"]["provider_model"] = "deepseek-v4.1-flash-free"
        self.assertEqual(project(REGISTRY, [ev])["accepted_local_event_claims"], 0)

    def test_different_models_do_not_share_observation(self):
        one = valid_event()
        two = valid_event()
        two["payload"]["provider_id"] = "openrouter"
        two["payload"]["provider_model"] = "liquid/lfm-3-1.7b:free"
        two["payload"]["request_id"] = "r-2"
        out = project(REGISTRY, [one, two])
        self.assertEqual(out["accepted_local_event_claims"], 2)
        self.assertEqual(len([r for r in out["reported_by_exact_model"] if r["local_reported_completions"]]), 2)

    def test_malformed_event_fields_are_rejected(self):
        for field, malformed in (
            ("agent", []),
            ("provider_id", ["cohere-direct"]),
            ("provider_model", {"id": "north-mini-code-1.0"}),
            ("agent", {"agent": "herdr"}),
        ):
            item = valid_event()
            item["payload"][field] = malformed
            with self.subTest(field=field):
                out = project(REGISTRY, [item])
                self.assertEqual(out["accepted_local_event_claims"], 0)
                self.assertEqual(out["rejected_event_claims"], 1)


if __name__ == "__main__":
    unittest.main()
