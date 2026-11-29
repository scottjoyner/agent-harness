# Offline MCP schema smoke check

`agent_harness.mcp_smoke` validates a **committed** MCP `tools/list` document
against a local fixture. It never opens a socket, calls a model, or imports a
third-party package, so it works when a model node (for example `x1-370`) is
offline and the only evidence available is what was committed to the repo.

## Why

A tool-calling adapter is only as good as the schema it was prompted with. If
the graph/sensing MCP schema changes but the committed snapshot and its example
calls do not, the mismatch is invisible until a live server is available. This
check keeps that agreement honest on a clean checkout, in CI, and on an
air-gapped machine.

## Run it

Fastest possible check (no endpoint, about a millisecond):

```bash
python -m agent_harness.mcp_smoke
# mcp smoke: ok (.../tests/fixtures/mcp_graph_sensing_tools.json)
```

Validate some other committed schema document:

```bash
python -m agent_harness.mcp_smoke --fixture path/to/tools.json
```

Two fixtures ship with the helper, both checked offline:

- `tests/fixtures/mcp_graph_sensing_tools.json` — the original snapshot taken
  while the `x1-370` node was offline.
- `tests/fixtures/mcp_sensorgraph_x1_370_recovered.json` — a fixture of the
  SensorGraph `tools/list` restored on `x1-370`. It carries recovered endpoint
  metadata but the **same tool contract** (identical `tools`, `valid_calls` and
  `invalid_calls`) as the offline snapshot. This is a test fixture only: it does
  not assert that any `x1-370` source code or live endpoint has been recovered
  or committed.

```bash
python -m agent_harness.mcp_smoke --fixture tests/fixtures/mcp_sensorgraph_x1_370_recovered.json
```

A third fixture, `tests/fixtures/mcp_sensorgraph_coord_read_only.json`, is a
**synthetic** `tools/list` for the read-only `sensorgraph-coord` MCP surface
derived from committed sensorgraft docs. It advertises only the two read tools
`sg_agent_list` / `sg_observations`, and a focused offline test asserts that no
write/claim/activate tool is advertised. It is not a graph/sensing document, so
validate it with an explicit tool set (the CLI default requires `graph.query`
and `sensing.read`):

```python
from agent_harness.mcp_smoke import check_file

errors = check_file(
    "tests/fixtures/mcp_sensorgraph_coord_read_only.json",
    required_tools=("sg_agent_list", "sg_observations"),
)
```

A fourth fixture, `tests/fixtures/mcp_sensorgraph_coord_rw.json`, is a
**synthetic** `tools/list` for the owner-gated `sensorgraph-coord-rw` surface.
Alongside the two read tools it advertises write/claim/lease tools
(`sg_write_observation`, `sg_claim`, `lease_acquire`, `lease_release`,
`sg_register_agent`). The smoke helper **rejects** any document advertising
those tools unless the fixture itself carries an explicit, fixture-only
`owner_authorization` flag (`{"authorized": true, "scope": "owner-only"}`).
The flag lives only in the fixture: no environment variable or live config can
satisfy the gate, and the fixture labels itself `synthetic`/`fixture_only` so it
cannot be mistaken for an enabled live surface. Validate it with an explicit
tool set as for the read-only fixture:

```python
from agent_harness.mcp_smoke import check_file

errors = check_file(
    "tests/fixtures/mcp_sensorgraph_coord_rw.json",
    required_tools=(
        "sg_agent_list", "sg_observations", "sg_write_observation",
        "sg_claim", "lease_acquire", "lease_release", "sg_register_agent",
    ),
)
```

A non-zero exit status and one `FAIL <reason>` line per problem mean the
document and fixture disagree. As a library:

```python
from agent_harness.mcp_smoke import check_file

errors = check_file("path/to/tools.json")  # [] means the smoke check passed
```

## What it checks

1. `tools` is a non-empty list; every tool has a name, description and an
   object `inputSchema`; required properties are declared; property types are
   JSON Schema primitives; duplicate names are rejected.
2. The tools the harness depends on — `graph.query` and `sensing.read` — are
   present. Set `required_tools=` on `run_smoke`/`check_file` to change that.
3. Every entry in `valid_calls` names a known tool and its `arguments` satisfy
   that tool's `inputSchema`: required keys, primitive types, `enum`,
   `minimum`/`maximum`, and `additionalProperties: false`.
4. Every entry in `invalid_calls` is *still rejected*. If a loosened schema
   makes a negative case pass, the fixture is flagged as stale rather than
   silently accepted.

Supported `inputSchema` keywords: `type`, `properties`, `required`,
`additionalProperties` (boolean), `enum`, `minimum`, `maximum`, `default`
(documentation only). This is deliberately a smoke check, not a complete JSON
Schema validator.

## Fixture format

See [`tests/fixtures/mcp_graph_sensing_tools.json`](../tests/fixtures/mcp_graph_sensing_tools.json)
for the full example. Shape:

```json
{
  "tools": [
    {
      "name": "graph.query",
      "description": "Run a read-only Cypher query against the knowledge graph.",
      "inputSchema": {
        "type": "object",
        "properties": {"cypher": {"type": "string"}},
        "required": ["cypher"],
        "additionalProperties": false
      }
    }
  ],
  "valid_calls": [{"tool": "graph.query", "arguments": {"cypher": "RETURN 1"}}],
  "invalid_calls": [
    {"tool": "graph.query", "arguments": {}, "reason": "missing cypher"}
  ]
}
```

`reason` is documentation only; the check does not parse it.

## Tests

The helper's own tests are offline and fast:

```bash
python -m unittest tests.test_mcp_smoke -v
python -m unittest discover -s tests -p 'test_*.py'   # includes it
```

One test parses the helper's AST and asserts it imports no network/model
clients, so the "offline" property cannot regress unnoticed.
