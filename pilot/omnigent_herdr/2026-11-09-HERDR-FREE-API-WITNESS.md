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

## Genuine HERDR-managed OpenCode session, network-denied (later Nov 9)

A fixed, opt-in, hash-pinned executable canary on Destroyer demonstrated
a real named HERDR server session, socket, shell pane, and OpenCode CLI
1.18.34. HERDR successfully ran \`opencode --version\` inside its managed
pane. \`herdr agent start freeworker --kind opencode\` exited 0 and the
live \`herdr agent list\` returned one named \`freeworker\` agent.
The canary used a private temporary home and rootless Bubblewrap with
a minimal filesystem, no host HOME or credentials, network unshared,
CapEff=0, and NoNewPrivs=1. The temporary binaries, process tree and
state were discarded at test completion. It generated no model output,
called no provider, and created no production agent.
This proves genuine HERDR agent process management, not free API
utilization or account billing eligibility. Those remain HOLD.

## Safe post-canary cleanup and existing account-entry presence

A second Fleet Commander read-only inspection after the approved
disposable namespace ended showed zero HERDR, Omnigent or OpenCode
processes on Destroyer and no remaining disposable canary folders.
The source worktree and the original agent-harness worktree were clean.

Without printing tokens or auth values, the existing local OpenCode
\`auth.json\` showed an OpenRouter credential entry on Destroyer and
OpenRouter plus Google entries on Xwing. No OpenCode credential file
was found on Lenovo. These findings are **presence-only** in one
application, not account authorization, current free tier, actual
model pricing at request time, zero provider bills, privacy approval,
or permission to export the credentials into the isolated guest.

Destroyer therefore has the physically tested HERDR agent-management
path and a potential account custodian for the *first* separately
approved OpenRouter \`:free\` canary, but no external broker is authorized.
The 7 distinct candidate quota groups remain unadmitted. Do not treat
an OpenCode session, historical free-labelled use or a stored key
as independently witnessed HERDR API utilization.

## Live unauthenticated OpenRouter catalog rate witness

Destroyer performed exactly two read-only public OpenRouter model
catalog requests. Exact IDs \`liquid/lfm-3-1.7b:free\` and
\`google/gemma-4-26b-a4b-it:free\` both resolved uniquely, returned
price strings of zero for text input/output, and yielded no errors.
The new bounded, redirect-denying, noncredentialed
\`live_public_free_catalog.py\` provides reproducibility.

No provider key or paid route was accessed. An authenticated
account-limit GET was blocked by environment safety controls; the
live account quota and HERDR inference gates remain HOLD. The
original HERDR session tests, local free provider observations,
and no-production-change boundaries are unaffected.

## Afternoon: eight candidate pools, public catalogs, no account dispatch

NVIDIA Build's first-party public GLM-5.3-Flash trial endpoint with exact
API model ID \`z-ai/glm-5.3-flash\` was added as an **eighth candidate
quota group**, explicitly classed development/trial only. Neither
Destroyer, Xwing nor Lenovo had an NVIDIA entry in the OpenCode auth
file inspected for this research; no provider-wide credential claim was
made. Free development endpoints are not assumed permanent zero-rate
production APIs.

Destroyer performed one unauthenticated, read-only HTTPS GET to
OpenCode's official public \`/inference/v1/models\` catalog.
\`live_public_opencode_catalog.py\` uniquely found all four pinned
Console free IDs out of 84 listed entries. Xwing \`opencode models\`
also listed the exact identifiers for the pinned OpenRouter and four
Console models plus \`opencode/big-pickle\`, but not the proposed
NVIDIA provider model ID. These were model-listing checks only; none
submitted an inference prompt or copied a credential.

An intentional one-shot model-pin negative canary ran OpenCode in a
disposable Bubblewrap namespace, with no network or credentials,
explicit exact \`openrouter/liquid/lfm-3-1.7b:free\` model selection
and synthetic \`Reply READY\` input. The process timed out after
eight seconds without model text, and the temporary sandbox was
discarded. This timeout is not a successful HERDR model request or
provider consumption proof. All real API egress and billing gates
remain HOLD.

## Real anonymous OVH model-generation receipt (late afternoon November 9)

Destroyer successfully completed **one** exact-model Mistral Small 3.2
anonymous OVH POST with a public synthetic prompt, 16 output-token cap,
fixed host/path, empty provider auth and no paid fallback. The actual
HERDR 0.9.1 process controlled the pane that issued the AF_UNIX
broker request, and its compact hash return receipt matched the
broker's response. The OVH endpoint returned HTTP 200 with nonempty
model text, confirming genuine external inference.
The research result reported \`herdr_attributed=true\`,
\`herdr_broker_roundtrip_verified=true\`,
\`model_response_received=true\` and
\`provider_requests_sent=1\`.

The first gpt-oss-20b model attempt returned a TimeoutError and
was never counted as a successful generation. A corrected offline
Unix-socket receipt test passed with zero provider calls before
the successful Mistral invocation.

The host and guest ran in disposable directories with no home or
credentials visible in the guest, no direct guest networking, no
repository state changes and no persistent HERDR worker. The
provider invoice and independent identity/lease custody gates
remain unverified. The local return hash is not a signed
third-party receipt. Production routing remains HOLD.

## Three external provider-model turn PASS results — late November 9

The physical HERDR->AF_UNIX one-shot broker boundary was reused for
two additional distinct anonymous services, with the same
hash-verified HERDR 0.9.1 binary and network-unshared guest:

- **Kilo**: anonymous \`kilo-auto/free\` returned HTTP 200 with no
  usable content, not counted. After checking the first-party
  public gateway catalog, pinned exact
  \`cohere/north-mini-code:free\` returned HTTP 200 with
  nonempty text, matching HERDR/broker receipt and no credentials.
- **AI Horde**: an anonymous public-model GET found the exact
  volunteer model \`koboldcpp/Llama-3.2-1B-Instruct\`.
  The fixed public synthetic HERDR task returned HTTP 200,
  nonempty model text and matching local broker receipt.
  Its worker is volunteer-operated; no private data was used.
- **OVH**: the earlier pinned Mistral Small 3.2 synthetic canary
  returned HTTP 200, nonempty text and matching local receipt.

This creates **three confirmed one-off HERDR-attributed external
inference responses** from OVH, Kilo's free gateway and AI Horde.
It does not validate output correctness, show persistent ongoing
dispatch, create provider invoice evidence, or establish a direct
Cohere, Google, Groq, OpenRouter or NVIDIA account entitlement.

Research admission stays HOLD, no production service touched.
Machine-readable data is in
\`2026-11-09-ANONYMOUS-HERDR-EXECUTION.json\`.

## Controlled per-route supervisor accepted on Destroyer (16:xx ET)

Source-controlled supervisor has a fixed 3-route allowlist and no
production payload capability. 13 focused offline unit tests passed,
covering once/day cutoff, fail-before-network, hash mismatch, torn
journal, crash-before-result, duplicate prevention, symlink rejection,
private permissions, disallowed routes and zero-mock attribution.
Destroyer accepted a real HERDR isolated pane with the offline broker
and one start/mock_pass receipt pair. In a separately disposable test
directory it dispatched exactly one live anonymous Kilo
cohere/north-mini-code:free request and recorded start/canary_pass.
An immediate duplicate returned nonzero without another request.
These test-specific journals were removed during cleanup, so they are
not a persistent cross-fleet rate-limit or independent receipt ledger.

No running service, production route, host security setting, credential,
existing 9Router timer, free routing watch or GitHub main branch was
modified. All admission decisions remain HOLD; this is research-only
on-demand safety scaffolding.

## Persistent daily research state and stricter answer-quality gate

Private Destroyer research state was initialized with three prior
observations sourced from the previously written November 9
machine-readable HERDR canary evidence. These are explicitly
historical records, not invented pre-dispatch receipts. A second
historical import failed closed. The persistent read-only plan found
zero available routes for another November 9 synthetic call, and a
real-mode repeat attempt was rejected before any API request.

All three anonymous provider canaries now evaluate a strict answer
to the fixed ORBIT test. The supervisor refuses nonempty but wrong
answers, consumes their attempt, and does not retry. Previous live
one-shot observations did not measure this quality criterion.
No production config, host security setting, account credential,
model pricing or scheduled service was changed.

## Read-only shared-consumer evidence plus Kilo charge acceptance

x1-370 reconciled its private 9router receipt ledger with the
Destroyer persistent read-only HERDR plan. Matching attempt IDs
showed zero unmatched relevant 9router starts/results, zero
November 9 9router calls for OVH, Kilo or Horde, and one prior
HERDR observation on each. Source output retained only approved
aggregate fields at
2026-11-09-CROSS-CONSUMER-FREE-USE-AUDIT.json.
No prompt, credential, session ID or raw provider response was
transferred into the research artifact.

The future Kilo canary now requires response usage fields showing
integer zero microdollar cost, explicit non-BYOK, exact response
model ID, exact test answer and existing HERDR broker receipt.
Offline tests cover billing and identity mismatch. Historical
live Kilo responses remain UNVERIFIED for billing and quality.
No new provider requests, background jobs, production changes
or secret access occurred in this iteration.

## Four-route real HERDR execution coverage, local Deathstar included

The Deathstar preinstalled Qwen3 0.6B Ollama route passed
a real isolated HERDR control-plane and model-generation
canary through a one-shot Unix socket broker, authenticated
host-to-host SSH and Deathstar's localhost Ollama endpoint.
The output matched the exact ORBIT synthetic test;
HTTP 200, exact model, normal stop, and matching HERDR
broker receipt were witnessed. No cloud model call was made.
A separate read-only post-run check confirmed no Ollama
model remained loaded.

The physical offline supervisor test also passed one
mock request with a durable start/result pair and refused
its duplicate. The earlier real local response was imported
as a historical observation into Destroyer's private
daily quota journal. It was not represented as a
pre-dispatch receipt. A second import was rejected, and
all four research routes are accounted for today.

The cross-consumer auditor reports three third-party
free routes plus one separate local route. Existing
account-backed candidate providers remain unadmitted,
and all production decisions remain HOLD.

## BlockRun: fourth external live HERDR route

Destroyer read BlockRun's public catalog and found exact
Poolside Laguna XS 2.1 marked free with zero numeric
input/output prices. It then ran one real model call
through the pinned private HERDR research supervisor.
A physical offline HERDR round trip passed first.

The live request returned HTTP 200, a model-identical and
exact-answer response, with a matching guest/broker receipt.
The supervisor recorded one durable start before the call
and terminal canary_pass afterward. No credentials, x402,
payment wallet or private task were transmitted. The
provider call count was exactly one.

There are now four external research responses (OVH, Kilo,
AI Horde, BlockRun) and one separate local Deathstar
Ollama response. All five are one-shot public-synthetic
model observations, NOT a continuously running agent
workload or independent billing authorization.

## BlockRun historical upstream identity qualification

The provider documents automatic fallback and an
X-Fallback-Model header. The earlier HERDR BlockRun
response passed the model-ID check in its JSON body,
but we did not retain/validate the fallback header.
This is a known historical evidence gap, not proof that
a fallback occurred. The route's future gate now fails
closed on any fallback header; source-only negative tests
pass. The existing same-day quota remains exhausted.
