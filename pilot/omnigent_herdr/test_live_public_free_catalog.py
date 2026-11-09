"""Entirely offline tests of fixed OpenRouter public price validation."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from live_public_free_catalog import expected_models, rate_witness, normalized_price_is_zero, public_catalog

REGISTRY = json.loads((Path(__file__).parent/"free_api_candidates.json").read_text())


class CatalogTests(unittest.TestCase):
    def test_only_exact_openrouter_ids(self):
        models=expected_models(REGISTRY)
        self.assertEqual(len(models),2)
        self.assertTrue(all(x.endswith(":free") for x in models))

    def test_zero_price_cannot_admit(self):
        model="liquid/lfm-3-1.7b:free"
        p={"data":[{"id":model,"pricing":{"prompt":"0","completion":"0"}}]}
        result=rate_witness(model,p)
        self.assertTrue(result["found_exactly_once"])
        self.assertTrue(result["input_price_zero"])
        self.assertTrue(result["output_price_zero"])
        self.assertFalse(result["safe_for_herdr_dispatch"])
        self.assertFalse(result["account_free_entitlement_verified"])
        self.assertEqual(result["decision"],"HOLD")

    def test_missing_duplicate_and_paid_refuse(self):
        model="liquid/lfm-3-1.7b:free"
        for payload in ({"data":[]},{"data":[{"id":model},{"id":model}]},
                        {"data":[{"id":model,"pricing":{"prompt":"0","completion":"0.0004"}}]},
                        {"data":[{"id":model,"pricing":{"prompt":"0"}}]},None):
            with self.subTest(p=payload):
                r=rate_witness(model,payload)
                self.assertFalse(r["found_exactly_once"] and r["input_price_zero"] and r["output_price_zero"])

    def test_public_requests_are_fixed_and_never_admit(self):
        from types import SimpleNamespace
        class FakeResponse:
            status = 200
            def __init__(self, url, requested):
                self.url=url
                self.requested=requested
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self, size):
                assert size <= 1_500_001
                return json.dumps({"data":[{
                    "id":self.requested, "pricing":{"prompt":"0","completion":"0"}
                }]}).encode()
        class FakeOpener:
            def __init__(self):
                self.urls=[]
            def open(self, req, timeout):
                self.urls.append(req.full_url)
                self_has_auth=("Authorization" in req.headers)
                assert not self_has_auth
                assert timeout<=8
                from urllib.parse import parse_qs,urlparse
                assert urlparse(req.full_url).netloc=="openrouter.ai"
                assert urlparse(req.full_url).path=="/api/v1/models"
                needle=parse_qs(urlparse(req.full_url).query)["q"][0]
                exact=[x for x in expected_models(REGISTRY) if
                       x.split("/")[-1].removesuffix(":free")==needle]
                assert len(exact)==1
                return FakeResponse(req.full_url,exact[0])
        op=FakeOpener()
        result=public_catalog(REGISTRY,opener=op)
        self.assertEqual(result["http_get_count"],2)
        self.assertEqual(len(op.urls),2)
        self.assertTrue(result["all_exact_models_pub_zero_price"])
        self.assertFalse(result["agent_dispatch_authorized"])
        self.assertFalse(result["model_egress_authorized"])
        self.assertFalse(result["independent_account_entitlement_verified"])
        self.assertEqual(result["provider_inference_requests"],0)
        self.assertEqual(result["decision"],"HOLD")

    def test_price_parser(self):
        for price in ("0","0.0","0.000000"):
            self.assertTrue(normalized_price_is_zero(price))
        for price in (None,0,-0.01,"0.000001",0.0000001,"free",{"value":0}):
            self.assertFalse(normalized_price_is_zero(price))


if __name__ == "__main__":
    unittest.main()
