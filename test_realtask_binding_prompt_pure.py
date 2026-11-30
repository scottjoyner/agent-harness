"""Hermetic stdlib tests for the pure binding-prompt formatting helpers.

No network, no endpoints, no fleet, no filesystem writes, no runtime behavior
changes: these exercise only the deterministic, side-effect-free helpers in
``realtask.binding`` that render a :class:`SourceBinding` for the reviewer.

The fail-closed property under test: a reviewer must never be shown a source
check as ``ok`` when its hash did not match or the file was absent. The prompt
block is the verbatim text handed to the reviewer, so a mislabelled check there
would let a drifted source be reviewed as if it were the frozen one.
"""
import unittest

from realtask.binding import (
    HEAD_ABSENT,
    HEAD_NOT_REQUESTED,
    HEAD_VERIFIED,
    MODE_EXTERNAL,
    MODE_SNAPSHOT,
    FileCheck,
    SourceBinding,
    binding_prompt_block,
)


def _check(path, expected_sha="a" * 64, actual_sha="a" * 64, present=True, size=10):
    return FileCheck(
        path=path,
        present=present,
        expected_sha256=expected_sha,
        actual_sha256=actual_sha,
        expected_size_bytes=size,
        actual_size_bytes=size if present else None,
    )


def _binding(files=(), **overrides):
    values = dict(
        ok=True,
        mode=MODE_SNAPSHOT,
        source_root="/bound/source",
        repository="scottjoyner/auto-ingest",
        expected_head="e" * 40,
        actual_head=None,
        head_status=HEAD_NOT_REQUESTED,
        manifest_sha256="m" * 64,
        files=list(files),
        reasons=[],
        outcome=None,
    )
    values.update(overrides)
    return SourceBinding(**values)


class FileCheckBoundaryTests(unittest.TestCase):
    def test_ok_requires_presence_and_an_exact_hash(self):
        self.assertTrue(_check("a.py").ok)
        self.assertFalse(_check("a.py", actual_sha="b" * 64).ok)
        self.assertFalse(_check("a.py", present=False, actual_sha=None).ok)

    def test_a_present_file_with_no_hash_is_not_ok(self):
        self.assertFalse(_check("a.py", actual_sha=None).ok)

    def test_size_is_reported_but_does_not_define_ok(self):
        # Documented contract: ``ok`` is presence + hash equality only. Size is
        # carried for the reviewer's information, not as an independent gate.
        check = _check("a.py")
        self.assertTrue(check.ok)
        self.assertEqual(check.to_dict()["actual_size_bytes"], 10)
        self.assertEqual(check.to_dict()["expected_size_bytes"], 10)


class BindingPromptBlockTests(unittest.TestCase):
    def test_all_provenance_fields_are_rendered_verbatim(self):
        binding = _binding(head_status=HEAD_VERIFIED, actual_head="e" * 40)
        block = binding_prompt_block(binding)
        for token in (
            "SOURCE_BINDING",
            "repository: scottjoyner/auto-ingest",
            "source_root: /bound/source",
            "binding_mode: snapshot",
            "expected_head: " + "e" * 40,
            "actual_head: " + "e" * 40,
            "head_status: " + HEAD_VERIFIED,
            "source_binding_sha256: " + binding.source_binding_sha256,
            "files:",
        ):
            with self.subTest(token=token):
                self.assertIn(token, block)

    def test_a_hash_mismatch_is_shown_as_mismatch_not_ok(self):
        bad = _check("bad.py", expected_sha="a" * 64, actual_sha="b" * 64)
        block = binding_prompt_block(_binding([bad]))
        self.assertIn("bad.py sha256=" + "b" * 64 + " status=MISMATCH", block)
        self.assertNotIn("status=ok", block)

    def test_an_absent_file_is_shown_as_absent_and_mismatch(self):
        missing = _check("gone.py", present=False, actual_sha=None)
        block = binding_prompt_block(_binding([missing]))
        self.assertIn("gone.py sha256=(absent) status=MISMATCH", block)

    def test_files_are_listed_in_sorted_path_order(self):
        files = [_check("z.py"), _check("a.py"), _check("m.py")]
        lines = binding_prompt_block(_binding(files)).splitlines()
        file_lines = [line for line in lines if " sha256=" in line]
        self.assertEqual(
            [line.split()[0] for line in file_lines], ["a.py", "m.py", "z.py"]
        )

    def test_missing_head_uses_explicit_placeholders(self):
        block = binding_prompt_block(_binding(expected_head="", actual_head=None))
        self.assertIn("expected_head: (none declared)", block)
        self.assertIn("actual_head: (not queried)", block)
        binding = _binding(expected_head="", head_status=HEAD_ABSENT)
        self.assertIn("head_status: " + HEAD_ABSENT, binding_prompt_block(binding))

    def test_external_mode_is_reported(self):
        block = binding_prompt_block(_binding(mode=MODE_EXTERNAL))
        self.assertIn("binding_mode: external_worktree", block)

    def test_binding_sha_is_order_independent_and_content_sensitive(self):
        files = [_check("a.py"), _check("z.py")]
        first = _binding(files).source_binding_sha256
        self.assertEqual(first, _binding(list(reversed(files))).source_binding_sha256)
        drifted = [_check("a.py"), _check("z.py", actual_sha="b" * 64)]
        self.assertNotEqual(first, _binding(drifted).source_binding_sha256)

    def test_to_dict_reports_the_same_ok_verdict(self):
        bad = _check("bad.py", actual_sha="b" * 64)
        self.assertFalse(_binding([bad]).to_dict()["files"][0]["ok"])


if __name__ == "__main__":
    unittest.main()
