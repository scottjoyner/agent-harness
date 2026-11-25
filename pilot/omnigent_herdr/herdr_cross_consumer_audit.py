#!/usr/bin/env python3
"""Privacy-limited, read-only HERDR and 9router free-use reconciliation.

Neither ledger proves vendor billing, global quota exclusivity, nor
provider-side usage custody. This audit cannot send an inference request.
"""
from __future__ import annotations

import argparse
from collections import Counter
import datetime as dt
import json
import os
from pathlib import Path
import re
import stat
import sys

ROUTES = ("kilo", "ovh", "horde", "blockrun")
LOCAL_ROUTES = ("deathstar",)
PLAN_ROUTES = set(ROUTES + LOCAL_ROUTES)
SOURCE_MAX = 40 * 1024 * 1024
MAX_LINE_BYTES = 256 * 1024
MAX_JSON_BYTES = 256 * 1024
ISO_UTC = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z$")
STATES = {"success", "error", "failed", "timeout", "skipped"}


class Hold(ValueError):
    """Fail closed without attempting to repair original records."""


def parse_time(raw: str) -> dt.datetime:
    if not isinstance(raw, str) or not ISO_UTC.fullmatch(raw):
        raise Hold("Invalid 9router UTC timestamp")
    try:
        timestamp = dt.datetime.fromisoformat(raw[:-1] + "+00:00")
    except ValueError as exc:
        raise Hold("Unparseable timestamp") from exc
    if timestamp.strftime("%Y-%m-%dT%H:%M:%S") != raw[:19]:
        raise Hold("Noncanonical timestamp")
    return timestamp


def load_router_events(path: Path, *, now: dt.datetime) -> dict:
    if now.tzinfo is None or now.utcoffset() != dt.timedelta():
        raise Hold("The audit clock must be timezone-aware UTC")
    if path.is_symlink() or not path.is_file():
        raise Hold("9router receipt source missing or symlink")
    st = path.stat()
    if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_uid != os.getuid()
            or st.st_size > SOURCE_MAX or st.st_mode & 0o077):
        raise Hold("Unsafe 9router receipt file")
    totals = Counter()
    attempts_today = Counter()
    attempts_24h = Counter()
    successes_today = Counter()
    unresolved = Counter()
    latest = {}
    latest_any = None
    count = 0
    expected_end = now.date().isoformat()
    started: dict[tuple[str, str], dt.datetime] = {}
    finished: dict[tuple[str, str], tuple[dt.datetime, bool]] = {}
    with path.open("rb") as f:
        for rawline in f:
            count += 1
            if len(rawline) > MAX_LINE_BYTES or not rawline.endswith(b"\n"):
                raise Hold("Oversized or torn receipt line")
            try:
                row = json.loads(rawline, object_pairs_hook=unique_pairs,
                                 parse_constant=reject_constant)
            except (ValueError, UnicodeError, json.JSONDecodeError) as exc:
                raise Hold("Unparseable 9router evidence line") from exc
            if not isinstance(row, dict):
                raise Hold("Unknown 9router receipt root")
            if row.get("kind") not in ("model-attempt-start", "model-attempt"):
                continue
            provider = row.get("provider")
            if provider not in ROUTES:
                continue
            identity = row.get("attemptId")
            if (not isinstance(identity, str) or not 1 <= len(identity) <= 160
                    or not identity.isascii() or any(ch.isspace() for ch in identity)):
                raise Hold("Missing or unsafe attempt identity")
            instant = parse_time(row.get("timestamp"))
            if instant > now + dt.timedelta(minutes=5):
                raise Hold("Future-dated provider usage evidence")
            key = (provider, identity)
            kind = row["kind"]
            if kind == "model-attempt-start":
                if key in started:
                    raise Hold("Duplicate attempt-start identity")
                started[key] = instant
            else:
                if key in finished:
                    raise Hold("Duplicate model-attempt result")
                if key not in started:
                    raise Hold("Result precedes observed provider start")
                if instant < started[key]:
                    raise Hold("Provider result timestamp precedes start")
                status = row.get("status")
                if not isinstance(status, str) or status not in STATES:
                    raise Hold("Unknown provider terminal status")
                finished[key] = (instant, status == "success")
    # Count starts, not successful completions, so an interrupted request
    # cannot appear to consume zero quota.
    if set(finished) - set(started):
        raise Hold("Orphan provider result without observed start")
    for (provider, identity), instant in started.items():
        totals[provider] += 1
        timestamp = instant.isoformat().replace("+00:00", "Z")
        if timestamp > latest.get(provider, ""):
            latest[provider] = timestamp
        if latest_any is None or timestamp > latest_any:
            latest_any = timestamp
        if instant.date().isoformat() == expected_end:
            attempts_today[provider] += 1
            if key_was_successful((provider, identity), finished):
                successes_today[provider] += 1
        if now - dt.timedelta(hours=24) <= instant <= now:
            attempts_24h[provider] += 1
        if (provider, identity) not in finished:
            unresolved[provider] += 1
    return {
        "schema": 1,
        "source": "9router_local_receipts_model_attempt",
        "read_only": True,
        "raw_receipt_line_count": count,
        "unparseable_source_lines": 0,
        "latest_known_free_provider_event_utc": latest_any,
        "unpaired_inflight_attempts": sum(unresolved.values()),
        "routes": {
            route: {
                "provider": route,
                "total_attempts_in_source": totals[route],
                "attempts_today_utc": attempts_today[route],
                "attempts_last_24h": attempts_24h[route],
                "successes_today_utc": successes_today[route],
                "unpaired_inflight_attempts": unresolved[route],
                "latest_attempt_utc": latest.get(route),
                "vendor_bill_verified": False,
                "signed_provider_receipt_verified": False,
            } for route in ROUTES
        },
    }


