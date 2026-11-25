"""Local-only cross-ledger tests; no API, agent, credentials or remote machines."""
import datetime as dt
import json
from pathlib import Path
import tempfile
import unittest

import herdr_cross_consumer_audit as audit

NOW = dt.datetime(2026, 11, 9, 21, 0, tzinfo=dt.timezone.utc)
NOW_DAY = "2026-11-09"


def fixture(kind, provider="kilo", attempt="trial-a",
            timestamp="2026-11-09T20:58:00.000Z", status="success"):
    return {"kind":kind, "provider":provider, "attemptId":attempt,
            "timestamp":timestamp, "status":status,
            "prompt":"NEVER_EXPORT_PRIVATE_PROMPT", "key":"NEVER_EXPORT_KEY"}


class CrossConsumerTests(unittest.TestCase):
    def setUp(self):
        self.root=tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.path=Path(self.root.name)/"receipts.jsonl"

    def write(self, rows):
        self.path.write_text("".join(json.dumps(r)+"\n" for r in rows))
        self.path.chmod(0o600)

    def test_blockrun_separate_gateway_attempts_are_accounted(self):
        self.write([
            fixture("model-attempt-start",provider="blockrun",attempt="blockrun-a"),
            fixture("model-attempt",provider="blockrun",attempt="blockrun-a"),
        ])
        r=audit.load_router_events(self.path,now=NOW)
        self.assertEqual(r["routes"]["blockrun"]["attempts_today_utc"],1)
        self.assertEqual(r["routes"]["blockrun"]["successes_today_utc"],1)
        self.assertEqual(r["routes"]["kilo"]["attempts_today_utc"],0)

    def test_count_starts_not_just_completed_successes(self):
        self.write([
            fixture("model-attempt-start"),
            fixture("model-attempt"),
            fixture("model-attempt-start",provider="ovh",attempt="unfinished"),
            fixture("model-attempt-start",provider="horde",attempt="failed"),
            fixture("model-attempt",provider="horde",attempt="failed",status="error"),
        ])
        r=audit.load_router_events(self.path,now=NOW)
        self.assertEqual(r["routes"]["kilo"]["attempts_today_utc"],1)
        self.assertEqual(r["routes"]["kilo"]["successes_today_utc"],1)
        self.assertEqual(r["routes"]["ovh"]["unpaired_inflight_attempts"],1)
        self.assertEqual(r["routes"]["ovh"]["attempts_today_utc"],1)
        self.assertEqual(r["routes"]["horde"]["attempts_today_utc"],1)
        self.assertEqual(r["routes"]["horde"]["successes_today_utc"],0)
        self.assertEqual(r["unpaired_inflight_attempts"],1)
        self.assertNotIn("NEVER_EXPORT",json.dumps(r))

    def test_incomplete_attempt_across_midnight_is_prior_day(self):
        self.write([fixture("model-attempt-start",timestamp="2026-11-08T23:58:00.000Z"),
                    fixture("model-attempt",timestamp="2026-11-09T00:01:00.000Z")])
        r=audit.load_router_events(self.path,now=NOW)
        self.assertEqual(r["routes"]["kilo"]["attempts_today_utc"],0)
        self.assertEqual(r["routes"]["kilo"]["attempts_last_24h"],1)

    def test_unrelated_provider_never_appears_in_report(self):
        self.write([fixture("model-attempt-start",provider="unrelated")
                    ,fixture("model-attempt",provider="unrelated")])
        r=audit.load_router_events(self.path,now=NOW)
        self.assertEqual(sum(x["total_attempts_in_source"] for x in r["routes"].values()),0)

    def test_plan_missing_local_route_fails_closed(self):
        router={"source":"9router_local_receipts_model_attempt",
                "routes":{r:{"attempts_today_utc":0,"attempts_last_24h":0,
                             "successes_today_utc":0,"latest_attempt_utc":None}
                          for r in audit.ROUTES},
                "unpaired_inflight_attempts":0}
        plan={"mode":"RESEARCH_ONLY_PUBLIC_SYNTHETIC","decision":"HOLD",
              "day":NOW_DAY,"real_tasks_authorized":False,
              "paid_fallback_enabled":False,"background_dispatch_enabled":False,
              "route_states":{r:{"route":r,"utc_day":NOW_DAY,
                                 "disabled_for_real_tasks":True,
                                 "eligible_for_single_synthetic":False,"started_today":1}
                              for r in audit.ROUTES}}
        with self.assertRaises(audit.Hold):
            audit.reconcile(router,plan,now=NOW)

    def test_missing_or_duplicate_evidence_blocks(self):
        for rows in (
            [fixture("model-attempt")],
            [fixture("model-attempt-start"),fixture("model-attempt-start")],
            [fixture("model-attempt-start"),fixture("model-attempt"),fixture("model-attempt")],
            [fixture("model-attempt-start",timestamp="2026-11-10T01:58:00Z")],
            [fixture("model-attempt-start",attempt="")],
        ):
            with self.subTest(rows=rows):
                self.write(rows)
                with self.assertRaises(audit.Hold):
                    audit.load_router_events(self.path,now=NOW)

    def test_terminal_receipt_requires_preceding_start_and_valid_status(self):
        cases = (
            [fixture("model-attempt"), fixture("model-attempt-start")],
            [fixture("model-attempt-start", timestamp="2026-11-09T20:59:00Z"),
             fixture("model-attempt", timestamp="2026-11-09T20:58:00Z")],
            [fixture("model-attempt-start"), fixture("model-attempt", status="pending")],
            [fixture("model-attempt-start"), fixture("model-attempt", status=None)],
        )
        for rows in cases:
            with self.subTest(rows=rows):
                self.write(rows)
                with self.assertRaises(audit.Hold):
                    audit.load_router_events(self.path, now=NOW)

    def test_malformed_json_or_torn_record_blocks(self):
        self.path.write_bytes(b'{"kind":"model-attempt-start", "kind":"model-attempt-start"}\n')
        self.path.chmod(0o600)
        with self.assertRaises(audit.Hold):
            audit.load_router_events(self.path,now=NOW)
        self.path.write_bytes(b'{"kind":"model-attempt-start"')
        with self.assertRaises(audit.Hold):
            audit.load_router_events(self.path,now=NOW)

    def test_symlink_and_world_readable_source_denied(self):
        self.write([fixture("model-attempt-start")])
        link=self.path.parent/"alias"
        link.symlink_to(self.path)
        with self.assertRaises(audit.Hold):
            audit.load_router_events(link,now=NOW)
        self.path.chmod(0o644)
        with self.assertRaises(audit.Hold):
            audit.load_router_events(self.path,now=NOW)

    def test_realistic_herdr_plan_is_advisory_only(self):
        router={
            "source":"9router_local_receipts_model_attempt",
            "routes":{
                route:{"attempts_today_utc":1 if route=="kilo" else 0,
                       "attempts_last_24h":1 if route=="kilo" else 0,
                       "successes_today_utc":1 if route=="kilo" else 0,
                       "latest_attempt_utc":None}
                for route in audit.ROUTES},
            "unpaired_inflight_attempts":0,
        }
        herdr={
            "mode":"RESEARCH_ONLY_PUBLIC_SYNTHETIC",
            "decision":"HOLD",
            "day":NOW_DAY,
            "real_tasks_authorized":False,
            "paid_fallback_enabled":False,
            "background_dispatch_enabled":False,
            "route_states":{
                route:{"route":route,"utc_day":NOW_DAY,
                       "disabled_for_real_tasks":True,
                       "eligible_for_single_synthetic":False,
                       "started_today":1} for route in audit.PLAN_ROUTES
            },
        }
        result=audit.reconcile(router,herdr,now=NOW)
        self.assertEqual(result["observed_route_count"],5)
        self.assertEqual(result["external_route_count"],4)
        self.assertEqual(result["local_route_count"],1)
        self.assertEqual(result["local_routes"][0]["route"],"deathstar")
        self.assertEqual(result["local_routes"][0]["third_party_cloud_quota"],"NOT_APPLICABLE")
        self.assertFalse(result["cross_host_shared_quota_reservation"])
        self.assertFalse(result["production_dispatch_authorized"])
        self.assertEqual(result["routes"][0]["combined_observed_attempts_today_minimum"],2)
        self.assertEqual(result["decision"],"HOLD")
        self.assertEqual(result["provider_requests_sent"],0)
        herdr["day"]="2026-11-08"
        with self.assertRaises(audit.Hold):
            audit.reconcile(router,herdr,now=NOW)


if __name__=="__main__":
    unittest.main()
