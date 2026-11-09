#!/usr/bin/env python3
"""Run real HERDR CLI introspection only in a temporary, networkless sandbox.

No HERDR server, agent, provider credential, workspace or API generation is
allowed. An exit 0 proves CLI bootability, NEVER admission to dispatch.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

LIMIT = 64 * 1024 * 1024
SHA_RE = re.compile(r"^[0-9a-f]{64}$")


def candidate_binary(path: Path, expected_sha256: str) -> bool:
    if not SHA_RE.fullmatch(expected_sha256):
        return False
    if not path.is_file() or path.is_symlink() or path.stat().st_size > LIMIT:
        return False
    with path.open("rb") as handle:
        data_hash = hashlib.sha256()
        while block := handle.read(65536):
            data_hash.update(block)
    return data_hash.hexdigest() == expected_sha256


def build_args(bwrap: str, copied: Path, command: list[str]) -> list[str]:
    if command not in (["--version"], ["--help"], ["status"]):
        raise ValueError("Only three bounded read-only commands are allowed")
    return [
        bwrap, "--unshare-user", "--unshare-pid", "--unshare-net",
        "--unshare-ipc", "--unshare-uts", "--die-with-parent", "--new-session",
        "--clearenv", "--cap-drop", "ALL",
        "--dir", "/usr", "--ro-bind", "/usr", "/usr",
        "--symlink", "usr/bin", "/bin", "--symlink", "usr/lib", "/lib",
        "--symlink", "usr/lib64", "/lib64", "--dev", "/dev", "--proc", "/proc",
        "--tmpfs", "/tmp", "--dir", "/workspace", "--dir", "/app",
        "--ro-bind", str(copied), "/app/herdr",
        "--setenv", "HOME", "/workspace", "--setenv", "PATH", "/usr/bin:/bin",
        "--setenv", "PYTHONDONTWRITEBYTECODE", "1",
        "--chdir", "/workspace", "--", "/app/herdr", *command,
    ]


def inspect(path: Path, expected_sha256: str,
            *, runner=subprocess.run, which=shutil.which) -> dict:
    result = {
        "schema": 1, "binary_identity_verified": False,
        "real_herdr_binary_introspection_passed": False,
        "herdr_client_version": "UNKNOWN", "herdr_server_running": "UNKNOWN",
        "sandbox_network_access": False, "provider_requests_sent": 0,
        "agent_dispatch_authorized": False, "model_egress_authorized": False,
        "errors": [],
    }
    if not candidate_binary(path, expected_sha256):
        result["errors"].append("binary_identity_missing_or_invalid")
        return result
    result["binary_identity_verified"] = True
    bwrap = which("bwrap")
    if not bwrap:
        result["errors"].append("bwrap_missing")
        return result
    with tempfile.TemporaryDirectory(prefix="herdr-cli-readiness-") as folder:
        copied = Path(folder) / "herdr"
        # Recheck the copied binary before executing it. No symlink or original
        # user directory is made visible to the sandbox.
        shutil.copyfile(path, copied)
        copied.chmod(0o500)
        if not candidate_binary(copied, expected_sha256):
            result["errors"].append("copy_hash_mismatch")
            return result
        outputs = {}
        for command in (["--version"], ["--help"], ["status"]):
            try:
                completed = runner(
                    build_args(bwrap, copied, command),
                    stdin=subprocess.DEVNULL, capture_output=True,
                    text=True, timeout=8,
                )
            except (OSError, subprocess.TimeoutExpired):
                result["errors"].append("cli_failed_or_timed_out")
                return result
            if completed.returncode != 0 or completed.stderr.strip():
                result["errors"].append("nonzero_cli_or_stderr")
                return result
            if len(completed.stdout) > 32_000:
                result["errors"].append("unexpected_cli_output")
                return result
            outputs[tuple(command)] = completed.stdout
        version = outputs[("--version",)].strip()
        help_text = outputs[("--help",)]
        status_text = outputs[("status",)]
        if (not re.fullmatch(r"herdr [0-9]+\.[0-9]+\.[0-9]+", version)
                or "terminal workspace manager" not in help_text
                or not re.search(r"server:\s+status:\s+not running", status_text)
                or "client:" not in status_text):
            result["errors"].append("unexpected_cli_identity_or_server_state")
            return result
        result["herdr_client_version"] = version
        result["herdr_server_running"] = False
        result["real_herdr_binary_introspection_passed"] = True
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path)
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args()
    result = inspect(args.binary, args.sha256)
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0 if result["real_herdr_binary_introspection_passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
