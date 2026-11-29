"""Fast, offline tests for the committed MCP schema smoke helper."""

from __future__ import annotations

import ast
import contextlib
import copy
import io
import json
import tempfile
import unittest
from pathlib import Path

from agent_harness.mcp_smoke import (
    DEFAULT_FIXTURE,
    RECOVERED_FIXTURE,
    check_file,
    load_fixture,
    main,
    run_smoke,
    validate_arguments,
    validate_schema,
)


class McpSmokeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.document, errors = load_fixture(DEFAULT_FIXTURE)
        self.assertEqual(errors, [])
        assert self.document is not None

    def test_committed_fixture_passes(self) -> None:
        self.assertEqual(run_smoke(self.document), [])
        self.assertEqual(check_file(DEFAULT_FIXTURE), [])

    def test_recovered_sensorgraph_fixture_passes_offline(self) -> None:
        """The recovered x1-370 SensorGraph fixture validates offline."""
        document, errors = load_fixture(RECOVERED_FIXTURE)
        self.assertEqual(errors, [])
        assert document is not None
        self.assertEqual(run_smoke(document), [])
        self.assertEqual(check_file(RECOVERED_FIXTURE), [])

        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            self.assertEqual(main(["--fixture", str(RECOVERED_FIXTURE)]), 0)
        self.assertIn("ok", stdout.getvalue())

    def test_recovered_fixture_keeps_tool_contract(self) -> None:
        """Recovery restores endpoint metadata; the tool contract is unchanged."""
        recovered, errors = load_fixture(RECOVERED_FIXTURE)
        self.assertEqual(errors, [])
        assert recovered is not None
        assert self.document is not None

        self.assertEqual(recovered["tools"], self.document["tools"])
        self.assertEqual(recovered["valid_calls"], self.document["valid_calls"])
        self.assertEqual(recovered["invalid_calls"], self.document["invalid_calls"])

        endpoint = recovered["endpoint"]
        self.assertEqual(endpoint["node"], "x1-370")
        self.assertEqual(endpoint["server"], "SensorGraph")
        self.assertEqual(endpoint["status"], "recovered")
        self.assertEqual(endpoint["contract_source"], "tests/fixtures/mcp_graph_sensing_tools.json")
        self.assertNotIn("endpoint", self.document)  # original offline snapshot has none

    def test_recovered_endpoint_metadata_is_fixture_only(self) -> None:
        """Endpoint metadata must be labeled fixture-only, never a live recovery."""
        recovered, errors = load_fixture(RECOVERED_FIXTURE)
        self.assertEqual(errors, [])
        assert recovered is not None

        endpoint = recovered["endpoint"]
        labels = " ".join(
            str(value)
            for value in (
                recovered.get("source"),
                endpoint.get("restored_from"),
                endpoint.get("contract_source"),
            )
            if value is not None
        ).lower()

        # Positive: the metadata explicitly identifies itself as an offline
        # fixture and states plainly that no live endpoint was involved.
        self.assertIn("offline fixture", labels)
        self.assertIn("not a live endpoint", labels)

        # Negative: it must never claim a live endpoint or source was recovered.
        for forbidden in (
            "live endpoint recovered",
            "live endpoint was recovered",
            "recovered from a live endpoint",
            "live source recovered",
            "source code recovered",
        ):
            self.assertNotIn(forbidden, labels)

    def test_cli_ok_and_failure_exit_codes(self) -> None:
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            self.assertEqual(main(["--fixture", str(DEFAULT_FIXTURE)]), 0)
        self.assertIn("ok", stdout.getvalue())

        broken = copy.deepcopy(self.document)
        broken["tools"] = [tool for tool in broken["tools"] if tool["name"] != "graph.query"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "broken.json"
            path.write_text(json.dumps(broken), encoding="utf-8")
            stdout, stderr = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                self.assertEqual(main(["--fixture", str(path)]), 1)
        self.assertIn("required tool 'graph.query' is missing", stderr.getvalue())

    def test_missing_unreadable_and_malformed_fixtures(self) -> None:
        document, errors = load_fixture(Path("does-not-exist.json"))
        self.assertIsNone(document)
        self.assertTrue(errors and "cannot read fixture" in errors[0])

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text("{not json", encoding="utf-8")
            self.assertIn("invalid JSON", check_file(path)[0])

    def test_structural_validation(self) -> None:
        broken = copy.deepcopy(self.document)
        broken["tools"][0]["inputSchema"]["properties"]["cypher"]["type"] = "timestamp"
        errors = validate_schema(broken)
        self.assertTrue(any("unsupported type 'timestamp'" in error for error in errors))

        broken = copy.deepcopy(self.document)
        broken["tools"][1]["inputSchema"]["required"] = ["gain"]
        self.assertTrue(any("not declared" in error for error in validate_schema(broken)))

        broken = copy.deepcopy(self.document)
        broken["tools"].append(copy.deepcopy(broken["tools"][0]))
        self.assertTrue(any("duplicate tool name" in error for error in validate_schema(broken)))

        self.assertTrue(validate_schema({"tools": []}))

    def test_argument_validation(self) -> None:
        schema = self.document["tools"][0]["inputSchema"]
        self.assertEqual(validate_arguments(schema, {"cypher": "RETURN 1"}), [])
        self.assertIn("missing required property 'cypher'", validate_arguments(schema, {}))
        self.assertIn("'cypher' must be a string", validate_arguments(schema, {"cypher": 7}))
        self.assertIn("'limit' must be >= 1", validate_arguments(schema, {"cypher": "RETURN 1", "limit": 0}))
        self.assertIn("unknown property 'offset'", validate_arguments(schema, {"cypher": "RETURN 1", "offset": 1}))

        sensing = self.document["tools"][1]["inputSchema"]
        enum_errors = validate_arguments(sensing, {"sensor": "thermometer"})
        self.assertTrue(any("'sensor' must be one of" in error for error in enum_errors))
        type_errors = validate_arguments(sensing, {"sensor": "imu", "window_ms": True})
        self.assertTrue(any("'window_ms' must be a integer" in error for error in type_errors))

    def test_stale_invalid_call_is_detected(self) -> None:
        stale = copy.deepcopy(self.document)
        # A formerly-invalid call now validates cleanly means the schema and
        # the negative fixture have drifted apart.
        stale["invalid_calls"].append(stale["valid_calls"].pop(0))
        errors = run_smoke(stale)
        self.assertTrue(any("expected rejection" in error for error in errors))

    def test_invalid_valid_call_is_detected(self) -> None:
        stale = copy.deepcopy(self.document)
        stale["valid_calls"][0]["arguments"] = {}
        errors = run_smoke(stale)
        self.assertTrue(any("missing required property 'cypher'" in error for error in errors))

    def test_unknown_tool_in_call_is_reported(self) -> None:
        broken = copy.deepcopy(self.document)
        broken["valid_calls"][0]["tool"] = "graph.mutate"
        self.assertTrue(any("unknown tool" in error for error in run_smoke(broken)))

    def test_helper_is_offline_only(self) -> None:
        """The helper must never pull in a network/model client."""
        source = (Path(__file__).resolve().parents[1] / "agent_harness" / "mcp_smoke.py").read_text(encoding="utf-8")
        imported: set[str] = set()
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertFalse(imported & {"socket", "requests", "urllib", "http", "httpx", "aiohttp"})
        self.assertLessEqual(imported, {"__future__", "argparse", "json", "sys", "pathlib", "typing"})


if __name__ == "__main__":
    unittest.main()
