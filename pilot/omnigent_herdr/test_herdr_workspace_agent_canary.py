#!/usr/bin/env python3
"""Synthetic-only contract tests: no external models, processes or credentials."""
import hashlib
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import herdr_workspace_agent_canary as target


class NativeWorkspaceCanaryTests(unittest.TestCase):
    def test_command_denies_network_and_host_home(self):
        args = target.build_command(
            "/usr/bin/bwrap", workspace=Path("/tmp/private"),
            herdr=Path("/tmp/h"), opencode=Path("/tmp/o"),
            guest=Path("/tmp/g"))
        self.assertIn("--unshare-net", args)
        self.assertIn("--unshare-pid", args)
        self.assertIn("--cap-drop", args)
        self.assertIn("--clearenv", args)
        self.assertNotIn("/home", " ".join(args))
        self.assertEqual(args[-3:], ["--", "/bin/bash", "/app/probe.sh"])
        self.assertIn("--ro-bind", args)

    def test_missing_evidence_denied(self):
        markers = "\n".join(target.PASS_MARKERS)
        self.assertTrue(target.validate_output(markers))
        for value in target.PASS_MARKERS:
            self.assertFalse(target.validate_output(markers.replace(value, "")))

    def test_wrong_host_fails_before_file_access(self):
        result = target.run_canary(
            herdr=Path("/nonexistent"), opencode=Path("/nonexistent"),
            guest=Path("/nonexistent"), hostname=lambda: "lenovo")
        self.assertEqual(result["error_code"], "wrong_host")
        self.assertFalse(result["herdr_native_agent_managed"])

    def test_wrong_file_sha_denied(self):
        with tempfile.TemporaryDirectory() as root:
            f=Path(root)/"binary";f.write_bytes(b"unknown")
            r=target.run_canary(
                herdr=f, opencode=f, guest=f,
                hostname=lambda: "destroyer")
            self.assertEqual(r["error_code"], "source_identity_mismatch")

    def test_success_is_agent_not_inference(self):
        with tempfile.TemporaryDirectory() as root:
            paths=[Path(root)/n for n in ("herdr","opencode","probe.sh")]
            for i,p in enumerate(paths):
                p.write_bytes(f"test fixture {i}".encode())
            shas=[hashlib.sha256(p.read_bytes()).hexdigest() for p in paths]
            seen=[]
            def fake_runner(args, **kwargs):
                seen.append((args,kwargs))
                return SimpleNamespace(
                    returncode=0, stdout="\n".join(target.PASS_MARKERS),
                    stderr="")
            with (patch.object(target,"HERDR_SHA",shas[0]),
                  patch.object(target,"OPENCODE_SHA",shas[1]),
                  patch.object(target,"SCRIPT_SHA",shas[2])):
                result=target.run_canary(
                    herdr=paths[0],opencode=paths[1],guest=paths[2],
                    hostname=lambda: "destroyer",which=lambda _: "/usr/bin/bwrap",
                    runner=fake_runner)
            self.assertTrue(result["herdr_native_agent_managed"])
            self.assertFalse(result["open_code_inference_completed"])
            self.assertEqual(result["provider_requests_forwarded"],0)
            self.assertFalse(result["agent_dispatch_authorized"])
            self.assertFalse(result["model_egress_authorized"])
            self.assertFalse(result["provider_billing_verified_zero"])
            self.assertEqual(len(seen),1)
            self.assertEqual(seen[0][1]["env"]["HOME"].startswith("/tmp/"),True)
            self.assertNotIn("OPENAI_API_KEY",seen[0][1]["env"])

    def test_failed_process_is_hold(self):
        with tempfile.TemporaryDirectory() as root:
            paths=[Path(root)/n for n in ("herdr","opencode","probe.sh")]
            for i,p in enumerate(paths):
                p.write_bytes(f"fake {i}".encode())
            shas=[hashlib.sha256(p.read_bytes()).hexdigest() for p in paths]
            with (patch.object(target,"HERDR_SHA",shas[0]),
                  patch.object(target,"OPENCODE_SHA",shas[1]),
                  patch.object(target,"SCRIPT_SHA",shas[2])):
                result=target.run_canary(
                    herdr=paths[0],opencode=paths[1],guest=paths[2],
                    hostname=lambda: "destroyer",which=lambda _: "/usr/bin/bwrap",
                    runner=lambda *a,**k: SimpleNamespace(returncode=137,
                                                           stdout="partial",stderr=""))
            self.assertEqual(result["error_code"],"sandbox_probe_failed")
            self.assertFalse(result["herdr_native_agent_managed"])


if __name__ == "__main__":
    unittest.main()
