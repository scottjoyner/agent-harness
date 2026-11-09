"""Security-focused tests for native HERDR CLI check; no real processes."""
from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from native_herdr_readiness import candidate_binary, build_args, inspect


class NativeHerdrReadinessTests(unittest.TestCase):
    def test_bad_hash_denied(self):
        with tempfile.TemporaryDirectory() as root:
            binary = Path(root)/"herdr"
            binary.write_bytes(b"fake")
            self.assertFalse(candidate_binary(binary, "0"*64))
            self.assertFalse(candidate_binary(binary, "secret"))

    def test_symlink_denied(self):
        with tempfile.TemporaryDirectory() as root:
            binary = Path(root)/"herdr"
            binary.write_bytes(b"fake")
            symlink = Path(root)/"alias"
            symlink.symlink_to(binary)
            digest=hashlib.sha256(b"fake").hexdigest()
            self.assertFalse(candidate_binary(symlink, digest))

    def test_sandbox_explicitly_denies_network_and_host_home(self):
        args=build_args("/usr/bin/bwrap", Path("/tmp/probe/herdr"), ["status"])
        self.assertIn("--unshare-net", args)
        self.assertIn("--cap-drop", args)
        self.assertIn("--clearenv", args)
        self.assertNotIn("/home", args)
        self.assertEqual(args[-2:], ["/app/herdr", "status"])
        for command in (["run"], ["agent"], ["update"], [], ["--remote"]):
            with self.subTest(command=command), self.assertRaises(ValueError):
                build_args("bwrap", Path("/tmp/probe/herdr"), command)

    def test_fake_cli_three_results_pass_without_admission(self):
        outputs = iter([
            "herdr 0.9.1\n",
            "herdr — terminal workspace manager for AI coding agents\n",
            "client:\n  version: 0.9.1\nserver:\n  status: not running\n",
        ])
        calls=[]
        def runner(argv, **kwargs):
            calls.append(argv)
            return SimpleNamespace(returncode=0, stdout=next(outputs), stderr="")
        with tempfile.TemporaryDirectory() as root:
            binary=Path(root)/"herdr"
            binary.write_bytes(b"static executable fixture")
            digest=hashlib.sha256(binary.read_bytes()).hexdigest()
            result=inspect(binary, digest, runner=runner, which=lambda _: "/usr/bin/bwrap")
        self.assertEqual(len(calls), 3)
        self.assertTrue(result["real_herdr_binary_introspection_passed"])
        self.assertFalse(result["agent_dispatch_authorized"])
        self.assertFalse(result["model_egress_authorized"])
        self.assertEqual(result["provider_requests_sent"], 0)

    def test_running_server_does_not_qualify(self):
        outputs = iter([
            "herdr 0.9.1\n",
            "herdr — terminal workspace manager\n",
            "client:\nserver:\n  status: running\n",
        ])
        with tempfile.TemporaryDirectory() as root:
            binary=Path(root)/"herdr"
            binary.write_bytes(b"fixture")
            digest=hashlib.sha256(binary.read_bytes()).hexdigest()
            r=inspect(binary, digest,
                      runner=lambda *a,**k: SimpleNamespace(returncode=0,stdout=next(outputs),stderr=""),
                      which=lambda _: "/usr/bin/bwrap")
            self.assertFalse(r["real_herdr_binary_introspection_passed"])


if __name__ == "__main__":
    unittest.main()
