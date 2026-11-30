"""Offline contract for the committed evidence-provenance manifest.

Reads only committed files through ``git ls-files`` and stdlib parsing. It never
imports a harness module, contacts an endpoint, uses a credential, or executes
an agent task. Its purpose is to catch documentation/source drift that would let
a legacy artifact be mistaken for a ``realtask.*.v1`` artifact.
"""

import ast
import json
import os
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = ROOT / "EVIDENCE-PROVENANCE.json"
VERSION_PATH = ROOT / "realtask" / "version.py"

EXPECTED_SCHEMA = "agent-harness.evidence_provenance.v1"
EXPECTED_KINDS = {"script", "library", "plugin", "fixture", "artifact"}
REQUIRED_RULE_FRAGMENTS = (
    "Do not add a realtask artifact to a legacy artifact pool",
    "Do not rename or re-label a legacy artifact with a realtask schema marker",
    "A qualification claim must cite a realtask.*.v1 artifact",
    "When a legacy script is superseded",
)


def committed_files():
    out = subprocess.check_output(["git", "ls-files"], cwd=ROOT, text=True)
    return set(out.splitlines())


def manifest():
    with MANIFEST_PATH.open(encoding="utf-8") as fh:
        return json.load(fh)


def version_markers():
    """Collect SCHEMA_* string constants by AST only; no module execution."""
    tree = ast.parse(VERSION_PATH.read_text(encoding="utf-8"), filename=str(VERSION_PATH))
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        if not any(isinstance(t, ast.Name) and t.id.startswith("SCHEMA_") for t in node.targets):
            continue
        if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            found.append(node.value.value)
    return found


def legacy_entry_ok(entry, files):
    """True only for a committed, explicitly disclaimed legacy entry."""
    return (
        isinstance(entry.get("path"), str)
        and entry["path"] in files
        and entry.get("status") == "legacy"
        and entry.get("equivalent_to_realtask") is False
        and entry.get("kind") in EXPECTED_KINDS
    )


def has_marker(text, markers):
    return any(marker in text for marker in markers)


class CommittedEvidenceProvenanceContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = committed_files()
        cls.manifest = manifest()
        cls.markers = cls.manifest["current_artifacts"]["schema_markers"]

    def test_manifest_header_and_current_entrypoint_are_committed(self):
        current = self.manifest["current_artifacts"]
        self.assertEqual(self.manifest["schema"], EXPECTED_SCHEMA)
        for key in ("entrypoint", "package", "fixtures", "run_layout", "schema_markers"):
            self.assertIn(key, current)
        self.assertEqual(current["entrypoint"], "realtime_bench.py")
        self.assertIn(current["entrypoint"], self.files)
        self.assertIn(os.path.join(current["package"], "__init__.py"), self.files)
        self.assertEqual(current["fixtures"], "realtask/tasks/<task_id>/")
        self.assertTrue(
            any(p.startswith("realtask/tasks/") and p.endswith("/task.json") for p in self.files)
        )

    def test_declared_schema_markers_match_version_constants(self):
        constants = version_markers()
        self.assertEqual(len(constants), len(set(constants)), "duplicate SCHEMA_* constant")
        self.assertEqual(sorted(constants), sorted(self.markers))

    def test_legacy_entries_are_committed_and_disclaimed(self):
        entries = self.manifest["legacy_artifacts"]
        self.assertGreaterEqual(len(entries), 20)
        bad = [e.get("path") for e in entries if not legacy_entry_ok(e, self.files)]
        self.assertEqual(bad, [], f"uncommitted or undisclaimed legacy entries: {bad}")
        current_entry = self.manifest["current_artifacts"]["entrypoint"]
        self.assertNotIn(current_entry, [e.get("path") for e in entries])

    def test_legacy_json_artifacts_carry_no_current_schema_marker(self):
        """A legacy artifact must never be re-labelled with a current marker."""
        flagged = []
        for path in sorted(self.files):
            if not path.endswith(".json"):
                continue
            if path.startswith("realtask/") or path == "EVIDENCE-PROVENANCE.json":
                continue
            text = (ROOT / path).read_text(encoding="utf-8", errors="replace")
            if has_marker(text, self.markers):
                flagged.append(path)
        self.assertEqual(flagged, [], f"legacy JSON carrying a realtask marker: {flagged}")

    def test_policy_rules_are_present(self):
        rules = self.manifest["rules"]
        for fragment in REQUIRED_RULE_FRAGMENTS:
            self.assertTrue(any(fragment in rule for rule in rules), f"missing rule: {fragment}")

    def test_negative_controls_reject_planted_drift(self):
        """Prove the checks above are not vacuous."""
        self.assertFalse(legacy_entry_ok({"path": "not/committed.py"}, self.files))
        self.assertFalse(
            legacy_entry_ok(
                {"path": "realtime_bench.py", "status": "legacy", "equivalent_to_realtask": True, "kind": "script"},
                self.files,
            )
        )
        self.assertFalse(
            legacy_entry_ok(
                {"path": "realtime_bench.py", "status": "current", "equivalent_to_realtask": False, "kind": "script"},
                self.files,
            )
        )
        self.assertTrue(has_marker('{"schema": "realtask.metrics.v1"}', self.markers))
        self.assertFalse(has_marker('{"schema": "benchmark_legacy_unversioned"}', self.markers))


if __name__ == "__main__":
    unittest.main()
