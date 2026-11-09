#!/usr/bin/env python3
"""Opt-in, networkless native HERDR -> OpenCode agent acceptance on Destroyer.

This does NOT use an API, account credentials, real repositories, prompts,
external networks, production services, or production admission authority.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import socket
import subprocess
import tempfile
from pathlib import Path

HERDR_SHA = "2a02fed16beb651ef006e1d43f048f652ca4dc58ad053cd2d44450563d5c54b7"
OPENCODE_SHA = "9ca0b9953d49997601655e54f846a3efa464f237e47c6f1b04716d0f2e64c4c2"
SCRIPT_SHA = "7dd79760d219e49623aa8fec3ea7792e36d797a56fb80fa7de82e870f2665179"
MAX_SOURCE_BYTES = 256 * 1024 * 1024
PASS_MARKERS = (
    "SANDBOX_PRE_GATE_PASS",
    "NAMED_SOCKET_PANE_COUNT=1",
    "NAMED_SERVER_RUNNING True",
    "PANE_RUN_CLI_EXIT_SUCCESS True",
    "OPENCODE_BINARY_VERSION_OBSERVED True",
    "SANDBOX_EXTERNAL_REQUESTS_AUTHORIZED=False",
    "AGENT_START_RC 0 AGENT_LIST_RC 0",
    "HERDR_MANAGED_OPENCODE_AGENT_LISTED True",
)


def sha_matches(path: Path, expected: str) -> bool:
    if not path.is_file() or path.is_symlink():
        return False
    if path.stat().st_size > MAX_SOURCE_BYTES:
        return False
    hashed = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            hashed.update(block)
    return hashed.hexdigest() == expected


def build_command(bwrap: str, *, workspace: Path, herdr: Path,
                  opencode: Path, guest: Path) -> list[str]:
    """Build an allowlisted guest without any host home or internet stack."""
    return [
        bwrap, "--unshare-user", "--unshare-pid", "--unshare-net",
        "--unshare-uts", "--unshare-ipc", "--die-with-parent",
        "--new-session", "--clearenv", "--cap-drop", "ALL",
        "--dir", "/usr", "--ro-bind", "/usr", "/usr",
        "--symlink", "usr/bin", "/bin", "--symlink", "usr/lib", "/lib",
        "--symlink", "usr/lib64", "/lib64",
        "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",
        "--dir", "/workspace", "--bind", str(workspace), "/workspace",
        "--dir", "/app",
        "--ro-bind", str(herdr), "/app/herdr",
        "--ro-bind", str(opencode), "/app/opencode",
        "--ro-bind", str(guest), "/app/probe.sh",
        "--setenv", "HOME", "/workspace",
        "--setenv", "PATH", "/app:/usr/bin:/bin",
        "--setenv", "TERM", "xterm", "--setenv", "SHELL", "/bin/bash",
        "--chdir", "/workspace",
        "--", "/bin/bash", "/app/probe.sh",
    ]


def validate_output(output: str) -> bool:
    lines = set(output.splitlines())
    return all(marker in lines for marker in PASS_MARKERS)


def run_canary(*, herdr: Path, opencode: Path, guest: Path,
               hostname=socket.gethostname, which=shutil.which,
               runner=subprocess.run) -> dict:
    report = {
        "schema": 1, "mode": "SYNTHETIC_NETWORK_DENIED_NATIVE_AGENT",
        "observed_host": hostname(),
        "herdr_native_agent_managed": False,
        "open_code_inference_completed": False,
        "provider_requests_forwarded": 0,
        "account_entitlement_verified": False,
        "provider_billing_verified_zero": False,
        "independent_peer_lease_verified": False,
        "agent_dispatch_authorized": False,
        "model_egress_authorized": False,
        "decision": "HOLD", "error_code": None,
    }
    if report["observed_host"] != "destroyer":
        report["error_code"] = "wrong_host"
        return report
    if (not sha_matches(herdr, HERDR_SHA)
            or not sha_matches(opencode, OPENCODE_SHA)
            or not sha_matches(guest, SCRIPT_SHA)):
        report["error_code"] = "source_identity_mismatch"
        return report
    bwrap = which("bwrap")
    if not bwrap:
        report["error_code"] = "bubblewrap_unavailable"
        return report
    with tempfile.TemporaryDirectory(prefix="herdr-native-agent-") as temporary:
        workspace = Path(temporary)
        command = build_command(bwrap, workspace=workspace, herdr=herdr,
                                opencode=opencode, guest=guest)
        try:
            result = runner(
                command, timeout=29, stdin=subprocess.DEVNULL,
                capture_output=True, text=True,
                env={"PATH": "/usr/bin:/bin", "HOME": temporary, "LANG": "C"},
            )
        except (OSError, subprocess.TimeoutExpired):
            report["error_code"] = "sandbox_start_or_timeout"
            return report
        if result.returncode != 0 or len(result.stdout) > 16_384:
            report["error_code"] = "sandbox_probe_failed"
            return report
        if not validate_output(result.stdout):
            report["error_code"] = "native_agent_evidence_missing"
            return report
        report["herdr_native_agent_managed"] = True
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--herdr", required=True, type=Path)
    parser.add_argument("--opencode", required=True, type=Path)
    parser.add_argument("--execute", action="store_true",
                        help="Explicitly opt in to the bounded networkless test")
    args = parser.parse_args()
    if not args.execute:
        print(json.dumps({
            "decision": "HOLD", "execution_attempted": False,
            "agent_dispatch_authorized": False,
            "reason": "--execute is required for the disposable native agent canary",
        }, sort_keys=True))
        return 2
    report = run_canary(
        herdr=args.herdr, opencode=args.opencode,
        guest=Path(__file__).with_name("herdr_workspace_socket_probe.sh"),
    )
    print(json.dumps(report, sort_keys=True, indent=2))
    return 0 if report["herdr_native_agent_managed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
