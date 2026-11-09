#!/usr/bin/env python3
"""Read-only, privacy-preserving OpenCode session usage evidence.

NEVER reads prompts, credentials, session IDs, URLs or message bodies;
never sends network requests. Local client totals are NOT provider invoices
and lack independently witnessed HERDR session/task binding.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sqlite3
from pathlib import Path

MODEL_RE = re.compile(r"^[a-zA-Z0-9_./:@-]{1,160}$")
KNOWN_OPEN_CODE_ZERO_CANDIDATES = frozenset({
    "big-pickle", "cat-jam-free", "jev-1.13-free", "space-bunny-free"
})
MAX_GROUPS = 512
MAX_VM_OPS = 12_000_000
ALLOWED_AUTH_PRODUCTS = (
    "openrouter", "opencode", "cohere", "groq", "google",
    "google-vertex", "cloudflare", "xai", "mistral", "cerebras", "nvidia",
)


def auth_presence(path: Path | None) -> dict:
    """Return boolean entry presence only; never return auth data or values."""
    result = {
        "auth_source_inspected": False,
        "credential_entry_present": {name: False for name in ALLOWED_AUTH_PRODUCTS},
        "credential_values_disclosed": False,
        "account_entitlement_verified": False,
    }
    if path is None or not path.is_file() or path.is_symlink():
        return result
    if path.stat().st_size > 2 * 1024 * 1024:
        raise ValueError("Oversized local auth document")
    # Read local JSON solely inside the host process; output fixed whitelisted
    # boolean names, never provider names from untrusted JSON or secret values.
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeError):
        return result
    if not isinstance(doc, dict):
        return result
    result["auth_source_inspected"] = True
    result["credential_entry_present"] = {
        name: name in doc and bool(doc[name]) for name in ALLOWED_AUTH_PRODUCTS
    }
    return result


def safe_model(model_blob: str) -> tuple[str, str] | None:
    if not isinstance(model_blob, str) or len(model_blob) > 4096:
        return None
    try:
        obj = json.loads(model_blob)
    except (ValueError, TypeError):
        return None
    if not isinstance(obj, dict):
        return None
    provider, model = obj.get("providerID"), obj.get("id")
    if not isinstance(provider, str) or not isinstance(model, str):
        return None
    if not MODEL_RE.fullmatch(provider) or not MODEL_RE.fullmatch(model):
        return None
    if provider not in {"openrouter", "opencode"}:
        return None
    if provider == "openrouter":
        if not model.endswith(":free") or "~" in model:
            return None
    elif not (model.endswith("-free") or model in KNOWN_OPEN_CODE_ZERO_CANDIDATES):
        return None
    if model == "openrouter/free":
        return None
    return provider, model


def audit(path: Path) -> dict:
    report = {
        "schema": 1, "source": "local_opencode_legacy_session_table",
        "mode": "READ_ONLY_IMMUTABLE_LOCAL_DB",
        "decision": "HOLD",
        "model_requests_sent": 0,
        "agent_dispatch_authorized": False,
        "independently_verified_provider_billing": False,
        "independently_verified_herdr_usage": False,
        "provider_product_scope": "opencode providerID does not identify Zen versus Console",
        "historical_scope": "session history; no fresh inference or account access proven",
        "model_groups": [],
        "free_label_groups": 0,
        "legacy_session_count": 0,
        "herdr_marker_session_count": 0,
        "omnigent_marker_session_count": 0,
    }
    if not path.is_file() or path.is_symlink():
        raise ValueError("Missing DB or symlink is not permitted")
    db_uri = path.resolve().as_uri() + "?mode=ro&immutable=1"
    conn = sqlite3.connect(db_uri, uri=True, timeout=1)
    remaining = MAX_VM_OPS

    def budget() -> int:
        nonlocal remaining
        remaining -= 1000
        return 1 if remaining <= 0 else 0

    try:
        conn.set_progress_handler(budget, 1000)
        conn.execute("PRAGMA query_only = ON")
        required = {"model", "cost", "tokens_input", "tokens_output",
                    "directory", "title", "agent"}
        existing = {row[1] for row in conn.execute("PRAGMA table_info(session)")}
        if not required <= existing:
            raise ValueError("Required legacy session schema unavailable")
        stats = conn.execute("""
          SELECT count(*),
          sum(case when lower(ifnull(directory,char(0))) like ? or
                        lower(ifnull(title,char(0))) like ? or
                        lower(ifnull(agent,char(0))) like ? then 1 else 0 end),
          sum(case when lower(ifnull(directory,char(0))) like ? or
                        lower(ifnull(title,char(0))) like ? or
                        lower(ifnull(agent,char(0))) like ? then 1 else 0 end)
          FROM session
        """, ("%herdr%",)*3 + ("%omnigent%",)*3).fetchone()
        report["legacy_session_count"] = stats[0] or 0
        report["herdr_marker_session_count"] = stats[1] or 0
        report["omnigent_marker_session_count"] = stats[2] or 0
        groups = list(conn.execute("""
          SELECT model, count(*),
                 coalesce(sum(cast(cost as real)),0),
                 coalesce(sum(cast(tokens_input as integer)),0),
                 coalesce(sum(cast(tokens_output as integer)),0)
          FROM session WHERE model IS NOT NULL
          GROUP BY model ORDER BY count(*) DESC LIMIT ?
        """, (MAX_GROUPS + 1,)))
        report["group_inventory_truncated"] = len(groups) > MAX_GROUPS
        if report["group_inventory_truncated"]:
            report["decision"] = "HOLD"
            return report
        totals = {}
        for blob, sessions, cost, tin, tout in groups:
            identity = safe_model(blob)
            if not identity:
                continue
            if not math.isfinite(float(cost)) or float(cost) < 0:
                continue
            if any(x is None or int(x) < 0 for x in (sessions, tin, tout)):
                continue
            row = totals.setdefault(identity, {
                "session_count": 0, "local_client_reported_usd": 0.0,
                "client_reported_input_tokens": 0,
                "client_reported_output_tokens": 0,
            })
            row["session_count"] += sessions
            row["local_client_reported_usd"] += float(cost)
            row["client_reported_input_tokens"] += int(tin)
            row["client_reported_output_tokens"] += int(tout)
        report["model_groups"] = [
            {
                "provider_id": provider,
                "model_id": model,
                "product_scope": "UNRESOLVED_CONSOLE_VS_ZEN" if provider == "opencode"
                                 else "openrouter",
                **{k: (round(v, 6) if k == "local_client_reported_usd" else v)
                   for k, v in value.items()},
                "herdr_attribution_verified": False,
                "provider_zero_charge_verified": False,
            }
            for (provider, model), value in
            sorted(totals.items(), key=lambda x: (-x[1]["session_count"], x[0]))
        ]
        report["free_label_groups"] = len(totals)
        return report
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sqlite", required=True, type=Path)
    parser.add_argument("--auth-json", type=Path,
                        help="Optional local auth file; publish booleans only")
    args = parser.parse_args()
    result = audit(args.sqlite)
    result["auth_presence"] = auth_presence(args.auth_json)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
