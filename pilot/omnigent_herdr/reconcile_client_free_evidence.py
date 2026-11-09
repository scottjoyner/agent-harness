#!/usr/bin/env python3
"""Join free-provider candidates to a sanitized local OpenCode observation.

For planning only. No authenticated APIs, inference or route activation.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from free_api_readiness import validate_registry

AUTH_NAME = {
    "cohere-direct": "cohere",
    "groq-direct": "groq",
    "gemini-direct": "google",
    "cloudflare-workers-ai": "cloudflare",
    "openrouter": "openrouter",
    "opencode-console": "opencode",
    "opencode-zen": "opencode",
    "nvidia-build": "nvidia",
    "ovh-anonymous": None,
    "blockrun-anonymous": None,
    "aihorde-community": None,
}
MAX_OBSERVATION_BYTES = 1_000_000


def reconcile(registry: dict, observed: dict) -> dict:
    rows = validate_registry(registry)
    if (not isinstance(observed, dict) or
        observed.get("source") != "local_opencode_legacy_session_table" or
        observed.get("decision") != "HOLD" or
        observed.get("independently_verified_herdr_usage") is not False or
        observed.get("independently_verified_provider_billing") is not False):
        raise ValueError("Untrusted or differently scoped source")
    if observed.get("group_inventory_truncated") is not False:
        raise ValueError("Missing or truncated model group inventory; cannot reconcile")
    auth = observed.get("auth_presence", {})
    auth_entries = auth.get("credential_entry_present", {})
    auth_inspected = auth.get("auth_source_inspected") is True
    pool_counts = Counter()
    exact_counts = Counter()
    ambiguous_opencode = Counter()
    for item in observed.get("model_groups", []):
        if not isinstance(item, dict):
            raise ValueError("Malformed model observation")
        provider, model, count = (item.get(x) for x in (
            "provider_id", "model_id", "session_count"))
        if (not isinstance(provider, str) or not isinstance(model, str)
                or type(count) is not int or count < 0):
            raise ValueError("Invalid source model/count")
        if provider == "openrouter":
            pool_counts["openrouter"] += count
            exact_counts[(provider, model)] += count
        elif provider == "opencode":
            # opencode provider ID cannot distinguish Zen from Console.
            ambiguous_opencode[model] += count
    candidates = []
    seen_pools = set()
    for row in rows:
        if row["kind"] not in ("direct", "client_restricted"):
            continue
        pool = row["quota_pool"]
        if pool in seen_pools:
            continue
        seen_pools.add(pool)
        product, model = row["product"], row["model_id"]
        configured = auth_entries.get(AUTH_NAME[product]) if auth_inspected else None
        if product == "openrouter":
            observed_sessions = pool_counts["openrouter"]
            exact_sessions = exact_counts[("openrouter", model)]
            scope = "openrouter_exact_client_history_not_herdr"
        elif product.startswith("opencode-"):
            observed_sessions = sum(ambiguous_opencode.values())
            exact_sessions = None  # never assign to Console or Zen
            scope = "opencode_product_unresolved_console_vs_zen"
        else:
            observed_sessions = None
            exact_sessions = None
            scope = "provider_not_scanned_by_local_client_observer"
        candidates.append({
            "product": product, "model_id": model, "quota_pool": pool,
            "free_mechanism": row["free_mechanism"],
            "credential_entry_present": configured,
            "related_client_sessions": observed_sessions,
            "exact_product_model_sessions": exact_sessions,
            "observation_scope": scope,
            "herdr_usage_verified": False,
            "provider_billing_verified_zero": False,
            "account_free_entitlement_verified": False,
            "admitted": False,
            "decision": "HOLD",
        })
    return {
        "schema": 1, "mode": "OFFLINE_CANDIDATE_JOIN",
        "decision": "HOLD", "provider_requests_sent": 0,
        "agent_dispatch_authorized": False,
        "independently_verified_herdr_usage": False,
        "quota_group_count": len(candidates),
        "source_has_herdr_session_markers": bool(
            observed.get("herdr_marker_session_count") or
            observed.get("omnigent_marker_session_count")),
        "candidate_quota_groups": candidates,
        "important": "Local client history and credential presence are not entitlement, billing, product identity or HERDR dispatch",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=Path(__file__).with_name("free_api_candidates.json"))
    parser.add_argument("--observation", required=True, help="Sanitized observer JSON filename or - for stdin")
    args = parser.parse_args()
    registry = json.loads(args.registry.read_text(encoding="utf-8"))
    if args.observation == "-":
        content = sys.stdin.read(MAX_OBSERVATION_BYTES + 1)
    else:
        path = Path(args.observation)
        if not path.is_file() or path.is_symlink() or path.stat().st_size > MAX_OBSERVATION_BYTES:
            raise ValueError("Observation path invalid")
        content = path.read_text(encoding="utf-8")
    if len(content) > MAX_OBSERVATION_BYTES:
        raise ValueError("Oversized observation")
    print(json.dumps(reconcile(registry, json.loads(content)), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
