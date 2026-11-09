#!/usr/bin/env python3
"""Research-only, fail-closed, cross-process-deduplicated HERDR free-route canaries.

This is NOT a production router or background service. It can only invoke the
existing, source-reviewed, fixed synthetic-prompt canary for OVH, Kilo, Horde.
Never accepts task text, URLs, model names, credentials or arbitrary commands.
Default --plan never writes state or makes provider calls.
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import hashlib
import json
import os
import pathlib
import socket
import stat
from collections import Counter
from typing import Callable

ROUTES = ("ovh", "kilo", "horde")
PRIOR_WITNESS_MODEL_BY_ROUTE = {
    "ovh": "Mistral-Small-3.2-24B-Instruct-2506",
    "kilo": "cohere/north-mini-code:free",
    "horde": "koboldcpp/Llama-3.2-1B-Instruct",
}
PRIOR_WITNESS_ROUTE_IDS = {
    "ovh": "ovh-anonymous",
    "kilo": "kilo-gateway-anonymous",
    "horde": "aihorde-community",
}
DEFAULT_COOLDOWN_DAYS = 1
ZERO = "0" * 64
MAX_JOURNAL = 256 * 1024
SCHEMA = 1
LIVE_STATE_RELATIVE = pathlib.Path(".local/state/herdr-free-research/daily")


class Hold(ValueError):
    """Never automatically repair journal, retry, or reset quota."""


def utc_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def canonical(obj: dict) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def valid_private_dir(parent: pathlib.Path, *, create: bool) -> None:
    if not parent.is_absolute():
        raise Hold("State directory must be absolute")
    if create and not parent.exists():
        # Only create inside an existing, owner-private state root.
        ancestor = parent.parent
        if not ancestor.is_dir() or ancestor.is_symlink():
            raise Hold("Missing or unsafe state parent")
        mode = ancestor.stat()
        if mode.st_uid != os.getuid() or mode.st_mode & 0o077:
            raise Hold("State parent must be user-private")
        parent.mkdir(mode=0o700)
    if parent.exists():
        if parent.is_symlink() or not parent.is_dir():
            raise Hold("Unsafe state directory")
        st = parent.stat()
        if st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise Hold("State directory is not owner-private")


def valid_journal(path: pathlib.Path) -> None:
    if path.is_symlink():
        raise Hold("Refusing symlink journal")
    if not path.exists():
        return
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise Hold("Unsafe receipt file")
    if st.st_size > MAX_JOURNAL:
        raise Hold("Journal oversized")


def receipt_hash(prev: str, entry: dict) -> str:
    return hashlib.sha256(prev.encode("ascii") + b"\n" + canonical(entry)).hexdigest()


def read_journal(path: pathlib.Path) -> list[dict]:
    valid_journal(path)
    if not path.is_file():
        return []
    rows = []
    prev = ZERO
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            if not line.endswith("\n"):
                raise Hold("Torn journal line")
            try:
                obj = json.loads(line, object_pairs_hook=unique_pairs,
                                 parse_constant=bad_constant)
            except (json.JSONDecodeError, ValueError) as exc:
                raise Hold("Unparseable journal") from exc
            if not isinstance(obj, dict) or set(obj) != {"previous", "hash", "event"}:
                raise Hold("Unknown journal envelope")
            event = obj["event"]
            if (not isinstance(event, dict) or set(event) !=
                    {"schema", "route", "kind", "utc_day", "outcome"}
                    or type(event["schema"]) is not int or event["schema"] != SCHEMA
                    or event["route"] not in ROUTES
                    or event["kind"] not in ("start", "result", "prior_observation")
                    or not isinstance(event["outcome"], str)
                    or len(event["outcome"]) > 48
                    or event["kind"] == "start" and event["outcome"] != "pending"
                    or event["kind"] == "prior_observation" and event["outcome"] != "historical_local_witness"
                    or not isinstance(event["utc_day"], str)
                    or len(event["utc_day"]) != 10):
                raise Hold("Invalid receipt schema")
            try:
                if dt.date.fromisoformat(event["utc_day"]).isoformat() != event["utc_day"]:
                    raise ValueError()
            except ValueError as exc:
                raise Hold("Invalid receipt day") from exc
            if obj["previous"] != prev or obj["hash"] != receipt_hash(prev, event):
                raise Hold("Receipt hash chain mismatch")
            prev = obj["hash"]
            rows.append(event)
    # Fail closed if a process died between start and result.
    starts = Counter()
    finishes = Counter()
    for row in rows:
        k = (row["route"], row["utc_day"])
        if row["kind"] == "start":
            starts[k] += 1
        elif row["kind"] == "result":
            finishes[k] += 1
            if finishes[k] > starts[k]:
                raise Hold("Orphan result")
    if any(finishes[k] > starts[k] for k in finishes):
        raise Hold("Malformed journal")
    return rows


def unique_pairs(pairs: list[tuple[str, object]]) -> dict:
    out = {}
    for key, val in pairs:
        if key in out:
            raise ValueError("Duplicate JSON key")
        out[key] = val
    return out


def bad_constant(_name: str) -> None:
    raise ValueError("Nonfinite constant")


def append_event(path: pathlib.Path, event: dict) -> None:
    rows = read_journal(path)
    # A complete chain is checked before each append. No truncation/rotation.
    prev = ZERO
    if path.exists():
        with path.open("rb") as f:
            for line in f:
                prev = json.loads(line)["hash"]
    doc = {"previous": prev, "event": event, "hash": receipt_hash(prev, event)}
    data = canonical(doc) + b"\n"
    if path.exists() and path.stat().st_size + len(data) > MAX_JOURNAL:
        raise Hold("No space in bounded journal")
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, 0o600)
    try:
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)


def plan(rows: list[dict], *, day: str) -> dict:
    starts = Counter(r["route"] for r in rows
                     if r["kind"] in ("start", "prior_observation")
                     and r["utc_day"] == day)
    # Check unresolved starts across ALL days, not just today.
    opened = Counter()
    for row in rows:
        k = (row["route"], row["utc_day"])
        if row["kind"] == "prior_observation":
            continue
        opened[k] += 1 if row["kind"] == "start" else -1
        if opened[k] < 0:
            raise Hold("Unexpected result ordering")
    dangling = {r for (r, _), count in opened.items() if count != 0}
    availability = {
        route: {
            "route": route,
            "utc_day": day,
            "started_today": starts[route],
            "eligible_for_single_synthetic": starts[route] == 0 and route not in dangling,
            "disabled_for_real_tasks": True,
            "quota_cap_per_utc_day": DEFAULT_COOLDOWN_DAYS,
        } for route in ROUTES
    }
    return {
        "schema": SCHEMA,
        "mode": "RESEARCH_ONLY_PUBLIC_SYNTHETIC",
        "day": day,
        "decision": "HOLD",
        "real_tasks_authorized": False,
        "paid_fallback_enabled": False,
        "background_dispatch_enabled": False,
        "route_states": availability,
    }


def import_prior_witness(state: pathlib.Path, witness: dict, *,
                         day: str | None = None) -> dict:
    """One-time consume local daily quotas from historical source research.

    This cannot prove independent invoices or signed custody. Historical
    observations are NOT fabricated start-before-network journal events.
    """
    if not state.is_absolute():
        raise Hold("Absolute state dir required")
    if not isinstance(witness, dict):
        raise Hold("Missing historical witness")
    expected_day = day or utc_now().date().isoformat()
    if (witness.get("schema") != 1 or witness.get("date") != expected_day
            or witness.get("scope") != "RESEARCH_ONLY_ONE_SHOT_SYNTHETIC"
            or witness.get("host") != "destroyer"
            or witness.get("provider_billing_independently_attested") is not False
            or witness.get("production_dispatch_authorized") is not False
            or witness.get("successful_herdr_provider_route_count") != 3
            or witness.get("continuous_multi_provider_use_verified") is not False):
        raise Hold("Prior witness identity or date is not accepted")
    entries = witness.get("successful_model_responses")
    if not isinstance(entries, list) or len(entries) != 3:
        raise Hold("Prior witness must contain exactly three distinct passes")
    aliases = {v: k for k, v in PRIOR_WITNESS_ROUTE_IDS.items()}
    observed_routes = []
    for row in entries:
        if not isinstance(row, dict):
            raise Hold("Malformed historical evidence")
        route = aliases.get(row.get("route"))
        if (route is None or route in observed_routes
                or row.get("model_id") != PRIOR_WITNESS_MODEL_BY_ROUTE[route]
                or row.get("provider_http_status") != 200
                or row.get("nonempty_generated_text") is not True
                or row.get("herdr_broker_receipt_match") is not True
                or row.get("fixed_public_synthetic_prompt") is not True
                or row.get("requests_in_successful_canary") != 1
                or row.get("credential_used") is not False
                or row.get("independent_provider_invoice_attested") is not False):
            raise Hold("Prior witness cannot be treated as a route attempt")
        observed_routes.append(route)
    if set(observed_routes) != set(ROUTES):
        raise Hold("Prior witness route coverage does not match")
    valid_private_dir(state, create=True)
    lock = state / ".lock"
    if lock.is_symlink():
        raise Hold("Unsafe lock")
    fd = os.open(lock, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise Hold("Unsafe lockfile")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise Hold("Concurrent route management") from exc
        path = state / "receipts.jsonl"
        if read_journal(path):
            raise Hold("Historical import allowed only on a fresh journal")
        for route in ROUTES:
            append_event(path, {
                "schema": SCHEMA, "route": route,
                "kind": "prior_observation", "utc_day": expected_day,
                "outcome": "historical_local_witness",
            })
    finally:
        os.close(fd)
    return {"historical_observations_consumed": len(ROUTES), "day": expected_day,
            "independent_provider_billing_verified": False,
            "historical_pre_dispatch_journal_verified": False,
            "background_dispatch_enabled": False, "decision": "HOLD"}


def canary_runner(route: str, binary: pathlib.Path, *, offline: bool) -> dict:
    # These imports are pinned source-controlled canary modules, not plug-ins.
    from herdr_ovh_anonymous_canary import run as ovh
    from herdr_kilo_anonymous_canary import run as kilo
    from herdr_horde_anonymous_canary import run as horde
    routes = {"ovh": ovh, "kilo": kilo, "horde": horde}
    return routes[route](str(binary), offline=offline)


def execute(state: pathlib.Path, binary: pathlib.Path, route: str, *,
            offline: bool = False, runner: Callable | None = None,
            today: str | None = None) -> dict:
    if route not in ROUTES:
        raise Hold("Unrecognized route")
    if not state.is_absolute():
        raise Hold("Absolute state dir required")
    if not offline and runner is None:
        # Physical provider calls require the known persistent single-host
        # quota journal. Separate temporary files may be used for offline
        # physical tests and test-only injected mocked runners, never the
        # real no-credential network transport.
        expected_state = pathlib.Path.home() / LIVE_STATE_RELATIVE
        if socket.gethostname() != "destroyer" or state != expected_state:
            raise Hold("Live provider canaries require Destroyer's pinned persistent research journal")
        if not state.is_dir():
            raise Hold("Live research quota journal has not been explicitly initialized")
    valid_private_dir(state, create=True)
    # A cooperating local lock prevents overlapping read/admit/write.
    lock_path = state / ".lock"
    if lock_path.is_symlink():
        raise Hold("Lock cannot be symlink")
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise Hold("Unsafe lockfile")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise Hold("A concurrent route check is running") from exc
        journal = state / "receipts.jsonl"
        rows = read_journal(journal)
        day = today or utc_now().date().isoformat()
        current = plan(rows, day=day)
        if not current["route_states"][route]["eligible_for_single_synthetic"]:
            raise Hold("Route exhausted today or incomplete attempt; no retry")
        event = {"schema": SCHEMA, "route": route, "kind": "start",
                 "utc_day": day, "outcome": "pending"}
        # CRITICAL: durable start before calling the provider.
        append_event(journal, event)
        outcome = None
        try:
            result = (runner or canary_runner)(route, binary, offline=offline)
            if not isinstance(result, dict):
                raise Hold("Canary returned non-object evidence")
            passed = (result.get("herdr_broker_roundtrip_verified") is True
                      and result.get("broker_messages_accepted") == 1
                      and result.get("production_dispatch_authorized") is False
                      and result.get("credential_used") is False
                      and (offline or (
                          result.get("herdr_attributed") is True
                          and result.get("provider_http_status") == 200
                          and result.get("model_response_received") is True
                          and result.get("exact_answer_passed") is True
                          and result.get("provider_requests_sent") == 1
                          and (route != "kilo" or (
                              result.get("gateway_self_reported_zero_charge") is True
                              and result.get("gateway_model_identity_matched") is True)))))
            outcome = "mock_pass" if passed and offline else "canary_pass" if passed else "held_or_failed"
        except BaseException:
            outcome = "runner_exception"
            # We must publish the terminal failure before propagating.
            append_event(journal, {**event, "kind": "result", "outcome": outcome})
            raise
        append_event(journal, {**event, "kind": "result", "outcome": outcome})
        return {"route": route, "utc_day": day,
                "synthetic_result": outcome, "decision": "HOLD",
                "production_dispatch_authorized": False,
                "provider_requests_sent": 0 if offline else int(result.get("provider_requests_sent", 0)),
                "herdr_attributed": not offline and outcome == "canary_pass",
                "durable_start_and_terminal_recorded": True}
    finally:
        os.close(fd)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", required=True, type=pathlib.Path)
    parser.add_argument("--plan", action="store_true", help="Read-only by default")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--offline", action="store_true",
                        help="Use mocked broker responses with zero provider traffic")
    parser.add_argument("--herdr", type=pathlib.Path)
    parser.add_argument("--route", choices=ROUTES)
    parser.add_argument("--import-prior-witness", type=pathlib.Path,
                        help="Explicitly initialize a fresh journal with historical route observations only")
    args = parser.parse_args()
    if args.import_prior_witness:
        if args.execute or args.offline or args.route or args.herdr:
            raise SystemExit("HOLD: historical import cannot dispatch")
        src = args.import_prior_witness
        if not src.is_file() or src.is_symlink() or src.stat().st_size > 20_000:
            raise SystemExit("HOLD: missing, unsafe or oversized historical evidence")
        evidence = json.loads(src.read_text(encoding="utf-8"),
                              object_pairs_hook=unique_pairs, parse_constant=bad_constant)
        print(json.dumps(import_prior_witness(args.state, evidence), indent=2, sort_keys=True))
        return 0
    if args.execute:
        if not args.route or not args.herdr:
            raise SystemExit("HOLD: exact route and HERDR binary required")
        result = execute(args.state, args.herdr, args.route, offline=args.offline)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0 if result["synthetic_result"] in ("mock_pass", "canary_pass") else 2
    # No mutation, no service calls, and no network access by default.
    valid_private_dir(args.state, create=False)
    result = plan(read_journal(args.state / "receipts.jsonl"), day=utc_now().date().isoformat())
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
