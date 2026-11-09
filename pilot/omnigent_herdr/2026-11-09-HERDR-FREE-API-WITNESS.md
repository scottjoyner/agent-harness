# HERDR free-API inventory: physical read-only witness (2026-11-09)

Scope: x1-370 Fleet Commander, SSH to Lenovo and Destroyer; no authenticated
model APIs, provider metadata probes, inference, account/billing/config changes,
agent starts, installs, merges, pushes, or deployments.

## Lenovo (intended host)

- SSH connected to `scott-Lenovo-ideapad-330S-15IKB`.
- Private prefix `~/.local/share/herdr-omnigent-lenovo-pilot/bin` exists,
  including HERDR, Omnigent, Kilo, Claude, Codex, OpenCode, tmux, freebuff,
  blink and cmd-acp targets. The noninteractive SSH PATH omitted this prefix.
- With `bin`, `node/bin`, and `~/.opencode/bin` on the transient PATH,
  `work/preflight.py --json` returned `configuration_valid=true`,
  `bootstrap_ready=true`, `missing_cli=[]`, and `dispatch_ready=false`.
  Model pins, auth/quota and independent reviewer were not verified.
- The reviewed source of `sandbox_probe.py` was streamed through SSH stdin
  without installing a file; its temporary bubblewrap test returned
  `sandbox_verified=false` with
  `bwrap: loopback: Failed RTM_NEWADDR: Operation not permitted`.
- About 7.6 GiB memory available; AppArmor userns restriction enabled.
  No policy change was attempted.

## Destroyer (alternate candidate only)

- SSH connected to `destroyer`; the same reviewed temporary filesystem
  and network denial probe returned `sandbox_verified=true`, while
  `agent_dispatch_authorized=false` remained unchanged.
- About 6.1 GiB available memory at check time, nonzero load.
- A second, stricter reviewed test passed on 2026-11-09 with a minimal
  /usr root, no host home, denied private-file reads and outside writes,
  denied network egress, isolated PIDs, dropped capabilities and NoNewPrivs.
  It reports strict_isolation_passed=true, network_available_to_agent=false,
  agent_dispatch_authorized=false, errors=[].
- The pilot explicitly targets Lenovo; this does NOT approve relocation,
  any credentials, model dispatch, or additional concurrency. Strict
  network denial also means hosted free APIs remain unreachable.

## x1-370 services

- `9router-free-poc-provider.service`: a timer-triggered **oneshot**,
  `Result=success`, `ExecMainStatus=0`. Inactive after successful exit is
  normal; this is not a failed long-running provider.
- `9router-free-poc-dashboard.service` and
  `fleet-opencode-delivery.service`: `active/running`.
- `opencode-coverage.service` and `opencode-fleet-verify.service`:
  `failed`, `ExecMainStatus=1`; no root cause established from bounded
  non-sensitive log classification. Neither failure proves HERDR used an API.
- No current authenticated traffic, vendor-side zero-charge statements,
  independently signed HERDR execution receipts, or confidential model
  prompts were inspected.

## Research artifact

`free_api_candidates.json`: exact product-specific model candidates;
direct/API, OpenCode-only, Zen, 9router/OmniRoute aggregators and unknown
products are separated. No entry authorizes dispatch.

`free_api_readiness.py`: strictly offline, zero-network usage-claim
reconciler. Accepts optional operator-supplied JSONL only; even fake
successful receipts cannot grant account entitlement or execution authority.
Initial audit reports **no claims ingested**, not that every provider has
zero actual traffic. The authoritative fact is **usage unverified**.

Stop condition: no paid fallback, console-to-Zen rate transfer, unconstrained
model aliases, unsolicited metadata scans, or AppArmor relaxation.

## 2026-11-09 incremental read-only attribution review

A separate Auto-Router research worktree at `bbadc72` documents the
internal `router.execution_stage.completed` event payload and strict
provider-reported token accounting. The new offline
`auto_router_herdr_projection.py` maps only explicitly tagged HERDR
final-stage events with exact product/model IDs. Missing or ambiguous source
records fail closed, and the projection **cannot** independently prove
inference, zero charges, privacy guarantees, or authorization. No actual
provider or HERDR execution records were ingested in this check.

## Network-denied integration execution (Destroyer)

