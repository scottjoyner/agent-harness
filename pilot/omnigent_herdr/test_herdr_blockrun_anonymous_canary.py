"""Entirely offline BlockRun free-only broker contract tests."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import herdr_blockrun_anonymous_canary as br


class Response:
    status=200
    def __init__(self,url,data,headers=None):
        self.url=url;self.data=data;self.headers=headers or {}
    def __enter__(self):return self
    def __exit__(self,*args):return False
    def read(self,count):
        assert count<=1_500_001
        return json.dumps(self.data).encode()


class FakeOpener:
    def __init__(self,*,model=None,billing="free",cost=0,answer="ORBIT",
                 catalog_rows=1,fallback_header=None):
        self.calls=[]
        self.model=model or br.MODEL
        self.billing=billing;self.cost=cost;self.answer=answer
        self.catalog_rows=catalog_rows;self.fallback_header=fallback_header
    def open(self,req,timeout):
        self.calls.append((req,timeout))
        assert timeout<=21
        assert "Authorization" not in req.headers
        assert "Payment" not in req.headers
        if req.get_method()=="GET":
            assert req.full_url==br.CATALOG_URL
            return Response(req.full_url,{"data":[{
                 "id":br.MODEL,"billing_mode":self.billing,
                 "pricing":{"input":self.cost,"output":self.cost},
            } for _ in range(self.catalog_rows)]})
        assert req.full_url==br.URL
        assert req.get_method()=="POST"
        p=json.loads(req.data)
        assert p["model"]==br.MODEL
        assert p["messages"]==[{"role":"user","content":"Reply with one word: ORBIT"}]
        assert p["max_tokens"]==48
        headers={"X-Fallback-Model":self.fallback_header} if self.fallback_header is not None else {}
        return Response(req.full_url,{
            "model":self.model,
            "choices":[{"message":{"content":self.answer}}],
        },headers=headers)


class BlockRunTests(unittest.TestCase):
    def test_exact_live_identity_and_public_url(self):
        self.assertEqual(br.MODEL,"poolside/laguna-xs-2.1")
        self.assertEqual(br.URL,"https://blockrun.ai/api/v1/chat/completions")
        self.assertEqual(br.CATALOG_URL,"https://blockrun.ai/api/v1/models")

    def test_public_zero_price_plus_pinned_request(self):
        f=FakeOpener()
        result=br.do_post(opener=f)
        self.assertEqual(len(f.calls),2)
        self.assertEqual([call[0].get_method() for call in f.calls],["GET","POST"])
        self.assertEqual(result["http_status"],200)
        for field in ("catalog_free_exact","model_returned_exact",
                      "exact_answer_passed","free_without_payment_credentials",
                      "fallback_header_absent"):
            self.assertTrue(result[field])
        self.assertEqual(result["external_provider_inference_requests"],1)
        self.assertFalse(result["independently_verified_billing"])

    def test_missing_paid_or_bad_price_means_zero_inference(self):
        for kwargs in ({"billing":"paid"},{"billing":None},{"cost":1},
                       {"cost":True},{"cost":"0"},{"catalog_rows":0},
                       {"catalog_rows":2}):
            with self.subTest(kwargs=kwargs):
                f=FakeOpener(**kwargs)
                result=br.do_post(opener=f)
                self.assertEqual(len(f.calls),1)
                self.assertEqual(result["status"],"CATALOG_FREE_GATE_HOLD")
                self.assertEqual(result["external_provider_inference_requests"],0)

    def test_provider_fallback_header_is_refused_even_if_body_model_matches(self):
        opener=FakeOpener(fallback_header="some-other-upstream-model")
        out=br.do_post(opener=opener)
        self.assertEqual(out["status"],"FALLBACK_MODEL_HOLD")
        self.assertFalse(out["fallback_header_absent"])
        self.assertEqual(out["external_provider_inference_requests"],1)
        self.assertEqual(len(opener.calls),2)

    def test_wrong_answer_or_model_fails_exact_gate(self):
        for kwargs in ({"model":"other-paid-model"},{"answer":"Wrong."}):
            with self.subTest(kwargs=kwargs):
                result=br.do_post(opener=FakeOpener(**kwargs))
                self.assertFalse(result["exact_answer_passed"]
                                 and result["model_returned_exact"])
                self.assertEqual(result["external_provider_inference_requests"],1)

    def test_sandbox_does_not_have_network_or_private_home(self):
        from pathlib import Path
        source=Path(br.__file__).read_text()
        self.assertIn("'--unshare-net'",source)
        self.assertIn("'--cap-drop','ALL'",source)
        self.assertIn("NoNewPrivs",br.GUEST)
        self.assertNotIn("OPENAI_API_KEY",br.CLIENT)

    def test_wrong_host_denies_before_generation(self):
        with patch.object(br.socket,"gethostname",return_value="xwing"):
            out=br.run("/does-not-exist",offline=True)
        self.assertEqual(out.get("error"),"PREFLIGHT_DENIED")
        self.assertEqual(out["provider_requests_sent"],0)
        self.assertFalse(out["herdr_attributed"])


if __name__=="__main__":
    unittest.main()
