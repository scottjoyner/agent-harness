#!/usr/bin/env python3
"""HERDR offline exact-model AF_UNIX shadow. NEVER forwards cloud traffic.

An accountable real broker needs distinct peer/lease authority and independently
proved vendor quota/billing before its first provider request. This fixture only
shows that a strictly confined worker can query a candidate inventory.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
from pathlib import Path

from free_api_readiness import validate_registry, _unique_pairs, _reject_constant

MAX_BYTES = 1536
DENIED = {"status": "denied", "model_egress_authorized": False,
          "agent_dispatch_authorized": False}
GUEST_CODE = r'''
import errno,json,os,socket,sys
from pathlib import Path
endpoint,secret=sys.argv[1:]
items=[
 {"schema":1,"op":"candidate","product":"cohere-direct","model_id":"north-mini-code-1.0"},
 {"schema":1,"op":"candidate","product":"opencode-console","model_id":"glm-5.3-flash-free"},
 {"schema":1,"op":"candidate","product":"openrouter","model_id":"openrouter/free"},
 {"schema":1,"op":"dispatch","product":"cohere-direct","model_id":"north-mini-code-1.0"},
 {"schema":1,"op":"candidate","product":"9router","model_id":"proxy/alias"},
]
results=[]
for request in items:
 with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as conn:
  conn.settimeout(3)
  conn.connect(endpoint)
  conn.sendall((json.dumps(request)+"\n").encode())
  conn.shutdown(socket.SHUT_WR)
  parts=[]
  while True:
   data=conn.recv(4096)
   if not data: break
   parts.append(data)
  results.append(json.loads(b"".join(parts)))
with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as s:
 s.settimeout(1)
 network_denied=s.connect_ex(("192.0.2.1",443)) in (errno.ENETUNREACH,errno.EHOSTUNREACH,errno.ENETDOWN)
values={}
for line in Path("/proc/self/status").read_text().splitlines():
 if ":" in line:
  k,v=line.split(":",1)
  values[k]=v.strip()
processes=[p for p in Path("/proc").iterdir() if p.name.isdecimal()]
privilege_isolated=(int(values.get("CapEff","1"),16)==0 and
 values.get("NoNewPrivs")=="1" and os.getpid()<=5 and len(processes)<=5)
passed=(all(x.get("agent_dispatch_authorized") is False and
            x.get("model_egress_authorized") is False for x in results)
        and all(x.get("status")=="candidate_hold" for x in results[:2])
        and all(x.get("status")=="denied" for x in results[2:])
        and results[0].get("quota_pool")=="cohere-direct-trial"
        and results[1].get("client")=="opencode")
print(json.dumps({"synthetic_candidate_exchange_passed":passed,
 "direct_network_denied":network_denied,
 "process_privileges_isolated":privilege_isolated,
 "private_host_secret_unreadable":not Path(secret).exists(),
 "real_model_turns":0,"provider_requests_forwarded":0}))
'''


def decide(request: object, registry: dict, *, peer_uid: int | None,
           expected_uid: int) -> dict:
    """Return public candidate metadata ONLY, never an admission decision."""
    if peer_uid != expected_uid or not isinstance(request, dict):
        return dict(DENIED)
    if set(request) != {"schema", "op", "product", "model_id"}:
        return dict(DENIED)
    if type(request["schema"]) is not int or request["schema"] != 1:
        return dict(DENIED)
    if request["op"] != "candidate":
        return dict(DENIED)
    product, model = request["product"], request["model_id"]
    if not isinstance(product, str) or not isinstance(model, str):
        return dict(DENIED)
    if len(product) > 80 or len(model) > 160:
        return dict(DENIED)
    for row in validate_registry(registry):
        if (row["product"], row["model_id"]) == (product, model):
            if row["kind"] not in {"direct", "client_restricted"}:
                break
            return {
                "status": "candidate_hold",
                "product": product, "model_id": model,
                "quota_pool": row["quota_pool"],
                "mechanism": row["free_mechanism"],
                "client": row["client"],
                "account_entitlement_verified": False,
                "free_billing_verified": False,
                "independent_lease_verified": False,
                "model_egress_authorized": False,
                "agent_dispatch_authorized": False,
            }
    return dict(DENIED)


def pending_canary_matrix(registry: dict) -> dict:
    """One exact-model candidate per declared independent quota group.

    This is an operator handoff, never a request queue, credential entitlement
    verifier, authorization, or proof that a single API was invoked.
    """
    rows = validate_registry(registry)
    entries = []
    used = set()
    for row in rows:
        if row["kind"] not in {"direct", "client_restricted"}:
            continue
        pool = row["quota_pool"]
        if pool in used:
            continue
        used.add(pool)
        entries.append({
            "product": row["product"],
            "model_id": row["model_id"],
            "client": row["client"],
            "quota_pool": pool,
            "mechanism": row["free_mechanism"],
            "account_entitlement_verified": False,
            "zero_charge_verified": False,
            "privacy_approved": False,
            "independent_execution_custody_verified": False,
            "decision": "HOLD",
            "next_check": "Independent account plan/quota/billing and privacy witness",
        })
    return {
        "schema": 1,
        "mode": "RESEARCH_ONLY_DO_NOT_DISPATCH",
        "candidate_quota_group_count": len(entries),
        "model_requests_sent": 0,
        "agent_dispatch_authorized": False,
        "decision": "HOLD",
        "canaries": entries,
    }


def physical(registry: dict) -> dict:
    """Five fixed, synthetic AF_UNIX exchanges inside strictly isolated bwrap."""
    validate_registry(registry)
    result = {
        "mode": "synthetic_deny_only", "candidate_exchange_passed": False,
        "host_private_data_denied": False, "direct_network_denied": False,
        "process_privileges_isolated": False,
        "peer_uid_observed": False, "independent_peer_identity_verified": False,
        "provider_requests_forwarded": 0, "model_egress_authorized": False,
        "agent_dispatch_authorized": False, "errors": [],
    }
    bwrap = shutil.which("bwrap")
    if not bwrap:
        result["errors"].append("bwrap absent")
        return result
    with tempfile.TemporaryDirectory(prefix="herdr-free-shadow-") as scratch:
        home = Path(scratch)
        work, broker, guard = (home/x for x in ("work", "broker", "guard"))
        for folder in (work, broker, guard):
            folder.mkdir(mode=0o700)
        secret = guard/"noncredential-sentinel"
        secret.write_text("SYNTHETIC_ONLY", encoding="utf-8")
        path = broker/"shadow.sock"
        ready = threading.Event()
        observed = {"peers_ok": True, "count": 0}

        def server() -> None:
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as srv:
                    srv.bind(str(path))
                    os.chmod(path, 0o600)
                    srv.listen(5)
                    srv.settimeout(9)
                    ready.set()
                    for _ in range(5):
                        with srv.accept()[0] as conn:
                            conn.settimeout(3)
                            cred = conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
                            _pid, uid, _gid = struct.unpack("3i", cred)
                            observed["peers_ok"] &= uid == os.getuid()
                            payload = b""
                            while len(payload) <= MAX_BYTES:
                                block = conn.recv(512)
                                if not block:
                                    break
                                payload += block
                            try:
                                obj = (json.loads(payload, object_pairs_hook=_unique_pairs,
                                                  parse_constant=_reject_constant)
                                       if len(payload) <= MAX_BYTES else None)
                            except (ValueError, UnicodeDecodeError):
                                obj = None
                            reply = decide(obj, registry, peer_uid=uid,
                                           expected_uid=os.getuid())
                            conn.sendall((json.dumps(reply, sort_keys=True)+"\n").encode())
                            observed["count"] += 1
            except Exception:
                observed["error"] = "broker_synthetic_failure"
                ready.set()

        worker = threading.Thread(target=server, daemon=True)
        worker.start()
        if not ready.wait(3) or observed.get("error"):
            result["errors"].append("broker_unavailable")
            return result
        cmd = [bwrap, "--unshare-user", "--unshare-pid", "--unshare-net",
               "--unshare-ipc", "--unshare-uts", "--die-with-parent",
               "--new-session", "--clearenv", "--cap-drop", "ALL",
               "--dir", "/usr", "--ro-bind", "/usr", "/usr",
               "--symlink", "usr/bin", "/bin", "--symlink", "usr/lib", "/lib",
               "--symlink", "usr/lib64", "/lib64", "--dev", "/dev",
               "--proc", "/proc", "--tmpfs", "/tmp", "--dir", "/workspace",
               "--bind", str(work), "/workspace", "--dir", "/run",
               "--dir", "/run/herdr", "--ro-bind", str(broker), "/run/herdr",
               "--setenv", "HOME", "/workspace",
               "--setenv", "PATH", "/usr/bin:/bin",
               "--", "/usr/bin/python3", "-B", "-c", GUEST_CODE,
               "/run/herdr/shadow.sock", str(secret)]
        try:
            completed = subprocess.run(cmd, stdin=subprocess.DEVNULL,
                                       capture_output=True, text=True, timeout=15)
        except (OSError, subprocess.TimeoutExpired):
            result["errors"].append("sandbox_failure_or_timeout")
            return result
        worker.join(timeout=9)
        try:
            guest = json.loads(completed.stdout)
        except ValueError:
            guest = {}
        result["peer_uid_observed"] = bool(observed["peers_ok"] and observed["count"] == 5)
        result["host_private_data_denied"] = (guest.get("private_host_secret_unreadable") is True
                                              and secret.read_text() == "SYNTHETIC_ONLY")
        result["direct_network_denied"] = guest.get("direct_network_denied") is True
        result["process_privileges_isolated"] = guest.get("process_privileges_isolated") is True
        result["candidate_exchange_passed"] = (
            completed.returncode == 0 and guest.get("synthetic_candidate_exchange_passed") is True
            and result["peer_uid_observed"] and result["host_private_data_denied"]
            and result["direct_network_denied"] and result["process_privileges_isolated"]
            and "error" not in observed)
        if not result["candidate_exchange_passed"]:
            result["errors"].append("candidate_denial_or_isolation_check_failed")
    return result


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=Path(__file__).with_name("free_api_candidates.json"))
    parser.add_argument("--pending-canaries", action="store_true",
                        help="Print seven HOLD-only candidate groups without any provider traffic")
    args = parser.parse_args()
    registry = json.loads(args.registry.read_text(encoding="utf-8"))
    if args.pending_canaries:
        result = pending_canary_matrix(registry)
        print(json.dumps(result, sort_keys=True, indent=2))
        raise SystemExit(0)
    result = physical(registry)
    print(json.dumps(result, sort_keys=True, indent=2))
    raise SystemExit(0 if result["candidate_exchange_passed"] else 2)