The exact research files `free_api_candidates.json`,
`free_api_readiness.py`, and `auto_router_herdr_projection.py` were
transported through existing SSH as disposable, source-only tar contents
to a private temporary directory on Destroyer. The guarded projection
was then run under rootless Bubblewrap with a minimal root, no network,
no host-home mount, all Linux capabilities dropped, and its only code
mount read-only. It returned decision HOLD, zero provider requests,
zero external billing verification and zero independent source custody
verification. The source scratch directory was deleted by the shell trap.
No HERDR model or real account token was used. This qualifies only
the offline audit's ability to run in the strict sandbox.

Auto-Router event projection additionally rejects ambiguous JSONL,
unhashable product/model identities, and fabricated token/agent fields.

## 08:22 America/New_York supplementary live audit

x1-370 original HERDR branch remains \`bc32d01\`, research worktree
\`706dd49\` before this change, both originally clean. Live SSH found
no HERDR, Omnigent, OpenCode, Kilo, Command Code or BuffLINK processes
on Lenovo or Destroyer. Re-running Lenovo's local preflight with the
pilot's private PATH found \`configuration_valid=true\`,
\`bootstrap_ready=true\`, \`dispatch_ready=false\`,
\`model_pins_verified=false\`, no missing executables.

9router's provider service is a timer-driven successful one-shot, not
a persistent execution worker. OpenCode delivery is running, but that
does not establish HERDR execution or zero-billing proof. No
authenticated request, inference, credential, merge, config, or host
security change was performed.

Current official documents distinguish Cloudflare's free daily Neuron
allocation (positive token unit prices) and Groq Free account status
from product-specific published $0 token rates. The offline catalog
and validator were corrected accordingly. These are provider
classification changes in the **research artifact**, not externally
new free-first routing alerts and not watch notification authority.

## Physical AF_UNIX exact-model shadow broker — November 9

Existing \`egress_broker_probe.py\` ran against live Destroyer:
\`synthetic_socket_verified=true\`,
\`broker_peer_uid_verified=true\`,
\`sandbox_direct_network_denied=true\`,
\`sandbox_host_secret_unreadable=true\` and
\`provider_requests_forwarded=0\`.

New \`free_egress_shadow.py\` ran against Destroyer with real
metadata-only broker and fixed synthetic guest messages over the
same isolated socket pattern. It reported \`candidate_exchange_passed=true\`,
\`process_privileges_isolated=true\`, direct network denied, private
host files denied and zero provider requests. Cross-product and alias
attempts were rejected; independently verified execution/lease owner
and provider billing remained false. The candidate queue returns seven
distinct quota pools, all HOLD; neither this run nor the queue uses
any API credential or external LLM service.

## Native HERDR 0.9.1 boot witness — November 9

The installed Lenovo HERDR ELF had SHA-256
\`2a02fed16beb651ef006e1d43f048f652ca4dc58ad053cd2d44450563d5c54b7\`.
In a disposable Destroyer Bubblewrap sandbox it passed read-only
\`--version\`, \`--help\`, and \`status\`; \`herdr status\` reports
\`server: not running\`, protocol version 22. The new
\`native_herdr_readiness.py\` reproduced this with explicit
\`real_herdr_binary_introspection_passed=true\`,
\`binary_identity_verified=true\`, \`herdr_server_running=false\`,
\`provider_requests_sent=0\`, \`model_egress_authorized=false\`,
and \`agent_dispatch_authorized=false\`; its errors array was empty.

This is **actual HERDR executable startup**, not an agent session,
user task, model inference, account-qualified free entitlement, or
production permission. The user HOME, system services, AppArmor,
provider credentials, schedules and running router were untouched.

## Read-only Xwing OpenCode attribution discovery

A one-shot immutable SQLite metadata audit over Xwing's existing
OpenCode legacy \`session\` table identified free-labelled client
model use, but no HERDR/Omnigent session name markers in that legacy
table. The present OpenCode auth file had provider entries for Google
and OpenRouter; that proves neither account entitlement nor zero bills.
No raw prompts, session titles, secrets, credentials or personal
project paths were copied into this repository.

Two new offline-only source files
\`opencode_local_usage_audit.py\` and
\`reconcile_client_free_evidence.py\` preserve the distinction between
local client activity, configured provider entries, exact product IDs,
HERDR agent session attribution and external billing. In particular,
the OpenCode provider label alone cannot resolve Console vs Zen, and
a missing provider's auth-file entry is not evidence the whole fleet
lacks credentials. All operational routing gates remain HOLD.