def key_was_successful(identity: tuple[str, str],
                       finished: dict[tuple[str, str], tuple[dt.datetime, bool]]) -> bool:
    row = finished.get(identity)
    return row is not None and row[1] is True


def unique_pairs(items: list[tuple[str, object]]) -> dict:
    d = {}
    for key, value in items:
        if key in d:
            raise ValueError("Duplicate JSON field")
        d[key] = value
    return d


def reject_constant(_val: str) -> None:
    raise ValueError("Nonfinite constant")


def reconcile(router: dict, herdr: dict, *, now: dt.datetime) -> dict:
    day = now.date().isoformat()
    if (not isinstance(herdr, dict)
            or herdr.get("mode") != "RESEARCH_ONLY_PUBLIC_SYNTHETIC"
            or herdr.get("decision") != "HOLD"
            or herdr.get("day") != day
            or herdr.get("real_tasks_authorized") is not False
            or herdr.get("paid_fallback_enabled") is not False
            or herdr.get("background_dispatch_enabled") is not False
            or not isinstance(herdr.get("route_states"), dict)
            or set(herdr["route_states"]) != PLAN_ROUTES):
        raise Hold("Missing, stale or untrusted HERDR research plan")
    if router.get("source") != "9router_local_receipts_model_attempt" or set(router.get("routes", {})) != set(ROUTES):
        raise Hold("Missing or wrongly scoped router source")
    details = []
    for route in ROUTES:
        r = router["routes"][route]
        h = herdr["route_states"][route]
        if (h.get("route") != route or h.get("utc_day") != day
                or h.get("disabled_for_real_tasks") is not True
                or type(h.get("eligible_for_single_synthetic")) is not bool
                or type(h.get("started_today")) is not int
                or type(r.get("attempts_today_utc")) is not int):
            raise Hold("Untrusted route source")
        details.append({
            "route": route,
            "herdr_local_started_or_observed_today": h["started_today"],
            "herdr_local_allowance_available": h["eligible_for_single_synthetic"],
            "other_router_attempts_today": r["attempts_today_utc"],
            "other_router_attempts_last_24h": r["attempts_last_24h"],
            "existing_9router_successes_today": r["successes_today_utc"],
            "other_router_latest_attempt_utc": r["latest_attempt_utc"],
            "combined_observed_attempts_today_minimum":
                h["started_today"] + r["attempts_today_utc"],
            "global_upstream_quota_available": "UNKNOWN",
            "shared_ip_identity_verified": False,
            "external_account_billing_verified": False,
            "continuous_herdr_route_active": False,
            "production_dispatch_authorized": False,
            "decision": "HOLD",
        })
    local = herdr["route_states"]["deathstar"]
    if (local.get("route") != "deathstar"
            or local.get("utc_day") != day
            or local.get("disabled_for_real_tasks") is not True
            or type(local.get("eligible_for_single_synthetic")) is not bool
            or type(local.get("started_today")) is not int):
        raise Hold("Missing or malformed local research route")
    local_detail = {
        "route": "deathstar",
        "endpoint": "deathstar_localhost_ollama",
        "third_party_cloud_quota": "NOT_APPLICABLE",
        "herdr_local_started_or_observed_today": local["started_today"],
        "herdr_local_allowance_available": local["eligible_for_single_synthetic"],
        "local_model_quality": "ONE_SYNTHETIC_EXACT_ANSWER_OBSERVED",
        "continuous_herdr_route_active": False,
        "production_dispatch_authorized": False,
        "decision": "HOLD",
    }
    return {
        "schema": 1,
        "mode": "CROSS_CONSUMER_OBSERVATION_ONLY",
        "as_of_utc": now.isoformat().replace("+00:00", "Z"),
        "producer_source": "9router_user_local_receipts",
        "herdr_source": "destroyer_local_plan",
        "observed_route_count": len(details) + 1,
        "external_route_count": len(details),
        "local_route_count": len(LOCAL_ROUTES),
        "provider_requests_sent": 0,
        "production_dispatch_authorized": False,
        "unattended_dispatch_authorized": False,
        "independent_billing_witness": False,
        "cross_host_shared_quota_reservation": False,
        "unpaired_9router_inflight_attempts": router["unpaired_inflight_attempts"],
        "decision": "HOLD",
        "routes": details,
        "local_routes": [local_detail],
    }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--9router-receipts", required=True, type=Path)
    p.add_argument("--herdr-plan", default="-", help="Sanitized HERDR plan JSON file or stdin")
    args = p.parse_args()
    clock = dt.datetime.now(dt.timezone.utc)
    if args.herdr_plan == "-":
        data = sys.stdin.buffer.read(MAX_JSON_BYTES + 1)
    else:
        path = Path(args.herdr_plan)
        if not path.is_file() or path.is_symlink() or path.stat().st_size > MAX_JSON_BYTES:
            raise Hold("Invalid HERDR plan file")
        data = path.read_bytes()
    if len(data) > MAX_JSON_BYTES:
        raise Hold("HERDR plan too large")
    plan = json.loads(data, object_pairs_hook=unique_pairs, parse_constant=reject_constant)
    router = load_router_events(args.__dict__["9router_receipts"], now=clock)
    result = reconcile(router, plan, now=clock)
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
