#!/usr/bin/env python3
"""Offline projection of Auto-Router execution event *claims* to HERDR.

Reads only user-supplied JSONL. Neither this parser nor source labels establish
independent provider custody, billability, account entitlement or dispatch.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from free_api_readiness import load_claims, validate_registry

ALLOWED_AGENTS = frozenset(("herdr", "omnigent-herdr"))
COMPLETE_EVENT = "router.execution_stage.completed"


def project(registry: dict, events: list[dict]) -> dict:
    candidates = validate_registry(registry)
    valid = {
        (r["product"], r["model_id"]): r
        for r in candidates if r["kind"] == "direct"  # Console requires separate OpenCode-owned receipt
    }
    seen = set()
    counts = Counter()
    failures = Counter()
    for event in events:
        if not isinstance(event, dict) or event.get("event_type") != COMPLETE_EVENT:
            failures["event_type"] += 1
            continue
        payload = event.get("payload")
        if not isinstance(payload, dict):
            failures["schema"] += 1
            continue
        agent = payload.get("agent")
        if not isinstance(agent, str) or agent not in ALLOWED_AGENTS:
            failures["agent"] += 1
            continue
        provider, model = payload.get("provider_id"), payload.get("provider_model")
        if not isinstance(provider, str) or not isinstance(model, str):
            failures["exact_model"] += 1
            continue
        identity = (provider, model)
        if identity not in valid:
            failures["exact_model"] += 1
            continue
        if payload.get("stage") != "final" or payload.get("status") != "completed":
            failures["stage"] += 1
            continue
        code = payload.get("status_code")
        if type(code) is not int or not (200 <= code < 300):
            failures["http_status"] += 1
            continue
        if payload.get("token_usage_source") != "provider_reported":
            failures["usage_source"] += 1
            continue
        used = [payload.get(x) for x in ("input_tokens", "output_tokens", "total_tokens")]
        if any(type(x) is not int or x < 0 for x in used) or used[1] <= 0 or used[2] < sum(used[:2]):
            failures["usage_values"] += 1
            continue
        ids = [payload.get(x) for x in ("request_id", "agent_run_id", "correlation_id")]
        if any(not isinstance(x, str) or not 1 <= len(x) <= 256 for x in ids):
            failures["attribution"] += 1
            continue
        unique = (ids[0], ids[1], *identity)
        if unique in seen:
            failures["duplicate"] += 1
            continue
        seen.add(unique)
        counts[identity] += 1
    return {
        "schema": 1,
        "mode": "OFFLINE_AUTO_ROUTER_EVENT_CLAIMS",
        "input_event_count": len(events),
        "accepted_local_event_claims": sum(counts.values()),
        "rejected_event_claims": sum(failures.values()),
        "rejection_counts": dict(sorted(failures.items())),
        "reported_by_exact_model": [
            {"product": p, "model_id": m, "local_reported_completions": counts[p, m]}
            for p, m in valid
        ],
        "provider_requests_sent": 0,
        "herdr_agent_process_witnessed": False,
        "independent_source_custody_verified": False,
        "provider_billing_verified_zero": False,
        "account_free_entitlement_verified": False,
        "dispatch_authorized": False,
        "decision": "HOLD",
        "warning": "Route events are source-reported, not independent provider or billing receipts",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=Path(__file__).with_name("free_api_candidates.json"))
    parser.add_argument("--events", type=Path, nargs="*", default=[])
    args = parser.parse_args()
    out = project(json.loads(args.registry.read_text(encoding="utf-8")), load_claims(args.events))
    print(json.dumps(out, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
