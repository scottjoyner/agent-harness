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
            "exact_answer_passed": True,
            "gateway_self_reported_zero_charge": True,
            "gateway_model_identity_matched": True,
            "local_zero_cloud_cost": True,
            "model_identity_verified": True,
            "local_model_done_normally": True,
            "catalog_free_exact": True,
            "fallback_header_absent": True,
            "free_without_payment_credentials": True,
            "external_provider_inference_requests": 1,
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

    def test_import_previous_live_canaries_blocks_today_without_fabricated_start(self):
        witness=json.loads((pathlib.Path(__file__).parent /
            "2026-11-09-ANONYMOUS-HERDR-EXECUTION.json").read_text())
        imported=sup.import_prior_witness(self.state,witness,day=self.day)
        self.assertEqual(imported["historical_observations_consumed"],3)
        self.assertFalse(imported["historical_pre_dispatch_journal_verified"])
        rows=sup.read_journal(self.state/"receipts.jsonl")
        self.assertEqual(len(rows),3)
        self.assertEqual({r["kind"] for r in rows},{"prior_observation"})
        today=sup.plan(rows,day=self.day)
        self.assertFalse(any(today["route_states"][r]["eligible_for_single_synthetic"]
                             for r in sup.HISTORICAL_PUBLIC_ROUTES))
        self.assertTrue(today["route_states"]["deathstar"]["eligible_for_single_synthetic"])
        self.assertTrue(today["route_states"]["blockrun"]["eligible_for_single_synthetic"])
        tomorrow=sup.plan(rows,day="2026-11-10")
        self.assertTrue(all(r["eligible_for_single_synthetic"] for r in tomorrow["route_states"].values()))
        with self.assertRaises(sup.Hold):
            sup.execute(self.state,self.binary,"kilo",offline=True,runner=good_runner,today=self.day)
        with self.assertRaisesRegex(sup.Hold,"fresh journal"):
            sup.import_prior_witness(self.state,witness,day=self.day)

    def test_import_wrong_model_status_and_billing_fails_closed(self):
        witness=json.loads((pathlib.Path(__file__).parent /
            "2026-11-09-ANONYMOUS-HERDR-EXECUTION.json").read_text())
        import copy
        for f in (
                lambda w:w.update({"date":"2026-11-08"}),
                lambda w:w["successful_model_responses"][0].update({"model_id":"wrong"}),
                lambda w:w["successful_model_responses"][1].update({"credential_used":True}),
                lambda w:w.update({"provider_billing_independently_attested":True}),
                lambda w:w["successful_model_responses"][2].update({"provider_http_status":429}),
                lambda w:w["successful_model_responses"][2].update({"requests_in_successful_canary":2}),
                lambda w:w["successful_model_responses"].append(w["successful_model_responses"][0]),
                ):
            bad=copy.deepcopy(witness)
            f(bad)
            with self.subTest(bad=repr(bad)[:70]),self.assertRaises(sup.Hold):
                sup.import_prior_witness(self.state,bad,day=self.day)
        self.assertFalse((self.state/"receipts.jsonl").exists())

    def test_historical_observation_cannot_be_upgraded_to_real_receipt(self):
        journal=self.state/"receipts.jsonl"
        sup.append_event(journal,{"schema":1,"route":"ovh","kind":"prior_observation",
                                  "utc_day":self.day,"outcome":"historical_local_witness"})
        rows=sup.read_journal(journal)
        self.assertEqual(rows[0]["kind"],"prior_observation")
        self.assertFalse(sup.plan(rows,day=self.day)["route_states"]["ovh"]["eligible_for_single_synthetic"])
        self.assertTrue(sup.plan(rows,day="2026-11-10")["route_states"]["ovh"]["eligible_for_single_synthetic"])

    def test_blockrun_enforces_fresh_catalog_price_and_exact_model(self):
        good=good_runner("blockrun",self.binary,offline=False)
        self.assertTrue(sup.validate_canary_result("blockrun",good,offline=False))
        for field in ("catalog_free_exact","model_identity_verified",
                      "fallback_header_absent",
                      "free_without_payment_credentials","exact_answer_passed"):
            bad=dict(good);bad[field]=False
            with self.subTest(field=field):
                self.assertFalse(sup.validate_canary_result("blockrun",bad,offline=False))
        bad=dict(good);bad["external_provider_inference_requests"]=0
        self.assertFalse(sup.validate_canary_result("blockrun",bad,offline=False))

    def test_deathstar_local_verdict_requires_correctness_and_zero_cloud(self):
        base=good_runner("deathstar",self.binary,offline=False)
        self.assertTrue(sup.validate_canary_result("deathstar",base,offline=False))
        for field in ("local_zero_cloud_cost","model_identity_verified",
                      "local_model_done_normally","exact_answer_passed"):
            bad=dict(base);bad[field]=False
            with self.subTest(field=field):
                self.assertFalse(sup.validate_canary_result("deathstar",bad,offline=False))
        self.assertFalse(sup.validate_canary_result("deathstar",{},offline=False))

    def test_deathstar_observation_import_is_deny_only(self):
        witness=json.loads((pathlib.Path(__file__).parent /
            "2026-11-09-DEATHSTAR-LOCAL-HERDR-WITNESS.json").read_text())
        sup.append_event(self.state/"receipts.jsonl",{
            "schema":1,"route":"ovh","kind":"prior_observation",
            "utc_day":self.day,"outcome":"historical_local_witness",
        })
        with (patch.object(sup.socket,"gethostname",return_value="destroyer"),
              patch.object(sup.pathlib.Path,"home",return_value=pathlib.Path(self.tmp.name)),
              patch.object(sup,"LIVE_STATE_RELATIVE",pathlib.Path("state"))):
            out=sup.import_local_witness(self.state,witness,day=self.day)
            self.assertEqual(out["new_model_calls"],0)
            self.assertTrue(out["historical_observation_added"])
            prior=sup.read_journal(self.state/"receipts.jsonl")
            self.assertEqual([x["route"] for x in prior],["ovh","deathstar"])
            self.assertFalse(sup.plan(prior,day=self.day)["route_states"]["deathstar"]["eligible_for_single_synthetic"])
            with self.assertRaises(sup.Hold):
                sup.import_local_witness(self.state,witness,day=self.day)
            import copy
            for field,value in (("model_id","different"),("exact_answer_passed",False),
                                ("cloud_inference_requests",1),("herdr_attributed",False),
                                ("provider_credentials_used",True),("date","2026-11-08")):
                bad=copy.deepcopy(witness);bad[field]=value
                with self.subTest(field=field),self.assertRaises(sup.Hold):
                    sup.import_local_witness(self.state,bad,day=self.day)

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

    def test_five_routes_use_independent_daily_slots(self):
        for route in sup.ROUTES:
            sup.execute(self.state, self.binary, route, offline=True,
                        runner=good_runner, today=self.day)
        state=sup.plan(sup.read_journal(self.state / "receipts.jsonl"), day=self.day)
        self.assertEqual({k for k,v in state["route_states"].items()
                          if v["eligible_for_single_synthetic"]}, set())
        self.assertEqual(len(sup.read_journal(self.state / "receipts.jsonl")), 10)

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

    def test_kilo_provider_self_reported_billing_is_required(self):
        for key in ("gateway_self_reported_zero_charge", "gateway_model_identity_matched"):
            with self.subTest(failed_field=key):
                with tempfile.TemporaryDirectory() as scratch:
                    state=pathlib.Path(scratch)/"private"
                    state.mkdir(mode=0o700)
                    def downgraded(route,binary,*,offline):
                        d=good_runner(route,binary,offline=offline)
                        d[key]=False
                        return d
                    out=sup.execute(state,self.binary,"kilo",runner=downgraded,today=self.day)
                    self.assertEqual(out["synthetic_result"],"held_or_failed")
                    self.assertFalse(out["herdr_attributed"])
                    self.assertEqual(out["provider_requests_sent"],1)

    def test_nonempty_wrong_answer_is_not_accepted_as_free_success(self):
        def bad_answer(route, binary, *, offline):
            r=good_runner(route,binary,offline=offline)
            r["exact_answer_passed"]=False
            return r
        out=sup.execute(self.state,self.binary,"kilo",runner=bad_answer,today=self.day)
        self.assertEqual(out["synthetic_result"],"held_or_failed")
        self.assertFalse(out["herdr_attributed"])
        self.assertEqual(out["provider_requests_sent"],1)
        self.assertFalse(sup.plan(sup.read_journal(self.state/"receipts.jsonl"),day=self.day)
                         ["route_states"]["kilo"]["eligible_for_single_synthetic"])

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

    def test_live_cli_is_restricted_to_real_destroyer_persistent_state(self):
        with self.assertRaisesRegex(sup.Hold,"pinned persistent"):
            sup.execute(self.state,self.binary,"kilo",offline=False,runner=None,today=self.day)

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
