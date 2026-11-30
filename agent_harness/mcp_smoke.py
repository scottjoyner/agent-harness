"""Offline smoke checks for committed MCP tool schemas.

When a model node such as ``x1-370`` is offline there is no live MCP server to
call. The schemas that were committed earlier are still available, though, and
they are exactly what a tool-calling adapter is trained/prompted against. This
module validates committed ``tools/list`` documents locally (the offline
snapshot and a fixture of the restored SensorGraph endpoint):

* the document is structurally a valid MCP tool list;
* the graph and sensing tools the harness relies on are present;
* the fixture's ``valid_calls`` conform to their declared ``inputSchema``;
* the fixture's ``invalid_calls`` are still rejected (so a loosened schema
  cannot silently make a negative case pass); and
* a write/claim (``-rw``) surface is rejected unless the fixture itself carries
  an explicit, fixture-only owner-authorization flag.

No model, endpoint, socket, or third-party package is involved: this is a
fast, deterministic schema/fixture agreement check. Run it with::

    python -m agent_harness.mcp_smoke
    python -m agent_harness.mcp_smoke --fixture path/to/tools.json
    python -m agent_harness.mcp_smoke --list-fixtures

See ``docs/MCP-SMOKE.md`` for the fixture format and intended workflow.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

# The bundled fixtures live with the tests, not in site-packages: this helper
# is for checking committed schemas from a checkout. Any other document can be
# passed with --fixture.
_FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
DEFAULT_FIXTURE = _FIXTURES / "mcp_graph_sensing_tools.json"
# Fixture of the SensorGraph tools/list restored on node x1-370. It carries the
# same tool contract as DEFAULT_FIXTURE plus the recovered endpoint metadata.
RECOVERED_FIXTURE = _FIXTURES / "mcp_sensorgraph_x1_370_recovered.json"
# Synthetic coord fixtures (read-only and owner-gated RW surfaces). They need
# explicit `required_tools` and, for RW, a fixture-only owner authorization, but
# they are committed fixtures and must be discoverable via --list-fixtures.
COORD_READ_ONLY_FIXTURE = _FIXTURES / "mcp_sensorgraph_coord_read_only.json"
COORD_RW_FIXTURE = _FIXTURES / "mcp_sensorgraph_coord_rw.json"

# Committed fixtures available for offline smoke checks, keyed by short name.
# Keep this in sync with tests/fixtures/mcp_*.json: --list-fixtures is the
# inventory of everything a clean checkout can check offline.
COMMITTED_FIXTURES: dict[str, Path] = {
    "default": DEFAULT_FIXTURE,
    "recovered": RECOVERED_FIXTURE,
    "coord-read-only": COORD_READ_ONLY_FIXTURE,
    "coord-rw": COORD_RW_FIXTURE,
}

# Tool names the harness expects from the graph/sensing MCP server.
REQUIRED_TOOLS = ("graph.query", "sensing.read")

# Tools whose names carry a write/claim/lease marker belong to the owner-gated
# ``sensorgraph-coord-rw`` surface, not to the default read-only surface.
_MUTATING_TOOL_MARKERS = (
    "write", "mutate", "claim", "activate", "acquire",
    "renew", "release", "register", "ack", "event", "-rw",
)

# Owner authorization is read from the fixture document ONLY. It is never
# sourced from live config, an environment variable, or a runtime flag: this
# helper is an offline check and must not be satisfiable by ambient state.
OWNER_AUTHORIZATION_KEY = "owner_authorization"


def is_mutating_tool(name: str) -> bool:
    """True when a tool name advertises a write/claim/lease mutation."""
    lowered = name.lower()
    return any(marker in lowered for marker in _MUTATING_TOOL_MARKERS)


def mutating_tool_names(document: dict[str, Any]) -> list[str]:
    """Return advertised tool names that belong to the owner-gated RW surface."""
    return [
        tool["name"]
        for tool in document.get("tools", [])
        if isinstance(tool, dict)
        and isinstance(tool.get("name"), str)
        and is_mutating_tool(tool["name"])
    ]


def owner_authorized(document: dict[str, Any]) -> bool:
    """True only when the fixture document explicitly authorizes the owner."""
    flag = document.get(OWNER_AUTHORIZATION_KEY)
    return isinstance(flag, dict) and flag.get("authorized") is True

# JSON Schema primitive types we understand. "bool" is deliberately excluded
# from the integer/number checks below because Python treats it as an int.
_JSON_TYPES: dict[str, Any] = {
    "string": str,
    "number": (int, float),
    "integer": int,
    "boolean": bool,
    "object": dict,
    "array": list,
    "null": type(None),
}


def load_fixture(path: str | Path) -> tuple[dict[str, Any] | None, list[str]]:
    """Load a JSON fixture, returning ``(document, errors)``."""
    try:
        raw = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        return None, [f"cannot read fixture {path}: {exc}"]
    try:
        document = json.loads(raw)
    except json.JSONDecodeError as exc:
        return None, [f"invalid JSON in fixture {path}: {exc}"]
    if not isinstance(document, dict):
        return None, [f"fixture {path} must contain a JSON object"]
    return document, []


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def validate_schema(document: dict[str, Any], *, required_tools: tuple[str, ...] = REQUIRED_TOOLS) -> list[str]:
    """Check the structural shape of an MCP ``tools/list`` document."""
    errors: list[str] = []
    tools = document.get("tools")
    if not isinstance(tools, list) or not tools:
        return ["'tools' must be a non-empty list"]

    seen: set[str] = set()
    for index, tool in enumerate(tools):
        label = f"tools[{index}]"
        if not isinstance(tool, dict):
            errors.append(f"{label}: must be an object")
            continue
        name = tool.get("name")
        if not isinstance(name, str) or not name:
            errors.append(f"{label}: 'name' must be a non-empty string")
        else:
            if name in seen:
                errors.append(f"{label}: duplicate tool name {name!r}")
            seen.add(name)
            label = f"tool {name!r}"
        if not isinstance(tool.get("description"), str) or not tool["description"]:
            errors.append(f"{label}: 'description' must be a non-empty string")

        schema = tool.get("inputSchema")
        if not isinstance(schema, dict):
            errors.append(f"{label}: 'inputSchema' must be an object")
            continue
        if schema.get("type") != "object":
            errors.append(f"{label}: inputSchema.type must be 'object'")
        properties = schema.get("properties", {})
        if not isinstance(properties, dict):
            errors.append(f"{label}: inputSchema.properties must be an object")
            continue
        for prop, spec in properties.items():
            if not isinstance(spec, dict):
                errors.append(f"{label}.{prop}: property spec must be an object")
                continue
            kind = spec.get("type")
            if kind not in _JSON_TYPES and "enum" not in spec:
                errors.append(f"{label}.{prop}: unsupported type {kind!r}")
        required = schema.get("required", [])
        if not isinstance(required, list) or not all(isinstance(item, str) for item in required):
            errors.append(f"{label}: inputSchema.required must be a list of strings")
        else:
            for item in required:
                if item not in properties:
                    errors.append(f"{label}: required property {item!r} is not declared")
        if schema.get("additionalProperties") not in (None, True, False):
            errors.append(f"{label}: only boolean additionalProperties is supported")

    for name in required_tools:
        if name not in seen:
            errors.append(f"required tool {name!r} is missing")
    return errors


def validate_arguments(schema: dict[str, Any], arguments: Any) -> list[str]:
    """Validate a tool call's arguments against a tool's ``inputSchema``."""
    errors: list[str] = []
    if not isinstance(arguments, dict):
        return ["arguments must be an object"]

    properties = schema.get("properties", {})
    required = schema.get("required", [])
    for name in required:
        if name not in arguments:
            errors.append(f"missing required property {name!r}")

    for name, value in arguments.items():
        if name not in properties:
            if schema.get("additionalProperties") is False:
                errors.append(f"unknown property {name!r}")
            continue
        spec = properties[name]
        kind = spec.get("type")
        expected = _JSON_TYPES.get(kind) if kind is not None else None
        if expected is not None:
            valid = _is_number(value) if kind in ("number", "integer") else isinstance(value, expected)
            if kind == "integer" and valid:
                valid = isinstance(value, int) and not isinstance(value, bool)
            if not valid:
                errors.append(f"{name!r} must be a {kind}")
                continue
        choices = spec.get("enum")
        if choices is not None and value not in choices:
            errors.append(f"{name!r} must be one of {choices}")
        if _is_number(value) or isinstance(value, bool):
            number = value
            minimum = spec.get("minimum")
            maximum = spec.get("maximum")
            if minimum is not None and isinstance(minimum, (int, float)) and number < minimum:
                errors.append(f"{name!r} must be >= {minimum}")
            if maximum is not None and isinstance(maximum, (int, float)) and number > maximum:
                errors.append(f"{name!r} must be <= {maximum}")
    return errors


def _tool_by_name(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {tool["name"]: tool for tool in document["tools"] if isinstance(tool, dict) and isinstance(tool.get("name"), str)}


def run_smoke(document: dict[str, Any], *, required_tools: tuple[str, ...] = REQUIRED_TOOLS) -> list[str]:
    """Return all schema/fixture disagreements; an empty list means success."""
    # Owner gate: a synthetic tools/list that advertises write/claim tools is
    # rejected unless the fixture itself carries the explicit authorization.
    # The flag is fixture-only (never live config), so this stays an offline
    # check rather than an authorization escalation.
    mutating = mutating_tool_names(document)
    if mutating and not owner_authorized(document):
        return [
            "write/claim tools " + ", ".join(repr(name) for name in mutating)
            + f" require explicit {OWNER_AUTHORIZATION_KEY} in the fixture"
        ]

    errors = validate_schema(document, required_tools=required_tools)
    if errors:
        return errors

    tools = _tool_by_name(document)
    valid_calls = document.get("valid_calls", [])
    invalid_calls = document.get("invalid_calls", [])
    if not isinstance(valid_calls, list) or not isinstance(invalid_calls, list):
        return ["'valid_calls' and 'invalid_calls' must be lists"]

    for index, call in enumerate(valid_calls):
        label = f"valid_calls[{index}]"
        if not isinstance(call, dict) or call.get("tool") not in tools:
            errors.append(f"{label}: unknown tool {call.get('tool') if isinstance(call, dict) else call!r}")
            continue
        call_errors = validate_arguments(tools[call["tool"]]["inputSchema"], call.get("arguments"))
        errors.extend(f"{label}: {problem}" for problem in call_errors)

    for index, call in enumerate(invalid_calls):
        label = f"invalid_calls[{index}]"
        if not isinstance(call, dict) or call.get("tool") not in tools:
            errors.append(f"{label}: unknown tool {call.get('tool') if isinstance(call, dict) else call!r}")
            continue
        if not validate_arguments(tools[call["tool"]]["inputSchema"], call.get("arguments")):
            errors.append(f"{label}: expected rejection but arguments validated cleanly (stale fixture?)")

    return errors


def check_file(path: str | Path, *, required_tools: tuple[str, ...] = REQUIRED_TOOLS) -> list[str]:
    """Convenience helper: load ``path`` and run the smoke check."""
    document, errors = load_fixture(path)
    if document is None:
        return errors
    return run_smoke(document, required_tools=required_tools)


def validate_fixture_registry(
    registry: dict[str, Path] | None = None,
) -> list[str]:
    """Return errors when the fixture registry is not one-name-per-file.

    ``--list-fixtures`` is a closed inventory of the documents a clean
    checkout can check offline. Two short names pointing at the same file
    would advertise the same document twice and make the inventory ambiguous,
    so the helper rejects such a registry. This is an offline, stdlib-only
    invariant check: it compares paths only and never reads a file, opens a
    socket, or loads a model. A caller can pass ``registry`` to check a
    candidate mapping before installing it.
    """
    if registry is None:
        registry = COMMITTED_FIXTURES
    errors: list[str] = []
    by_path: dict[str, list[str]] = {}
    for name, path in registry.items():
        key = str(Path(path).resolve())
        by_path.setdefault(key, []).append(name)
    for key, names in by_path.items():
        if len(names) > 1:
            errors.append(
                f"duplicate fixture file {key} registered as "
                + ", ".join(repr(name) for name in sorted(names))
            )
    return errors


def list_fixtures() -> list[str]:
    """Return display lines naming each committed fixture and its path."""
    return [f"{name}: {path}" for name, path in COMMITTED_FIXTURES.items()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate a committed MCP graph/sensing tool schema offline.")
    parser.add_argument(
        "--fixture",
        type=Path,
        default=DEFAULT_FIXTURE,
        help=f"tools/list fixture to validate (default: {DEFAULT_FIXTURE})",
    )
    parser.add_argument(
        "--list-fixtures",
        action="store_true",
        help="print the committed fixture names/paths and exit",
    )
    args = parser.parse_args(argv)

    if args.list_fixtures:
        problems = validate_fixture_registry()
        if problems:
            for problem in problems:
                print(f"FAIL {problem}", file=sys.stderr)
            return 1
        for line in list_fixtures():
            print(line)
        return 0

    errors = check_file(args.fixture)
    if errors:
        for error in errors:
            print(f"FAIL {error}", file=sys.stderr)
        print(f"mcp smoke: {len(errors)} problem(s) in {args.fixture}", file=sys.stderr)
        return 1
    print(f"mcp smoke: ok ({args.fixture})")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
