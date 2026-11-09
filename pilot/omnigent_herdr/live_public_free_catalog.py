#!/usr/bin/env python3
"""Opt-in public OpenRouter model rate witness for HERDR.

Public metadata only: no credentials, API account data, or inference.
A zero price MUST NOT authorize HERDR agent dispatch or use of a key.
"""
from __future__ import annotations

import argparse
import json
import ssl
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from free_api_readiness import validate_registry

MAX_BODY = 1_500_000
CATALOG_URL = "https://openrouter.ai/api/v1/models"
MAX_MODELS = 12


class RefuseRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return None


def expected_models(registry: dict) -> list[str]:
    rows = validate_registry(registry)
    models = sorted({
        row["model_id"] for row in rows
        if row["product"] == "openrouter" and
        row["free_mechanism"] == "model_zero_text_price" and
        row["model_id"].endswith(":free")
    })
    if not models or len(models) > MAX_MODELS:
        raise ValueError("Missing or excessive static OpenRouter free-model allowlist")
    return models


def normalized_price_is_zero(price: object) -> bool:
    # Avoid floating-point rounding and reject missing and non-string values.
    return isinstance(price, str) and price in ("0", "0.0", "0.000", "0.0000", "0.000000")


def rate_witness(model: str, payload: object) -> dict:
    result = {
        "model_id": model, "found_exactly_once": False,
        "input_price_zero": False, "output_price_zero": False,
        "account_free_entitlement_verified": False,
        "model_inference_verified": False,
        "safe_for_herdr_dispatch": False,
        "decision": "HOLD",
    }
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        return result
    exact = [item for item in payload["data"]
             if isinstance(item, dict) and item.get("id") == model]
    if len(exact) != 1:
        return result
    result["found_exactly_once"] = True
    pricing = exact[0].get("pricing")
    if isinstance(pricing, dict):
        result["input_price_zero"] = normalized_price_is_zero(pricing.get("prompt"))
        result["output_price_zero"] = normalized_price_is_zero(pricing.get("completion"))
    return result


def public_catalog(registry: dict, *, opener=None) -> dict:
    models = expected_models(registry)
    report = {
        "schema": 1, "mode": "OPT_IN_PUBLIC_CATALOG_ONLY",
        "endpoint": CATALOG_URL,
        "http_get_count": 0, "credential_used": False,
        "provider_inference_requests": 0,
        "independent_account_entitlement_verified": False,
        "model_egress_authorized": False,
        "agent_dispatch_authorized": False,
        "decision": "HOLD",
        "models": [],
        "errors": [],
    }
    if opener is None:
        opener = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=ssl.create_default_context()),
            RefuseRedirects())
    for model in models:
        query = urllib.parse.urlencode({"q": model.split("/")[-1].removesuffix(":free")})
        url = CATALOG_URL + "?" + query
        request = urllib.request.Request(url, headers={
            "Accept": "application/json",
            "User-Agent": "herdr-readonly-free-catalog-research/1",
        }, method="GET")
        try:
            report["http_get_count"] += 1
            with opener.open(request, timeout=8) as response:
                if response.status != 200 or response.url.split("?")[0] != CATALOG_URL:
                    raise ValueError("Unexpected response status or host")
                raw = response.read(MAX_BODY + 1)
                if len(raw) > MAX_BODY:
                    raise ValueError("Catalog response too large")
            item = rate_witness(model, json.loads(raw))
        except (OSError, ValueError, urllib.error.URLError, json.JSONDecodeError):
            report["errors"].append("public_catalog_unavailable")
            item = rate_witness(model, {})
        report["models"].append(item)
    report["all_exact_models_pub_zero_price"] = all(
        m["found_exactly_once"] and m["input_price_zero"] and m["output_price_zero"]
        for m in report["models"])
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path,
                        default=Path(__file__).with_name("free_api_candidates.json"))
    parser.add_argument("--execute", action="store_true",
                        help="Consent to public HTTPS GET calls, never inference")
    args = parser.parse_args()
    if not args.execute:
        print(json.dumps({"decision": "HOLD", "public_catalog_checks_attempted": 0,
                          "reason": "Pass --execute for public GET only."}))
        return 2
    catalog = json.loads(args.registry.read_text(encoding="utf8"))
    result = public_catalog(catalog)
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0 if result["all_exact_models_pub_zero_price"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
