#!/usr/bin/env python3
"""Opt-in public OpenCode Console exact-ID availability probe.

Only catalog metadata; no credentials, login, model generation or billing proof.
A positive model listing is NOT account access or permission to dispatch.
"""
from __future__ import annotations

import argparse
import json
import ssl
import urllib.error
import urllib.request
from pathlib import Path

from free_api_readiness import validate_registry

URL = "https://opencode.ai/inference/v1/models"
MAX_BYTES = 1_500_000


class NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def model_ids(registry: dict) -> list[str]:
    rows = validate_registry(registry)
    ids = sorted({row["model_id"] for row in rows if row["product"] == "opencode-console"
                  and row["kind"] == "client_restricted"
                  and row["client"] == "opencode"})
    if not 1 <= len(ids) <= 30:
        raise ValueError("Invalid OpenCode client-restricted catalog inventory")
    return ids


def exact_id_witness(registry: dict, source: object) -> dict:
    ids = model_ids(registry)
    listings = source.get("data") if isinstance(source, dict) else None
    rows = listings if isinstance(listings, list) and len(listings) <= 2048 else []
    details = []
    for model in ids:
        matching = [x for x in rows if isinstance(x, dict) and x.get("id") == model]
        details.append({
            "model_id": model,
            "catalog_exact_unique": len(matching) == 1,
            "public_zero_text_rate_independently_attested_here": False,
            "authenticated_account_eligibility_verified": False,
            "herdr_inference_verified": False,
            "decision": "HOLD",
        })
    return {
        "schema": 1, "mode": "PUBLIC_OPENCODE_MODEL_IDS_ONLY",
        "catalog_models_witnessed": len(rows),
        "exact_ids_present": sum(x["catalog_exact_unique"] for x in details),
        "requested_ids": len(ids),
        "all_exact_ids_present": all(x["catalog_exact_unique"] for x in details),
        "credential_used": False,
        "provider_inference_requests": 0,
        "agent_dispatch_authorized": False,
        "decision": "HOLD",
        "models": details,
    }


def public_probe(registry: dict, *, opener=None) -> dict:
    if opener is None:
        opener = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=ssl.create_default_context()), NoRedirects())
    req = urllib.request.Request(URL, method="GET", headers={
        "Accept": "application/json", "User-Agent": "herdr-public-model-catalog-research/1",
    })
    source = {}
    response_status = "UNAVAILABLE"
    try:
        with opener.open(req, timeout=8) as response:
            if response.status != 200 or response.url != URL:
                raise ValueError("Unexpected public catalog response")
            raw = response.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise ValueError("Oversized response")
            source = json.loads(raw)
            response_status = "OK"
    except (OSError, ValueError, urllib.error.URLError):
        pass
    result = exact_id_witness(registry, source)
    result["http_get_count"] = 1
    result["catalog_http_status"] = response_status
    return result


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--registry", type=Path, default=Path(__file__).with_name("free_api_candidates.json"))
    p.add_argument("--execute", action="store_true", help="Opt-in to one anonymous HTTPS GET")
    args = p.parse_args()
    if not args.execute:
        print(json.dumps({"decision": "HOLD", "http_get_count": 0,
                          "reason": "Pass --execute for a public GET only"}))
        return 2
    result = public_probe(json.loads(args.registry.read_text(encoding="utf-8")))
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0 if result["all_exact_ids_present"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
