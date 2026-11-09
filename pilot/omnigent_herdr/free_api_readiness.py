#!/usr/bin/env python3
"""Offline HERDR provider and receipt-claim audit. Never authorizes routing."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

KINDS = frozenset({"direct", "client_restricted", "aggregator", "unverified"})
STATUSES = frozenset({"attempted", "succeeded", "failed", "rate_limited"})
FREE_MECHANISMS = frozenset({
    "model_zero_text_price", "account_free_plan", "daily_free_allowance",
    "dev_trial_free_endpoint", "anonymous_public_access", "anonymous_dynamic_catalog_free",
    "community_volunteer_free", "no_independent_capacity", "unverified",
})
MAX_RECEIPT_BYTES = 2 * 1024 * 1024
OFFICIAL_HOSTS = {
    "cohere-direct": "docs.cohere.com",
    "groq-direct": "console.groq.com",
    "gemini-direct": "ai.google.dev",
    "cloudflare-workers-ai": "developers.cloudflare.com",
    "openrouter": "openrouter.ai",
    "opencode-console": "opencode.ai",
    "opencode-zen": "dev.opencode.ai",
    "xai-direct": "docs.x.ai",
    "nvidia-build": "build.nvidia.com",
    "ovh-anonymous": "docs.ovhcloud.com",
    "blockrun-anonymous": "blockrun.ai",
    "aihorde-community": "oai.aihorde.net",
    "9router": "github.com",
    "omniroute": "github.com",
    "kilo": "kilo.ai",
}


def validate_registry(registry: dict) -> list[dict]:
    if registry.get("schema") != 1 or registry.get("default_decision") != "HOLD":
        raise ValueError("Missing HOLD-only schema")
    for flag in ("allow_paid_fallback", "allow_auto_topup",
                 "agent_dispatch_authorized", "independent_usage_custody_verified"):
        if registry.get(flag) is not False:
            raise ValueError(f"Unsafe or missing registry flag: {flag}")
    rows = registry.get("candidates")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Missing candidate inventory")
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid candidate")
        product, model, kind = row.get("product"), row.get("model_id"), row.get("kind")
        if not isinstance(product, str) or product not in OFFICIAL_HOSTS or kind not in KINDS:
            raise ValueError("Missing exact product or invalid candidate kind")
        if model is not None and (not isinstance(model, str) or not model.strip()):
            raise ValueError("Bad model ID")
        if kind in {"direct", "client_restricted"} and model is None:
            raise ValueError("Routable candidate needs exact model ID")
        mechanism = row.get("free_mechanism")
        if mechanism not in FREE_MECHANISMS:
            raise ValueError("Invalid or missing exact free-use mechanism")
        if kind == "aggregator" and mechanism != "no_independent_capacity":
            raise ValueError("Aggregator aliases confer no new upstream free capacity")
        if kind == "unverified" and mechanism != "unverified":
            raise ValueError("Unverified product must remain unknown")
        if kind in {"aggregator", "unverified"} and row.get("public_free_text") is not False:
            raise ValueError("Unverified or aggregator product cannot claim independent free rate")
        if kind in {"direct", "client_restricted"} and mechanism not in {
            "model_zero_text_price", "account_free_plan", "daily_free_allowance",
            "dev_trial_free_endpoint", "anonymous_public_access",
            "anonymous_dynamic_catalog_free", "community_volunteer_free",
        }:
            raise ValueError("Free-use candidate lacks supported free mechanism")
        if (row.get("public_free_text") is not
                (mechanism == "model_zero_text_price")):
            raise ValueError("Published zero text price incorrectly classified")
        if mechanism in {"account_free_plan", "daily_free_allowance",
                         "dev_trial_free_endpoint", "anonymous_public_access",
                         "anonymous_dynamic_catalog_free", "community_volunteer_free"}:
            if not isinstance(row.get("free_allowance"), str) or not row["free_allowance"].strip():
                raise ValueError("Missing account-plan or daily-allowance limit")
        if mechanism == "daily_free_allowance" and product != "cloudflare-workers-ai":
            raise ValueError("Daily Neuron allocation applies only to scoped Cloudflare entry")
        if mechanism == "account_free_plan" and product != "groq-direct":
            raise ValueError("Groq account free plan is not transferable")
        if mechanism == "dev_trial_free_endpoint" and product != "nvidia-build":
            raise ValueError("NVIDIA development trial is not transferable")
        if mechanism == "anonymous_public_access" and product != "ovh-anonymous":
            raise ValueError("OVH anonymous allowance is not transferable")
        if mechanism == "anonymous_dynamic_catalog_free" and product != "blockrun-anonymous":
            raise ValueError("BlockRun free-catalog quota is not transferable")
        if mechanism == "community_volunteer_free" and product != "aihorde-community":
            raise ValueError("AI Horde voluntary compute is not transferable")
        if kind == "client_restricted" and (product != "opencode-console" or row.get("client") != "opencode"):
            raise ValueError("Console free use must be through OpenCode client")
        if product == "opencode-console" and kind == "direct":
            raise ValueError("Console free chat may not be routed through generic API")
        if product == "opencode-zen" and row.get("quota_pool") != "opencode-zen":
            raise ValueError("Zen and Console account pools must remain separate")
        if product == "openrouter" and (model == "openrouter/free" or "~" in (model or "")):
            raise ValueError("Dynamic OpenRouter aliases are not exact model IDs")
        if kind in {"direct", "client_restricted"} and not row.get("quota_pool"):
            raise ValueError("Missing quota pool identifier")
        links = row.get("primary_urls")
        if not isinstance(links, list) or not links or not all(
            isinstance(url, str) and urlparse(url).scheme == "https"
            and urlparse(url).hostname == OFFICIAL_HOSTS[product]
            for url in links
        ):
            raise ValueError("Missing official HTTPS URL")
        if row.get("privacy") in (None, "") or not isinstance(row.get("risk"), str):
            raise ValueError("Missing data-use risk disclosure")
        if any(x in row for x in ("enabled", "active", "admitted", "api_key", "credential")):
            raise ValueError("Registry cannot express execution authority or credentials")
        key = (product, model)
        if key in seen:
            raise ValueError("Duplicate exact product/model identity")
        seen.add(key)
    return rows


def _unique_pairs(pairs: list[tuple[str, object]]) -> dict:
    out = {}
    for name, value in pairs:
        if name in out:
            raise ValueError("Duplicate JSON field")
        out[name] = value
    return out


def _reject_constant(name: str) -> None:
    raise ValueError("Invalid JSON numeric constant")


def load_claims(paths: list[Path]) -> list[dict]:
    claims = []
    for path in paths:
        if not path.is_file() or path.stat().st_size > MAX_RECEIPT_BYTES:
            raise ValueError("Missing or oversized receipt file")
        with path.open(encoding="utf-8") as source:
            for line_number, line in enumerate(source, 1):
                if not line.strip():
                    continue
                try:
                    entry = json.loads(line, object_pairs_hook=_unique_pairs,
                                       parse_constant=_reject_constant)
                except (json.JSONDecodeError, ValueError) as exc:
                    raise ValueError(f"Bad or ambiguous JSONL line {line_number}") from exc
                if not isinstance(entry, dict):
                    raise ValueError("Receipt must be an object")
                # Only counters are exported. Never include prompt, tokens or secrets.
                claims.append(entry)
                if len(claims) > 5000:
                    raise ValueError("Too many receipt claims")
    return claims


def report(registry: dict, receipts: list[dict] | None = None) -> dict:
    rows = validate_registry(registry)
    receipts = receipts or []
    allowed = {(r["product"], r["model_id"]) for r in rows
               if r["kind"] in {"direct", "client_restricted"}}
    counts = Counter()
    rejected = 0
    positive_charge_claims = 0
    for entry in receipts:
        product, model, state = (entry.get(k) for k in ("product", "model_id", "status"))
        if (not isinstance(product, str) or not isinstance(model, str)
                or not isinstance(state, str)):
            rejected += 1
            continue
        key = (product, model)
        if (key not in allowed or state not in STATUSES or
            (key[0] == "opencode-console" and entry.get("client") != "opencode")):
            rejected += 1
            continue
        counts[(key, state)] += 1
        charge = entry.get("charged_usd")
        if isinstance(charge, (int, float)) and not isinstance(charge, bool) and charge > 0:
            positive_charge_claims += 1
    detailed = []
    for row in rows:
        key = (row["product"], row["model_id"])
        detailed.append({
            "product": row["product"],
            "model_id": row["model_id"],
            "kind": row["kind"],
            "client": row["client"],
            "quota_pool": row["quota_pool"],
            "public_free_text_rate_documented": row["public_free_text"],
            "free_mechanism": row["free_mechanism"],
            "free_allowance": row.get("free_allowance"),
            "privacy": row["privacy"],
            "claimed_successes": counts[(key, "succeeded")],
            "claimed_attempts": sum(counts[(key, s)] for s in STATUSES),
            "independent_inference_verified": False,
            "account_free_entitlement_verified": False,
            "herdr_dispatch_admitted": False,
            "decision": "HOLD",
        })
    pools = sorted({r["quota_pool"] for r in rows if r["quota_pool"]})
    documented_free_pools = sorted({
        r["quota_pool"] for r in rows
        if r["kind"] in {"direct", "client_restricted"}
        and r["free_mechanism"] in {
            "model_zero_text_price", "account_free_plan", "daily_free_allowance",
            "anonymous_public_access", "anonymous_dynamic_catalog_free",
            "community_volunteer_free"
        }
    })
    zero_price_pools = sorted({
        r["quota_pool"] for r in rows
        if r["free_mechanism"] == "model_zero_text_price"
    })
    free_plan_pools = sorted({
        r["quota_pool"] for r in rows
        if r["free_mechanism"] == "account_free_plan"
    })
    allowance_pools = sorted({
        r["quota_pool"] for r in rows
        if r["free_mechanism"] == "daily_free_allowance"
    })
    dev_trial_pools = sorted({
        r["quota_pool"] for r in rows
        if r["free_mechanism"] == "dev_trial_free_endpoint"
    })
    anonymous_pools = sorted({
        r["quota_pool"] for r in rows
        if r["free_mechanism"] == "anonymous_public_access"
    })
    dynamic_free_pools = sorted({
        r["quota_pool"] for r in rows
        if r["free_mechanism"] == "anonymous_dynamic_catalog_free"
    })
    volunteer_pools = sorted({
        r["quota_pool"] for r in rows
        if r["free_mechanism"] == "community_volunteer_free"
    })
    unknown_products = sorted(r["product"] for r in rows if r["kind"] == "unverified")
    aggregator_products = sorted(r["product"] for r in rows if r["kind"] == "aggregator")
    return {
        "schema": 1,
        "mode": "OFFLINE_RESEARCH_ONLY",
        "decision": "HOLD",
        "provider_requests_sent": 0,
        "model_turns_generated": 0,
        "agent_dispatch_authorized": False,
        "declared_quota_group_count": len(pools),
        "declared_quota_groups": pools,
        "public_free_candidate_quota_group_count": len(documented_free_pools),
        "public_free_candidate_quota_groups": documented_free_pools,
        "published_zero_text_rate_groups": zero_price_pools,
        "free_account_plan_groups": free_plan_pools,
        "daily_free_allowance_groups": allowance_pools,
        "development_trial_endpoint_groups": dev_trial_pools,
        "anonymous_public_test_groups": anonymous_pools,
        "anonymous_dynamic_catalog_groups": dynamic_free_pools,
        "community_volunteer_groups": volunteer_pools,
        "account_entitlement_proven_free_groups": [],
        "independently_confirmed_herdr_active_groups": [],
        "unverified_products": unknown_products,
        "aggregator_only_products": aggregator_products,
        "observed_receipts_are_untrusted_claims": True,
        "rejected_claims": rejected,
        "positive_charge_claims_need_independent_review": positive_charge_claims,
        "verified_free_account_quota_pools": 0,
        "independent_inference_verified": False,
        "candidates": detailed,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=Path(__file__).with_name("free_api_candidates.json"))
    parser.add_argument("--receipts", type=Path, nargs="*", default=[])
    parser.add_argument("--router-events", type=Path, nargs="*", default=[])
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    registry = json.loads(args.registry.read_text(encoding="utf-8"))
    output = report(registry, load_claims(args.receipts))
    if args.router_events:
        # In-band import keeps the normal offline path dependency-free.
        from auto_router_herdr_projection import project
        output["auto_router_herdr_claims"] = project(registry, load_claims(args.router_events))
    if args.json:
        print(json.dumps(output, sort_keys=True, indent=2))
    else:
        for item in output["candidates"]:
            print(f"{item['product']:<23} {str(item['model_id']):<40} "
                  f"claims={item['claimed_successes']} admitted=HOLD")
        print(f"declared_quota_groups={output['declared_quota_group_count']} "
              "provider_requests_sent=0 independent_usage_verified=false")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
