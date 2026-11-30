"""Fast, offline tests for the committed MCP schema smoke helper."""

from __future__ import annotations

import ast
import contextlib
import copy
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agent_harness import mcp_smoke
from agent_harness.mcp_smoke import (
    DEFAULT_FIXTURE,
    RECOVERED_FIXTURE,
    check_file,
    load_fixture,
    main,
    mutating_tool_names,
    owner_authorized,
    run_smoke,
    validate_arguments,
    validate_fixture_registry,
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

    def test_coord_read_only_tools_list_has_no_mutating_tools(self) -> None:
        """Synthetic sensorgraph-coord tools/list advertises only read tools.

        The committed sensorgraft docs describe a read-only surface with exactly
        two tools (``sg_agent_list`` / ``sg_observations``) and leave claim/ack/
        event and lease mutation on the separate RW surface. Validate the
        fixture with the existing smoke helper using the coord read tools as
        required, then assert no write/claim/activate tool is advertised.
        """
        fixture = Path(__file__).parent / "fixtures" / "mcp_sensorgraph_coord_read_only.json"
        document, errors = load_fixture(fixture)
        self.assertEqual(errors, [])
        assert document is not None

        coord_tools = ("sg_agent_list", "sg_observations")
        self.assertEqual(run_smoke(document, required_tools=coord_tools), [])
        self.assertEqual(check_file(fixture, required_tools=coord_tools), [])

        names = {tool["name"] for tool in document["tools"]}
        self.assertEqual(names, set(coord_tools))
        self.assertTrue(all("read-only" in tool["description"].lower() for tool in document["tools"]))

        mutating_words = (
            "write", "mutate", "claim", "activate", "acquire",
            "renew", "release", "register", "ack", "event", "-rw",
        )

        def mutating(tool_names: set[str]) -> set[str]:
            return {name for name in tool_names if any(word in name.lower() for word in mutating_words)}

        self.assertEqual(mutating(names), set())

        # Negative control: a mutating tool from the RW surface is detected.
        poisoned = copy.deepcopy(document)
        poisoned["tools"].append(
            {
                "name": "lease_acquire",
                "description": "Acquire a coordination lease.",
                "inputSchema": {"type": "object", "properties": {}},
            }
        )
        self.assertIn("lease_acquire", mutating({tool["name"] for tool in poisoned["tools"]}))

    def test_coord_rw_write_tools_require_owner_authorization(self) -> None:
        """A synthetic RW tools/list is rejected unless the fixture explicitly authorizes the owner.

        The ``sensorgraph-coord-rw`` surface advertises write/claim/lease tools.
        The smoke helper must reject such a document unless the fixture itself
        carries an explicit owner-authorization flag. That flag is fixture-only:
        no ambient "live config" (environment variable) can stand in for it.
        """
        fixture = Path(__file__).parent / "fixtures" / "mcp_sensorgraph_coord_rw.json"
        document, errors = load_fixture(fixture)
        self.assertEqual(errors, [])
        assert document is not None

        rw_tools = (
            "sg_agent_list", "sg_observations", "sg_write_observation",
            "sg_claim", "lease_acquire", "lease_release", "sg_register_agent",
        )

        # Authorized fixture passes with its write/claim tools present.
        self.assertEqual(run_smoke(document, required_tools=rw_tools), [])
        self.assertEqual(check_file(fixture, required_tools=rw_tools), [])

        names = {tool["name"] for tool in document["tools"]}
        self.assertIn("sg_write_observation", names)
        self.assertIn("sg_claim", names)
        self.assertEqual(
            set(mutating_tool_names(document)),
            names - {"sg_agent_list", "sg_observations"},
        )

        # The authorization is explicit, owner-scoped and fixture-only.
        auth = document["owner_authorization"]
        self.assertIs(auth["authorized"], True)
        self.assertEqual(auth["scope"], "owner-only")
        self.assertIs(auth["fixture_only"], True)
        self.assertTrue(document["endpoint"]["fixture_only"])
        self.assertTrue(document["endpoint"]["synthetic"])
        self.assertNotIn("SG_COORD_DB", document["endpoint"]["environment"])
        self.assertTrue(owner_authorized(document))

        # Negative control: strip the flag -> the smoke helper rejects the
        # write/claim surface even if ambient "live config" tries to allow it.
        unauthorized = copy.deepcopy(document)
        del unauthorized["owner_authorization"]
        self.assertFalse(owner_authorized(unauthorized))
        with mock.patch.dict(
            os.environ,
            {"SENSORGRAPH_OWNER_AUTHORIZED": "1", "SG_COORD_OWNER_AUTHORIZED": "1"},
        ):
            errors = run_smoke(unauthorized, required_tools=rw_tools)
        self.assertTrue(errors)
        joined = " ".join(errors)
        self.assertIn("owner_authorization", joined)
        self.assertIn("sg_write_observation", joined)
        self.assertIn("sg_claim", joined)

        # The CLI rejects the same unauthorized document with that reason.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "unauthorized-rw.json"
            path.write_text(json.dumps(unauthorized), encoding="utf-8")
            stdout, stderr = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                self.assertEqual(main(["--fixture", str(path)]), 1)
            self.assertIn("owner_authorization", stderr.getvalue())

    def test_coord_rw_fixture_invalid_calls_rejected_and_valid_reads_pass(self) -> None:
        """The owner-gated RW fixture's negative and positive calls stay honest.

        ``run_smoke`` accepts the authorized fixture only when every
        ``invalid_calls`` entry is still rejected and every ``valid_calls`` entry
        still validates. Assert that agreement directly for the coord-rw
        fixture: each declared invalid call must fail argument validation, while
        the fixture's read-only calls must pass. A non-vacuous negative control
        repairs one invalid call so it validates cleanly: ``run_smoke`` must then
        report the stale fixture, proving the check is active (not a no-op).
        """
        fixture = Path(__file__).parent / "fixtures" / "mcp_sensorgraph_coord_rw.json"
        document, errors = load_fixture(fixture)
        self.assertEqual(errors, [])
        assert document is not None

        rw_tools = (
            "sg_agent_list", "sg_observations", "sg_write_observation",
            "sg_claim", "lease_acquire", "lease_release", "sg_register_agent",
        )
        # Whole-document smoke is clean: the owner gate passes, valid calls pass
        # and every invalid call is rejected by the helper.
        self.assertEqual(run_smoke(document, required_tools=rw_tools), [])
        self.assertEqual(check_file(fixture, required_tools=rw_tools), [])

        schemas = {tool["name"]: tool["inputSchema"] for tool in document["tools"]}
        invalid_calls = document["invalid_calls"]
        read_tools = ("sg_agent_list", "sg_observations")
        read_calls = [call for call in document["valid_calls"] if call["tool"] in read_tools]
        # Guard against vacuous loop assertions: the fixture really declares
        # negative cases and read-only positive cases.
        self.assertTrue(invalid_calls)
        self.assertTrue(read_calls)

        for index, call in enumerate(invalid_calls):
            with self.subTest(invalid_call=index):
                self.assertIn(call["tool"], schemas)
                self.assertTrue(
                    validate_arguments(schemas[call["tool"]], call["arguments"]),
                    f"invalid_calls[{index}] validated cleanly (stale fixture)",
                )

        for index, call in enumerate(read_calls):
            with self.subTest(read_call=index):
                self.assertEqual(validate_arguments(schemas[call["tool"]], call["arguments"]), [])

        # Non-vacuous negative control: repair one invalid call so its arguments
        # validate cleanly, then declare it invalid. run_smoke must detect the
        # drift, otherwise the assertions above would be meaningless.
        control = copy.deepcopy(document)
        repaired = next(call for call in control["invalid_calls"] if call["tool"] == "sg_claim")
        repaired["arguments"]["agent_id"] = "s_abc123"
        self.assertEqual(validate_arguments(schemas["sg_claim"], repaired["arguments"]), [])
        control_errors = run_smoke(control, required_tools=rw_tools)
        self.assertTrue(
            any("expected rejection" in error for error in control_errors),
            control_errors,
        )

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

    def test_cli_list_fixtures(self) -> None:
        """--list-fixtures prints the committed fixture names/paths and exits 0."""
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            self.assertEqual(main(["--list-fixtures"]), 0)
        output = stdout.getvalue()
        self.assertIn("default", output)
        self.assertIn("recovered", output)
        self.assertIn(str(DEFAULT_FIXTURE), output)
        self.assertIn(str(RECOVERED_FIXTURE), output)
        self.assertEqual(stderr.getvalue(), "")

    def test_cli_list_fixtures_is_exact_inventory(self) -> None:
        """--list-fixtures is a closed inventory of the four committed fixtures.

        The committed fixtures are the graph/sensing snapshot, the recovered
        x1-370 SensorGraph document, the read-only coord document and the
        owner-gated coord-rw document. Every one must be listed exactly once,
        and no unknown name (or path outside that set) may appear. A mutation
        control injects a bogus name and proves the check rejects it rather
        than passing vacuously.
        """
        fixtures_dir = Path(__file__).parent / "fixtures"
        expected = {
            "default": fixtures_dir / "mcp_graph_sensing_tools.json",
            "recovered": fixtures_dir / "mcp_sensorgraph_x1_370_recovered.json",
            "coord-read-only": fixtures_dir / "mcp_sensorgraph_coord_read_only.json",
            "coord-rw": fixtures_dir / "mcp_sensorgraph_coord_rw.json",
        }
        # Non-vacuous baseline: all four named fixtures really are committed.
        for name, path in expected.items():
            with self.subTest(fixture=name):
                self.assertTrue(path.is_file(), path)

        def parse_listing() -> dict[str, Path]:
            stdout, stderr = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                self.assertEqual(main(["--list-fixtures"]), 0)
            self.assertEqual(stderr.getvalue(), "")
            listing: dict[str, Path] = {}
            for line in stdout.getvalue().splitlines():
                if not line.strip():
                    continue
                name, sep, value = line.partition(": ")
                self.assertTrue(sep, f"malformed --list-fixtures line: {line!r}")
                self.assertNotIn(name, listing, f"duplicate fixture name {name!r}")
                listing[name] = Path(value)
            return listing

        def assert_exact_inventory() -> dict[str, Path]:
            listing = parse_listing()
            # Exact name set: nothing missing, nothing unknown.
            self.assertEqual(set(listing), set(expected), "unknown or missing fixture name(s)")
            self.assertEqual(
                {name: path.resolve() for name, path in listing.items()},
                {name: path.resolve() for name, path in expected.items()},
            )
            return listing

        assert_exact_inventory()

        # Mutation control: register a name/path that is not a committed
        # fixture. The CLI echoes whatever is registered, but the inventory
        # check must fail -- otherwise the assertion above would be a no-op.
        mutated = dict(mcp_smoke.COMMITTED_FIXTURES)
        mutated["bogus-not-committed"] = fixtures_dir / "definitely_not_a_fixture.json"
        with mock.patch.object(mcp_smoke, "COMMITTED_FIXTURES", mutated):
            raw = io.StringIO()
            with contextlib.redirect_stdout(raw):
                self.assertEqual(main(["--list-fixtures"]), 0)
            self.assertIn("bogus-not-committed", raw.getvalue())
            with self.assertRaises(AssertionError):
                assert_exact_inventory()

    def test_cli_list_fixtures_rejects_duplicate_registry_entries(self) -> None:
        """--list-fixtures rejects a registry where two names point at one file.

        The committed inventory must be unambiguous: one short name per file.
        The baseline proves the installed registry is clean and the CLI lists
        it, so the mutation control has a meaningful "before". The control
        installs an alias name pointing at an already-registered file and
        proves both the library validator and the CLI detect/reject the
        duplicate instead of passing vacuously.
        """
        # Baseline: the installed registry really is one-name-per-file.
        self.assertEqual(validate_fixture_registry(), [])
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            self.assertEqual(main(["--list-fixtures"]), 0)
        self.assertEqual(stderr.getvalue(), "")
        listed_paths = [
            Path(line.partition(": ")[2])
            for line in stdout.getvalue().splitlines()
            if line.strip()
        ]
        self.assertTrue(listed_paths)
        self.assertEqual(len(listed_paths), len({path.resolve() for path in listed_paths}))

        # Non-vacuous mutation control: add an alias for the 'default' file.
        alias = "default-alias"
        self.assertNotIn(alias, mcp_smoke.COMMITTED_FIXTURES)
        mutated = dict(mcp_smoke.COMMITTED_FIXTURES)
        mutated[alias] = mutated["default"]
        self.assertEqual(len(mutated), len(mcp_smoke.COMMITTED_FIXTURES) + 1)

        problems = validate_fixture_registry(mutated)
        self.assertTrue(problems)
        self.assertTrue(
            any("duplicate fixture file" in problem and alias in problem and "default" in problem
                for problem in problems),
            problems,
        )

        # The CLI rejects the duplicated inventory: non-zero exit, a FAIL line
        # naming the duplicate, and no advertised listing.
        with mock.patch.object(mcp_smoke, "COMMITTED_FIXTURES", mutated):
            stdout, stderr = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                self.assertEqual(main(["--list-fixtures"]), 1)
        self.assertEqual(stdout.getvalue(), "")
        self.assertIn("FAIL", stderr.getvalue())
        self.assertIn("duplicate fixture file", stderr.getvalue())
        self.assertIn(alias, stderr.getvalue())

    def test_every_committed_fixture_passes_check_file(self) -> None:
        """Every listed fixture passes ``check_file``, not merely ``load_fixture``.

        ``COMMITTED_FIXTURES`` is the exact inventory that ``--list-fixtures``
        advertises. A document added to or edited in that inventory must still
        satisfy the offline smoke check: a schema/``valid_calls`` disagreement
        would otherwise leave a broken fixture listed while tests that only
        load it stay green. The required tools differ per surface, so every
        listed name carries its own spec; a newly listed name without a spec
        fails here instead of being skipped. Stdlib-only and offline: the
        helper reads local files only, with no subprocess, socket or model.
        """
        required_tools_by_fixture: dict[str, tuple[str, ...]] = {
            "default": mcp_smoke.REQUIRED_TOOLS,
            "recovered": mcp_smoke.REQUIRED_TOOLS,
            "coord-read-only": ("sg_agent_list", "sg_observations"),
            "coord-rw": (
                "sg_agent_list", "sg_observations", "sg_write_observation",
                "sg_claim", "lease_acquire", "lease_release", "sg_register_agent",
            ),
        }
        # No listed fixture may escape the check: the specs must cover the
        # exact inventory, no more and no less.
        self.assertEqual(
            set(required_tools_by_fixture),
            set(mcp_smoke.COMMITTED_FIXTURES),
            "a listed fixture has no required-tools spec (or a spec is stale)",
        )

        def assert_inventory_passes(registry: dict[str, Path]) -> None:
            for name, path in registry.items():
                self.assertTrue(path.is_file(), f"{name}: missing fixture {path}")
                # check_file loads AND validates. load_fixture alone would not
                # catch a drifted schema/calls pair.
                errors = check_file(path, required_tools=required_tools_by_fixture[name])
                self.assertEqual(
                    errors, [],
                    f"{name} ({path}) is listed but fails check_file: {errors}",
                )

        assert_inventory_passes(mcp_smoke.COMMITTED_FIXTURES)

        # Non-vacuous control: a drifted document that is still listed must
        # fail the very same check. A formerly valid call now validates cleanly
        # with no arguments, so check_file reports the stale fixture.
        drifted = copy.deepcopy(self.document)
        drifted["valid_calls"][0]["arguments"] = {}
        with tempfile.TemporaryDirectory() as tmp:
            bad_path = Path(tmp) / "mcp_graph_sensing_tools.json"
            bad_path.write_text(json.dumps(drifted), encoding="utf-8")
            mutated = dict(mcp_smoke.COMMITTED_FIXTURES)
            mutated["default"] = bad_path
            with self.assertRaises(AssertionError):
                assert_inventory_passes(mutated)

    def test_missing_unreadable_and_malformed_fixtures(self) -> None:
        document, errors = load_fixture(Path("does-not-exist.json"))
        self.assertIsNone(document)
        self.assertTrue(errors and "cannot read fixture" in errors[0])

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text("{not json", encoding="utf-8")
            self.assertIn("invalid JSON", check_file(path)[0])

    def test_nonexistent_file_path_exits_nonzero_with_clear_error(self) -> None:
        """A missing path must fail loudly, never pass a silent smoke check.

        The registered flag is ``--fixture``; ``--file`` is not an alias, so the
        stdlib argparse helper rejects it. Either way a nonexistent document
        must yield a non-zero exit and an error naming the path, and must never
        print the ``ok`` success line. Call ``main`` directly: the helper is
        stdlib-only and offline, so no subprocess, socket, or model is needed.
        """
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing-tools.json"
            self.assertFalse(missing.exists())

            for flag in ("--fixture", "--file"):
                with self.subTest(flag=flag):
                    stdout, stderr = io.StringIO(), io.StringIO()
                    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                        try:
                            code = main([flag, str(missing)])
                        except SystemExit as exc:  # argparse rejects an unknown flag
                            code = exc.code
                    self.assertNotEqual(code, 0)
                    self.assertNotIn("ok", stdout.getvalue())
                    self.assertIn(str(missing), stderr.getvalue())
                    self.assertTrue(
                        "FAIL" in stderr.getvalue() or "error:" in stderr.getvalue(),
                        stderr.getvalue(),
                    )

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
