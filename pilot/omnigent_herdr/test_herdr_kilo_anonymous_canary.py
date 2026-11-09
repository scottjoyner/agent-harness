"""Offline-only acceptance tests for the fixed, anonymous KILO canary."""
import hashlib
import json
import os
import unittest
from unittest.mock import patch
import herdr_kilo_anonymous_canary as x


class DummyResponse:
    status=200
    url=x.URL
    def __init__(self, body):
        self.body=body
    def __enter__(self):
        return self
    def __exit__(self,*a):
        return False
    def read(self,n):
        assert n<=65537
        return self.body


class DummyOpener:
    def __init__(self, status=200):
        self.status=status
        self.calls=[]
    def open(self,req,timeout):
        self.calls.append((req,timeout))
        return DummyResponse(json.dumps({
            "model":x.MODEL,
            "choices":[{"message":{"content":"ORBIT"}}],
            "usage":{"completion_tokens":3,"cost_microdollars":0,"is_byok":False},
        }).encode())


class CanaryPolicyTests(unittest.TestCase):
    def test_exact_model_and_host(self):
        self.assertEqual(x.MODEL,"cohere/north-mini-code:free")
        self.assertEqual(x.URL,"https://ai-gateway.kilo.ai/api/v1/chat/completions")

    def test_one_post_without_credentials_or_private_prompt(self):
        fake=DummyOpener()
        with patch.object(x.urllib.request,"build_opener",return_value=fake):
            result=x.do_post()
        self.assertEqual(len(fake.calls),1)
        req,timeout=fake.calls[0]
        self.assertEqual(timeout,21)
        self.assertEqual(req.full_url,x.URL)
        self.assertEqual(req.get_method(),"POST")
        self.assertNotIn("Authorization",req.headers)
        body=json.loads(req.data)
        self.assertEqual(body["model"],x.MODEL)
        self.assertEqual(body["max_tokens"],64)
        self.assertEqual(body["messages"],[{"role":"user","content":"Reply with one word: ORBIT"}])
        self.assertTrue(result["text_present"])
        self.assertTrue(result["exact_answer_passed"])
        self.assertTrue(result["model_returned_exact"])
        self.assertTrue(result["gateway_self_reported_zero_charge"])
        self.assertTrue(result["gateway_is_byok_false"])
        self.assertEqual(result["http_status"],200)

    def test_cost_metadata_absent_or_charged_is_not_zero_witness(self):
        for cost,byok in ((None,False),(1,False),(-1,False),(True,False),
                          ("0",False),(0,True),(0,None)):
            class AlternateOpener:
                def open(self,req,timeout):
                    return DummyResponse(json.dumps({
                        "model":x.MODEL,
                        "choices":[{"message":{"content":"ORBIT"}}],
                        "usage":{"cost_microdollars":cost,"is_byok":byok},
                    }).encode())
            with self.subTest(cost=cost,byok=byok):
                with patch.object(x.urllib.request,"build_opener",return_value=AlternateOpener()):
                    result=x.do_post()
                self.assertTrue(result["text_present"])
                self.assertTrue(result["exact_answer_passed"])
                self.assertFalse(result["gateway_self_reported_zero_charge"])

    def test_different_model_returned_does_not_verify_exact_free_model(self):
        class OtherModel:
            def open(self,req,timeout):
                return DummyResponse(json.dumps({
                    "model":"some-paid-alternative",
                    "choices":[{"message":{"content":"ORBIT"}}],
                    "usage":{"cost_microdollars":0,"is_byok":False},
                }).encode())
        with patch.object(x.urllib.request,"build_opener",return_value=OtherModel()):
            result=x.do_post()
        self.assertFalse(result["model_returned_exact"])
        self.assertTrue(result["gateway_self_reported_zero_charge"])

    def test_guest_cannot_directly_use_network(self):
        self.assertIn("'--unshare-net'",__import__("pathlib").Path(x.__file__).read_text())
        self.assertIn("'--cap-drop','ALL'",__import__("pathlib").Path(x.__file__).read_text())
        self.assertIn("NoNewPrivs",x.GUEST)
        self.assertIn("CapEff",x.GUEST)
        self.assertNotIn("OPENAI_API_KEY",x.GUEST)
        self.assertNotIn("api_key",x.CLIENT)

    def test_malformed_or_missing_binary_fails_closed(self):
        with patch.object(x.socket,"gethostname",return_value="lenovo"):
            out=x.run("/does-not-exist")
        self.assertEqual(out.get("error"),"PREFLIGHT_DENIED")
        self.assertFalse(out["herdr_attributed"])
        self.assertFalse(out["production_dispatch_authorized"])
        self.assertEqual(out["provider_requests_sent"],0)

    def test_structurally_pinned_guest_request_only(self):
        self.assertIn("'fixed_synthetic'",__import__("pathlib").Path(x.__file__).read_text())
        self.assertIn("request==expected",__import__("pathlib").Path(x.__file__).read_text())
        self.assertIn("one.sock",x.CLIENT)
        self.assertIn("HERDR_RECEIPT=",x.CLIENT)


if __name__=="__main__":
    unittest.main()
