"""Offline tests. No real HERDR binaries, HTTP, SSH, or host service changes."""
from __future__ import annotations
import datetime as dt
import json
import os
import pathlib
import tempfile
import unittest
from unittest.mock import patch

import herdr_free_route_supervisor as sup


def good_runner(route, binary, *, offline):
    assert route in sup.ROUTES
    assert isinstance(binary, pathlib.Path)
    result = {
        "herdr_broker_roundtrip_verified": True,
        "broker_messages_accepted": 1,
        "production_dispatch_authorized": False,
        "credential_used": False,
    }
    if not offline:
        result.update({
            "herdr_attributed": True,
            "provider_http_status": 200,
            "model_response_received": True,
            "provider_requests_sent": 1,
        })
    else:
        result.update({
            "herdr_attributed": False,
            "model_response_received": False,
            "provider_requests_sent": 0,
        })
    return result


class SafeControllerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = pathlib.Path(self.tmp.name) / "state"
        self.state.mkdir(mode=0o700)
        self.binary = pathlib.Path(self.tmp.name) / "herdr"
        self.binary.write_text("unused-fake-by-mock-runner")
        self.day = "2026-11-09"

    def test_default_plan_is_read_only(self):
        status = sup.plan([], day=self.day)
        self.assertFalse(status["background_dispatch_enabled"])
        self.assertFalse(status["real_tasks_authorized"])
        self.assertFalse(status["paid_fallback_enabled"])
        self.assertEqual(set(status["route_states"]), set(sup.ROUTES))
        self.assertTrue(all(x["eligible_for_single_synthetic"] for x in status["route_states"].values()))
        self.assertFalse((self.state / "receipts.jsonl").exists())

    def test_offline_canary_durable_start_and_result_once_daily(self):
        a = sup.execute(self.state, self.binary, "ovh", offline=True,
                        runner=good_runner, today=self.day)
        self.assertEqual(a["synthetic_result"], "mock_pass")
        self.assertEqual(a["provider_requests_sent"], 0)
        rows = sup.read_journal(self.state / "receipts.jsonl")
        self.assertEqual([x["kind"] for x in rows], ["start", "result"])
        self.assertFalse(sup.plan(rows, day=self.day)["route_states"]["ovh"]["eligible_for_single_synthetic"])
        with self.assertRaisesRegex(sup.Hold, "exhausted"):
            sup.execute(self.state, self.binary, "ovh", offline=True,
                        runner=good_runner, today=self.day)
        self.assertEqual(len(sup.read_journal(self.state / "receipts.jsonl")), 2)

    def test_three_routes_use_independent_daily_slots(self):
        for route in sup.ROUTES:
            sup.execute(self.state, self.binary, route, offline=True,
                        runner=good_runner, today=self.day)
        state=sup.plan(sup.read_journal(self.state / "receipts.jsonl"), day=self.day)
        self.assertEqual({k for k,v in state["route_states"].items()
                          if v["eligible_for_single_synthetic"]}, set())
        self.assertEqual(len(sup.read_journal(self.state / "receipts.jsonl")), 6)

    def test_future_day_permits_one_only_after_completed_prior_day(self):
        sup.execute(self.state,self.binary,"kilo",offline=True,
                    runner=good_runner,today=self.day)
        next_day="2026-11-10"
        rows=sup.read_journal(self.state/"receipts.jsonl")
        self.assertTrue(sup.plan(rows,day=next_day)["route_states"]["kilo"]["eligible_for_single_synthetic"])

    def test_crash_between_start_and_result_locks_all_future_days(self):
        sup.append_event(self.state/"receipts.jsonl",{
            "schema":1,"route":"horde","kind":"start",
            "utc_day":self.day,"outcome":"pending",
        })
        rows=sup.read_journal(self.state/"receipts.jsonl")
        self.assertFalse(sup.plan(rows,day="2026-11-10")["route_states"]["horde"]["eligible_for_single_synthetic"])
        with self.assertRaisesRegex(sup.Hold,"incomplete"):
            sup.execute(self.state,self.binary,"horde",
                        runner=good_runner,today="2026-11-10")

    def test_failures_consume_slot_with_terminal_record(self):
        with self.assertRaises(RuntimeError):
            sup.execute(self.state,self.binary,"ovh",offline=True,
                        runner=lambda *_a,**_k: (_ for _ in ()).throw(RuntimeError("synthetic")),
                        today=self.day)
        rows=sup.read_journal(self.state/"receipts.jsonl")
        self.assertEqual(rows[-1]["outcome"],"runner_exception")
        self.assertEqual(rows[-1]["kind"],"result")
        with self.assertRaises(sup.Hold):
            sup.execute(self.state,self.binary,"ovh",offline=True,
                        runner=good_runner,today=self.day)

    def test_false_success_refused_and_not_retried(self):
        bad=lambda *a,**k: {"herdr_broker_roundtrip_verified":True,
                            "broker_messages_accepted":1,
                            "production_dispatch_authorized":False,
                            "credential_used":False,
                            "herdr_attributed":False,
                            "provider_http_status":200,
                            "provider_requests_sent":1,
                            "model_response_received":False}
        out=sup.execute(self.state,self.binary,"ovh",runner=bad,today=self.day)
        self.assertEqual(out["synthetic_result"],"held_or_failed")
        self.assertFalse(out["herdr_attributed"])
        self.assertEqual(out["provider_requests_sent"],1)

    def test_untrusted_journal_and_symlink_rejected(self):
        path=self.state/"receipts.jsonl"
        path.write_text('{"event":{"route":"ovh"}}\n')
        with self.assertRaises(sup.Hold):
            sup.read_journal(path)
        path.unlink()
        path.symlink_to(self.binary)
        with self.assertRaises(sup.Hold):
            sup.read_journal(path)

    def test_torn_hash_chain_refused(self):
        path=self.state/"receipts.jsonl"
        sup.append_event(path, {"schema":1,"route":"ovh","kind":"start",
                                "utc_day":self.day,"outcome":"pending"})
        data=path.read_bytes()
        path.write_bytes(data.replace(b"ovh",b"kilo"))
        with self.assertRaisesRegex(sup.Hold,"hash chain"):
            sup.read_journal(path)

    def test_private_dir_needed(self):
        self.state.chmod(0o755)
        with self.assertRaises(sup.Hold):
            sup.execute(self.state,self.binary,"ovh",offline=True,
                        runner=good_runner,today=self.day)

    def test_nonallowlisted_route_rejected(self):
        with self.assertRaises(sup.Hold):
            sup.execute(self.state,self.binary,"openrouter",offline=True,
                        runner=good_runner,today=self.day)

    def test_mock_cannot_claim_live_herdr(self):
        out=sup.execute(self.state,self.binary,"kilo",offline=True,
                        runner=good_runner,today=self.day)
        self.assertFalse(out["herdr_attributed"])
        self.assertEqual(out["provider_requests_sent"],0)

    def test_journal_is_owner_private(self):
        sup.execute(self.state,self.binary,"horde",offline=True,
                    runner=good_runner,today=self.day)
        self.assertEqual((self.state/"receipts.jsonl").stat().st_mode & 0o077,0)

if __name__ == "__main__":
    unittest.main()
