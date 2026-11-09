# HERDR free-first provider readiness (research-only)

This worktree adds a **non-dispatching** inventory and offline usage-claim reporter.
Nothing installs, authenticates, contacts provider metadata or inference endpoints,
changes account settings, dispatches agents, or modifies the production router.

## Grounded provider scope

- Direct: Cohere North Mini Code, Groq Free Plan, Gemini developer Free Tier,
  Cloudflare Workers AI Free Plan, and exact OpenRouter `:free` model IDs.
- Client-bound: OpenCode Console free chat models require the OpenCode client
  (direct use from another harness returns HTTP 403). Zen is independently
  priced and may auto-top-up; do not transfer Console entitlement to Zen.
- Gateways: 9router, OmniRoute, and Kilo's `auto/free` alias add no separate
  underlying quota. The registry records these as aggregator-only.
- xAI Direct is HOLD because an ongoing free text inference entitlement has
  not been independently established. NVIDIA NIM prototype access and
  signup/promo credits are not unrestricted production capacity.
- Privacy: Gemini Free Tier permits product improvement; Liquid free endpoints
  may retain and train on prompts; OpenCode model-specific exceptions matter.
  No confidential work should enter a provider before its policy is approved.

Every published Free token rate is only a **candidate** until independently
confirmed for the intended account, exact model, request modalities, limits,
and billing/automatic reload controls.

## Run a safe offline audit

```bash
python3 -B pilot/omnigent_herdr/free_api_readiness.py --json
python3 -B -m unittest discover -s pilot/omnigent_herdr -p 'test_free_api_readiness.py'
```

An optional `--receipts /path/to/claims.jsonl` argument counts untrusted claims
with exact `product`, `model_id`, and `status` (attempted / succeeded /
failed / rate_limited). The code never verifies the signer, source custody,
account usage, provider invoice, or a provider's authoritative charge amount.
It can **never** promote a candidate to active dispatch or prove usage from
self-declared claims. Unknown receipts and dynamic aliases are excluded.

## Current physical acceptance boundary

On 2026-11-09, SSH reached Lenovo. With the reviewed pilot-local PATH
(`bin`, `node/bin`, and the existing `~/.opencode/bin`), offline preflight
reported `configuration_valid=true`, `bootstrap_ready=true`, while
`dispatch_ready=false` and model pins/independent reviewer remain unverified.
A reviewed, disposable `sandbox_probe.py` still reported
`bwrap: loopback: Failed RTM_NEWADDR: Operation not permitted`.
No HERDR model calls were run. Do not relax global AppArmor protections.

## Criteria before one approved real canary

1. Physical process confinement, private egress and repository guard all PASS;
   deny-by-default with independently reviewed least-privilege profile.
2. Exact model ID + product-specific current public zero text price and
   account-specific Free entitlement; paid fallback and auto-topup disabled.
3. Upstream quota group and daily/monthly cap recorded; no alias multiplication.
4. Privacy, region, training and retention approved for synthetic prompts only.
5. One authorized synthetic inference with provider-side/independent receipt,
   non-billable account ledger witness, exact model, and bounded concurrency.
6. Separate owner/lease/receipt/revocation authority verified before production;
   independent reviewer and clean disposable repository completion.

The user-requested six-hour watch schedule is **not** modified or triggered.
This inventory is neither watch notification authority nor production admission.

## HERDR attribution from existing Auto-Router events

Auto-Router `src/auto_router/route_events.py` (reviewed in
`wt-auto-router-provider-usage-20261102` at `bbadc72`) emits
`router.execution_stage.completed` records with a `payload` containing
`agent`, `agent_run_id`, `request_id`, `correlation_id`, `provider_id`,
`provider_model`, `status`, `stage`, `status_code`, token counts and
`token_usage_source`. This is an internal **reported event format**, not a
provider-attested usage or billing receipt.

`auto_router_herdr_projection.py --events PATH.jsonl` reads only explicitly
supplied local files, rejects wrong agent, missing attribution, mixed product or
model IDs, non-final stages, non-2xx responses, missing provider-reported
output tokens, duplicates and client-restricted Console shortcuts. It gives
one count per exact product/model. No untrusted report can admit a route.

For a combined view:

```bash
python3 -B pilot/omnigent_herdr/free_api_readiness.py --json \\
  --router-events /path/to/redacted-operator-export.jsonl
```

**Do not** copy out production database rows containing prompts, user
metadata, keys, token-bearing URLs or other sensitive information just to
exercise the diagnostic. Where a separately authorized, sanitized export is
unavailable, run without `--router-events` and keep usage UNKNOWN.
No router events were collected or inferred in the 2026-11-09 witness.

## Additional public opportunities held out of dispatch inventory

Cerebras publishes a $0 Free plan, but the available documentation does
not independently prove a current Free text rate/entitlement for a
specific model ID in the intended account. Hugging Face gives free
accounts a small monthly Inference Providers credit ($0.10 as published),
but routed calls use provider pay-as-you-go prices and this is not a
permanently zero-priced API route. Neither is counted as an additional
admitted quota group. Direct xAI remains unproven.

Official references:
- https://inference-docs.cerebras.ai/support/pricing
- https://huggingface.co/docs/inference-providers/pricing
- https://docs.x.ai/developers/rate-limits

Seven quota groups have a documented candidate Free text rate,
but **zero** currently have independent HERDR-account Free admission and
independently verifiable HERDR provider usage. Gateway aliases are
excluded and no observed local route event can promote that count.

## Free mechanisms are different; stop accidental charging

Official primary-rate reviews dated 2026-11-09 distinguish three mechanisms:

| Mechanism | HERDR candidate | Safety boundary |
| --- | --- | --- |
| Exact $0 text rate (model-scoped) | Cohere North Mini Code, Gemini Flash Lite Free Tier, exact OpenRouter \`:free\`, OpenCode Console and Zen free-rate models | Verify current product-specific model rate, account eligibility, per-account quotas, training/retention, extras, and any auto reload |
| Free **account plan** | Groq \`openai/gpt-oss-120b\` | On Free Plan only; paid Developer plan bills tokens. Account plan unknown until independently checked |
| Free **daily allowance** | Cloudflare Workers AI \`@cf/zai-org/glm-4.7-flash\` | The model has positive unit token prices, but Workers Free includes 10,000 Neurons/day. On Free, exceeding quota fails; Workers Paid may bill above allocation |
| No separate quota | 9router, OmniRoute, Kilo aliases | These are gateways or route aliases, not new upstream account capacity |
| Unverified | Direct xAI | Not admitted absent independent current Free inference proof |

For planned guarded placement, use OpenCode as a **client-restricted**
worker for Console Free; handle Groq, Cohere, Gemini, Cloudflare,
OpenRouter and Zen as distinct quota/billing/privacy products with exact
identity checks. Nothing in this project proxies, configures or dispatches
these workers. In particular, do not put Console Free into another
agent's generic API base URL (official docs state it returns HTTP 403).

Official primary sources reviewed:
- https://docs.cohere.com/docs/north-mini-code-1.0
- https://docs.cohere.com/v1/docs/rate-limits
- https://console.groq.com/docs/rate-limits
- https://console.groq.com/docs/billing-faqs
- https://ai.google.dev/gemini-api/docs/pricing
- https://developers.cloudflare.com/workers-ai/platform/pricing/
- https://developers.cloudflare.com/changelog/post/2026-07-28-models-require-workers-paid/
- https://openrouter.ai/collections/free-models/
- https://opencode.ai/docs/console/harnesses/
- https://opencode.ai/docs/console/models/
- https://dev.opencode.ai/docs/zen/
- https://docs.x.ai/developers/faq/billing

The registry's \`published_zero_text_rate_groups\` includes only
model-scoped $0 text rate evidence. It excludes Groq's free-plan
restriction and Cloudflare's daily-neuron credit allowance; the broader
\`public_free_candidate_quota_groups\` includes all three mechanisms.
Neither implies account entitlement or a successful HERDR execution.

## Next controlled, non-billable qualifications

1. Lenovo: private-bin PATH bootstrap PASS, dispatch HOLD. Check the
   previously reviewed narrowly scoped vendor AppArmor profile with
   administrator oversight; do not disable the global namespace rule.
2. Destroyer: strict network-denied Bubblewrap PASS but cannot invoke
   cloud APIs. An independently reviewed egress broker and provider
   credential custody remain absent.
3. Before a single model turn: separately verify each account's free
   tier and spending controls **without** authenticated provider
   inference or exposing secrets. Prove reviewer independence, per
   upstream quota group, and a trusted output/billing witness.
4. A real external request is a separate explicitly approved canary.
   Keep one request at a time and within approved OpenCode concurrency.
   Do not rotate among every available model for synthetic “utilization.”
5. Only source-custodied external usage receipts and provider-side $0
   billing witnesses justify reporting a pool as “HERDR verified active.”

## HERDR free-API shadow egress contract: physical test (November 9)

New \`free_egress_shadow.py\` adds a narrowly scoped AF_UNIX
metadata-only broker path with **no network forwarding or credentials**.
The worker sends an exact \`product\` and \`model_id\`; the host-side
broker returns the published candidate's mechanism, quota pool and client
restriction while explicitly returning \`model_egress_authorized=false\`
and \`agent_dispatch_authorized=false\`. Unknown models, generic
OpenRouter aliases, aggregator aliases, cross-product shortcuts, attempts
to dispatch, extra keys, malformed JSON and mismatched peer UIDs are
denied. Source products must pass the earlier official-host validation.

Review two safe modes:

\`\`\`bash
python3 -B pilot/omnigent_herdr/free_egress_shadow.py --pending-canaries
python3 -B -m unittest discover -s pilot/omnigent_herdr -p 'test_free_egress_shadow.py'
\`\`\`

\`--pending-canaries\` yields **one exact model per distinct publicly
documented free mechanism quota group**, seven groups total. Every
row remains HOLD, and the command emits no model request or credentials.
Default physical mode runs five fixed metadata/denial messages via a
Unix socket inside an ephemeral Bubblewrap sandbox, confirms network,
private-host-file and Linux process privilege/PID isolation, then
removes its disposable files. Do **not** run it on Lenovo while its
sandbox is denied.

On 2026-11-09, Fleet Commander ran this default physical test on
Destroyer from source tar unpacked into an ephemeral private scratch
directory. The result showed \`candidate_exchange_passed=true\`,
\`process_privileges_isolated=true\`,
\`direct_network_denied=true\`, \`host_private_data_denied=true\`,
\`provider_requests_forwarded=0\` and no errors. The same-UID check
is **not** independent peer identity or lease custody: those gates remain
false. This is a synthetic transport acceptance only, not live HERDR.

### Required changes before ANY real dispatch

- Independent broker/worker identity binding, revocable workload lease,
  receipt and revocation authority; protect socket from same-user hijack.
- Separate credential custodian; allowlisted fixed provider HTTPS
  host/method/path; no arbitrary proxy targets; no redirects.
- Independent current account-plan/billing witness, exact zero-cost
  model or free allowance and strict quota-reservation fail-close;
  no paid fallback, no recharge and no permission to exceed a free cap.
- Distinct OpenCode Console worker path, Zen account scope, gateway
  physical upstream quota dedup and modality-specific pricing.
- Privacy approval for synthetic/non-sensitive canary payloads,
  comprehensive PII/secret redaction and independently custodied
  provider-side inference/billing outcome receipts.
- Constrained one-shot canary with explicit operator approval and
  rollback, before any real task, multi-agent concurrency or deployment.

## Actual HERDR binary startup qualification — Destroyer (2026-11-09)

The native HERDR executable from the Lenovo pilot has SHA-256
\`2a02fed16beb651ef006e1d43f048f652ca4dc58ad053cd2d44450563d5c54b7\`.
Its installed build is version 0.9.1, protocol version 22. Source
bytes were streamed from Lenovo through the existing authorized SSH
path, validated against the exact SHA-256, and placed into a temporary
private directory on Destroyer, without permanent software installation.

Under a strict unprivileged Bubblewrap guest with no network, private
home, credentials or host writes, \`herdr --version\`, \`herdr --help\`,
and \`herdr status\` all exited 0. Status reported \`server: not running\`,
which is the expected fail-closed outcome. Source scratch directories
on both x1-370 and Destroyer were cleaned after the runs.

A reproducible \`native_herdr_readiness.py\` checks the exact SHA-256,
refuses symlinks/oversized files, uses only three read-only CLI
commands, applies minimal-root, network-unshared, PID-isolated,
capabilities-dropped Bubblewrap and reports an explicit
\`agent_dispatch_authorized=false\`. It must only be used with a
separately staged disposable executable; do not install, launch a
HERDR server, create a live agent or expose cloud egress from this test.

Crucially, **HERDR is a terminal workspace manager** and is not
itself the model API gateway. Omnigent and child coding clients
(OpenCode, Kilo etc.) own client sessions and vendor requests.
They need separately qualified credential routing and usage/billing
receipts before any claim that HERDR uses the free APIs.

### Other providers reviewed but not added to the seven routes

- GitHub Models: officially **retired July 30, 2026**; no API.
- Hugging Face Inference Providers: free-account **$0.10 monthly
  credit**, then prepaid/pay-as-you-go. This does not add another
  unrestricted free upstream model quota; custom provider keys are
  billed by their upstream account.
- Mistral: first-party documents conflict: Usage and limits says
  Free mode does not include API and requires billing activation,
  while Vibe Code's CLI guidance describes a key working in Free
  mode and Labs model lifecycle says labs are free of charge.
  Treat exact model, product, billing settings and account
  entitlement **UNKNOWN**; do not automatically dispatch.
- Cerebras: an older official page lists Free $0 with lower limits,
  while current exact account/model limits and updated billing
  entitlement are unproven. Do not count it as zero-cost.
- NVIDIA Build: eligible NVIDIA Developer Program accounts may
  access hosted prototype models without charge, but eligibility,
  quota, exact model rate and safe data policy remain unverified.

Official links:
- https://docs.github.com/en/github-models
- https://huggingface.co/docs/inference-providers/pricing
- https://docs.mistral.ai/admin/billing-usage/usage-limits
- https://docs.mistral.ai/vibe/code/cli/api-keys-profiles
- https://docs.mistral.ai/inference/model-lifecycle
- https://inference-docs.cerebras.ai/support/pricing
- https://docs.nvidia.com/skills/skillevaluator/quickstart

## Actual Xwing OpenCode client evidence (sanitized, 2026-11-09)

\`opencode_local_usage_audit.py\` now offers a **read-only, immutable**
SQLite observer for the already present local OpenCode \`session\` table.
It restricts results to free-labelled OpenRouter and OpenCode model IDs
(with bounded JSON model identity parsing), aggregates session counts,
locally reported token counts and local cost fields, and counts
HERDR/Omnigent **name markers** via SQL without exporting title,
directory, prompt, session ID, auth tokens, or file contents.
\`--auth-json\` optionally exposes only fixed provider-name booleans,
never keys or values. It neither logs into an account nor sends an API
request. If the DB is live, immutable SQLite may omit recent WAL rows;
legacy session history is not a full or authoritative billing ledger.

\`reconcile_client_free_evidence.py\` joins the sanitized observation
to the seven quota-group candidate registry. It reports whether the
inspected OpenCode auth file has an entry for an expected vendor, and
related session totals only where the observer actually scanned the
client provider label. **It never infers live usage for unscanned
providers.** The \`opencode\` providerID does not identify Console vs
Zen; related sessions are not assigned to either exact product/model.
Provider zero billing, account free entitlement, and HERDR dispatch
remain unverified/HOLD even with extensive session history.

Safe local usage:

\`\`\`bash
python3 -B pilot/omnigent_herdr/opencode_local_usage_audit.py \\
  --sqlite /path/to/opencode.db --auth-json /path/to/auth.json \\
  | python3 -B pilot/omnigent_herdr/reconcile_client_free_evidence.py \\
      --observation -
\`\`\`

The source was streamed over established SSH to Xwing and inspected
its local OpenCode session DB in place; credentials and raw sessions
never left the node. This is historical **client** evidence, not a new
model generation, active agent or HERDR integration. No findings from
this method are eligible for the six-hour watch's externally new alert
gate, and no cadence or service configuration was modified.

Engineering next action: first connect an **approved** HERDR session to
an isolated OpenCode worker with a verified per-product free rate,
credential custodian, safe egress broker and independently witnessed
session/model/billing chain. Prefer Xwing's existing client path where
its host sandbox can be independently qualified. Other providers
(Cohere/Groq/Cloudflare) require account-specific free plan/credit
verification and credential custody. Do not infer no credentials from
absence of an entry in *one* OpenCode authentication file.

## Physically managed HERDR → OpenCode agent on Destroyer (2026-11-09)

This advances the earlier \`herdr --version\` and socket-only research.
A pinned HERDR 0.9.1 binary SHA-256
\`2a02fed16beb651ef006e1d43f048f652ca4dc58ad053cd2d44450563d5c54b7\`
and Destroyer OpenCode 1.18.34 SHA-256
\`9ca0b9953d49997601655e54f846a3efa464f237e47c6f1b04716d0f2e64c4c2\`
ran in a disposable Bubblewrap namespace.

The guest passed explicit checks for network denial, absent host home,
zero effective Linux capabilities and NoNewPrivs. It launched a named
HERDR server session with a correctly sized pseudo-terminal, confirmed
the socket reported \`status: running\`, discovered one real pane, and
called \`herdr pane run\` to execute OpenCode \`--version\` in that pane
(the output reported \`1.18.34\`). It then called:

\`\`\`sh
herdr --session guarded-free-probe agent start freeworker \
  --kind opencode --pane <disposable-pane-id> --timeout 5500
herdr --session guarded-free-probe agent list
\`\`\`

Both operations exited 0; \`agent list\` reported one agent with the
name \`freeworker\`. This is a **real process-control and agent-start
witness**, not a synthetic fake agent. Nothing was prompted, and no
provider API was accessible from the sandbox.

\`herdr_workspace_socket_probe.sh\` contains this fixed guest-only
sequence and enforces the physical deny gate **before** launching
HERDR or OpenCode. \`herdr_workspace_agent_canary.py\` is the optional
Destroyer-only host wrapper. It requires \`--execute\`, verifies the
specific executable and probe source hashes, supplies a cleared
environment and minimal rootless Bubblewrap mounts, runs bounded
processes, and returns \`herdr_native_agent_managed=true\` only after
positive real socket/pane/agent receipts.

No permanent installation, service startup, production repo exposure,
credentials, provider requests, paid failover, merging or network
changes are part of the physical canary. The wrapper reports
\`open_code_inference_completed=false\`,
\`provider_requests_forwarded=0\`,
\`account_entitlement_verified=false\`,
\`provider_billing_verified_zero=false\`,
\`independent_peer_lease_verified=false\`, and
\`agent_dispatch_authorized=false\`. Those separate gates remain HOLD.

This is now a valid scaffold for a **separately approved** single
free-provider synthetic canary. Do not interpret native agent
readiness as permission to enable provider networking or import keys;
the actual agent's isolated egress broker, identity/lease custody,
exact account quotas, privacy and provider invoice receipts need
independent acceptance first.

## Provider connection priority after the physical HERDR agent canary

1. **Destroyer → exact OpenRouter \`:free\` model**: a local OpenCode
   OpenRouter credential entry exists. First verify current account
   quota and privacy, source-custodied workload/lease authorization,
   strict one-request model allowlist, zero-cost provider ledger and
   a broker that never exposes the key to the agent namespace.
2. **Xwing → exact OpenRouter \`:free\`, then Google Gemini Free**:
   both provider entries exist in the inspected OpenCode credential
   file; historical client session activity was observed for free
   models, but no HERDR binding, account plan or zero billing proof.
   Xwing still requires its own sandbox and isolation qualification.
3. **OpenCode Console**: use its free chat models **inside OpenCode**;
   a generic external HERDR API client would receive 403. The
   \`opencode\` client label in historical sessions is not proof of
   Console-vs-Zen product identity.
4. **Cohere Direct, Groq Free, Cloudflare Workers AI**: official
   candidate terms exist but no credentials for these providers were
   found in the specific inspected OpenCode files. Verify separately
   with actual provider account owners; other fleet sources may exist.
5. **OpenCode Zen**: do not conflate product billing, auto-topup or
   free model quotas with Console.

This research tree does not activate, install, alter production routes,
use account credentials or silently fall back to paid models. No
externally callable provider endpoint passed the independent
credential, quota, custody and egress boundary in this work.

## Live OpenRouter public catalog acceptance (2026-11-09)

OpenRouter documents \`GET /api/v1/models\`, including model IDs
and exact published input/output pricing. It independently documents
\`GET /api/v1/key\`, with account-specific Free-model daily request
remaining/limits, and free-variant account-wide quotas. See:

- https://openrouter.ai/docs/api/api-reference/models/get-models
- https://openrouter.ai/docs/api/api-reference/api-keys/get-current-key
- https://openrouter.ai/collections/free-models
- https://openrouter.ai/liquid/lfm-3-1.7b%3Afree/

New \`live_public_free_catalog.py\` is an **opt-in, public metadata
GET-only** rate witness. It reads the research registry (never local
credentials), derives only the exact OpenRouter \`:free\` allowlist,
performs a bounded HTTPS \`GET /api/v1/models?q=...\` for each,
forbids redirects, validates response size, exact ID uniqueness,
and zero published input/output text price. It never authorizes
HERDR inference, provisioning, paid fallback or external dispatch.

Fleet Commander ran this from Destroyer's host namespace on
2026-11-09, with source files delivered into a private temporary
directory and automatically cleaned afterwards. Two HTTP GETs
returned:

| Exact model | Exact model found | Input price | Output price |
| --- | --- | --- | --- |
| \`liquid/lfm-3-1.7b:free\` | yes | $0 | $0 |
| \`google/gemma-4-26b-a4b-it:free\` | yes | $0 | $0 |

This is a **live pricing/catalog acceptance**, not HERDR traffic.
There were zero credentials, zero inference requests, and no
provider invoice/Free daily account witness. The attempted read-only
authenticated key-limit check was refused by the execution
environment's safety controls; no secret was transmitted or exposed
and **no workaround was attempted**.

An unauthenticated GET to an incorrectly formatted per-model URL
returned 404; the supported public \`/api/v1/models?q=...\` catalog
returned HTTP 200 and exact price evidence. Do not interpret that
404 as model unavailability.

**Next gate:** independently obtain approved, sanitized
\`GET /api/v1/key\` Free daily quota evidence using an authorized
account interface and verify privacy, key owner, network broker and
provider-side zero-charge receipt. Then separately approve one
exact-model synthetic request through HERDR's managed OpenCode
agent. No such request is authorized by this research test.

## November 9 afternoon: expanded free-model portfolio and NVIDIA trial

The researched candidate registry now includes **seven ongoing or promotional
free-use quota groups**, plus a separately classified **NVIDIA Build free
development/trial endpoint**. NVIDIA is not counted as a published permanent
$0 text-token rate or as a ready route. Exact API model
\`z-ai/glm-5.3-flash\` is documented by NVIDIA's first-party model card:
\`https://build.nvidia.com/z-ai/glm-5-3-flash/build\`.
Official NVIDIA endpoints guidance confirms that a **separate NVIDIA
Endpoints API key** is required:
\`https://docs.nvidia.com/ai-workbench/reference/faq\`.

The Console group now includes two additional specifically documented
limited-time free models, \`mimo-v2.6-flash-free\` and
\`longcat-2.5-free\`, alongside the existing DeepSeek and GLM free
models. All four still share the **same** OpenCode Console product,
not four new independent provider quotas. Per official Console model
documentation, LongCat is hosted in China and has a published 100/day
model limit; its privacy and residency requirements need explicit
approval before sending real source code.

\`live_public_opencode_catalog.py\` is a new anonymous, one-GET,
redirect-denying, response-bounded exact-model-identity probe.
It never reads account credentials, never generates model text and
never confers dispatch rights. A live run from Destroyer returned
HTTP 200 with **84 public catalog entries** and uniquely identified
all four pinned Console free-model IDs. The public catalog does not
supply independent per-account billing or Free model entitlement
evidence. A read-only \`opencode models\` run on Xwing independently
listed all four Console free-model IDs and both OpenRouter pinned
\`:free\` IDs, plus \`opencode/big-pickle\`; it did **not** list
\`nvidia/z-ai/glm-5.3-flash\`.

The official references are:
- https://opencode.ai/docs/console/models/
- https://opencode.ai/docs/console/harnesses/
- https://dev.opencode.ai/docs/zen/
- https://build.nvidia.com/z-ai/glm-5-3-flash/build
- https://docs.nvidia.com/ai-workbench/reference/faq
- https://docs.mistral.ai/inference/model-lifecycle
- https://docs.mistral.ai/admin/billing-usage/usage-limits

Mistral Labs are documented as free of model charge but the Mistral
Free account plan does not itself provide general API access without
billing activation. Thus Mistral is **not** silently counted as a
ready $0 API. Cerebras and other trial-only providers remain held
without account-specific verified model and quota evidence.

A separate intentionally network-denied, credentialless direct
OpenCode command pinned to
\`openrouter/liquid/lfm-3-1.7b:free\` on Destroyer hit its eight-second
deadline and was terminated with no generated model text. This is a
controlled negative witness only. It does **not** show successful
HERDR model inference, and it supplies no proof of account quota.

Operational priority is unchanged: first independently verify exact
OpenRouter \`:free\` account usage limits, secret custody, a one-request
model allowlist, per-workload identity, privacy and provider-side
billing receipts, then authorize one controlled HERDR-managed agent
request. Expand to Console, Groq, Gemini, Cohere, Cloudflare and the
NVIDIA trial only when each distinct product and quota is proven safe.
Never promote a mere catalog listing to account permission.

## First actual HERDR-attributed anonymous provider inference — OVH (November 9)

\`herdr_ovh_anonymous_canary.py\` adds a physically executed, opt-in
research canary using **a single fixed public prompt** and an
**anonymous-access** OVH route with **no account or credential**:
\`https://oai.endpoints.kepler.ai.cloud.ovh.net/v1/chat/completions\`,
exact model \`Mistral-Small-3.2-24B-Instruct-2506\`. Here "anonymous"
means no Authorization header or billing identity; it does **not**
mean independent vendor invoice custody. OVH documents anonymous
access at 2 requests/minute per IP and model. The prompt is only
"Reply with one word: ORBIT", with at most 16 output tokens; no
repository, user data, API key or chat history is included.

The research host broker listens once on an ephemeral AF_UNIX socket
inside a private disposable directory. It accepts only a matching
structured request bearing a fresh nonce, the one exact approved
model and a fixed operation. The guest uses a temporary HOME and
rootless Bubblewrap with \`--unshare-net\`, \`--unshare-pid\`,
\`--cap-drop ALL\`, NoNewPrivs, no host home and read-only executable
mounts. HERDR 0.9.1 opens a real named terminal session, runs the
guest's fixed Python socket client inside its pane, and reads a
hash-derived return receipt. The broker alone makes the single
anonymous HTTPS POST (with redirect and proxy forwarding disabled).
Both sides' receipts must agree; no retries or paid fallback are
available. This is explicitly **not** an OpenCode model turn,
production key integration, independently verified workload lease,
or general-purpose egress proxy.

Physical Destroyer results:
- Initial \`gpt-oss-20b\` attempt: one anonymous request, timed out;
  after correcting a separate guest receipt-printing bug,
  the offline broker round trip was PASS without network calls.
- Final pinned Mistral Small 3.2 request: **HTTP 200**,
  \`provider_response_status=RESPONSE\`,
  \`model_response_received=true\`,
  \`herdr_attributed=true\`,
  \`herdr_broker_roundtrip_verified=true\`,
  \`guest_exit=0\`, \`broker_messages_accepted=1\`,
  \`provider_requests_sent=1\`, \`credential_used=false\`.
- \`production_dispatch_authorized=false\` and overall
  \`decision=HOLD\` in all cases.

This is the first confirmed external inference response triggered
from a HERDR-controlled isolated terminal in this research branch.
The return receipt is locally matched but **not** independently
signed or checked against a provider billing ledger. It warrants
research-only **one-shot canary PASS**, not a fleet-wide active route
or a continuously running HERDR/Omnigent agent.

The free tier, model list and costs can change. Before production
or private project data: independent provider price/quota/custody
witness, a separately approved host broker with revocable worker
leases, durable audited receipts, privacy review and per-model caps.
Official docs:
- https://docs.ovhcloud.com/en/guides/public-cloud/ai-machine-learning/ai-endpoints-capabilities
- https://docs.ovhcloud.com/en/guides/public-cloud/ai-machine-learning/ai-endpoints-getting-started

## Three successful anonymous HERDR execution routes (Nov 9 research)

The source-controlled, machine-readable
\`2026-11-09-ANONYMOUS-HERDR-EXECUTION.json\` summarizes real
disposable Destroyer physical canaries. This file is locally authored
from the observed tool outputs, **not** an independently signed vendor
receipt, immutable provider charge ledger, production deploy record,
or assertion that all eight prior account-based endpoints are active.

| HERDR-controlled route | Exact model | Live result | Private prompts? |
| --- | --- | --- | --- |
| OVHcloud anonymous | \`Mistral-Small-3.2-24B-Instruct-2506\` | HTTP 200, nonempty text, local return hash match | No until independently approved |
| Kilo Gateway anonymous | \`cohere/north-mini-code:free\` | HTTP 200, nonempty text, local return hash match | **No**: free upstream may log/train |
| AI Horde volunteer | \`koboldcpp/Llama-3.2-1B-Instruct\` | HTTP 200, nonempty text, local return hash match | **Never** without volunteer-processing approval |

Every successful call used a short fixed synthetic prompt, one
bounded request, a temporary HERDR workspace and fixed-model guest
client, no provider credential, and a Unix broker outside the
network-isolated guest. The host-only broker had no arbitrary URL,
model, tool-call or private prompt forwarding. The executor
returned a matching compact receipt; the provider returned
nonempty model text. **Exact answer correctness was not evaluated.**
No existing HOST service, AppArmor policy, installed tool, GitHub
branch, six-hour watch or production endpoint was changed.

Two other attempts were expressly **not** success claims:
- OVH \`gpt-oss-20b\`: timeout, no model response.
- Kilo \`kilo-auto/free\`: HTTP 200 but no usable final text.

Kilo is a separately usable zero-price *gateway*, not a new
independent physical upstream allocation. Its successful
\`cohere/north-mini-code:free\` is not Cohere Direct entitlement.
AI Horde is volunteer-compute independent of OpenRouter/Kilo, but
the public synthetic only restriction is essential. It is not an
acceptable worker for private source code or tool-requiring tasks.

All 3 are now **research one-shot PASS**, but production admission
and ongoing HERDR utilization stay HOLD: no independent billing
ledger, signed per-workload acceptance/ownership, fleet-wide
quota reservation, deployment, always-on agent, privacy/data
classification gate, exact task-quality benchmark or revocation
proof. Do not configure auto retries or use a paid fallback.

Official documentation:
- https://docs.ovhcloud.com/en/guides/public-cloud/ai-machine-learning/ai-endpoints-capabilities
- https://kilo.ai/docs/gateway/models-and-providers
- https://kilo.ai/docs/getting-started/using-kilo-for-free
- https://oai.aihorde.net/docs
- https://www.aihorde.net/

## Same-host, once-per-day free-route supervisor (November 9)

The research-only Python program herdr_free_route_supervisor.py
consolidates exactly three source-reviewed public-synthetic canaries:
OVH, Kilo and AI Horde. Default plan mode is READ-ONLY: it neither
writes files nor calls an API. An explicit --execute with one exact
--route (ovh, kilo or horde) and a path to the previously validated
HERDR binary is required to attempt a provider call. Adding --offline
uses a simulated broker response in the real isolated HERDR terminal,
sending zero external requests. The script never accepts user prompt
contents, repository paths, provider URLs, arbitrary model IDs, keys,
paid fallbacks or background-job settings.

The controller uses a user-private state folder and advisory lock,
strict symlink/ownership checks, a bounded append-only hash-chained
JSONL journal and fsync on the start and terminal records. A provider
attempt is committed to the journal BEFORE dispatch. Each of the
three routes is capped at one start per UTC day, including failed
requests; incomplete or corrupt histories block future use rather
than being repaired, reset or retried. This is one coordinating host's
local safety budget, not an independently secured fleet-wide ledger.

On Destroyer, a disposable physical test passed the native
HERDR/AF_UNIX offline route and left a matching start/mock_pass
journal entry while preventing a second same-day OVH attempt.
A separate live supervised Kilo/Cohere anonymous exact-free test
returned canary_pass, provider_requests_sent=1 and
herdr_attributed=true. A second immediate run with the same journal
was denied BEFORE a second network request. The journal contained
exactly one start and one terminal result record.

These physical test journals were private and fsync-verified but were
deliberately deleted with their disposable test directories. No
persistent state service or unattended timer was installed. Therefore,
the local once-per-day check is NOT proof of quota coordination with
other fleet nodes, 9Router, OpenCode, or gateway users. An owner of
the same OS account may also replace a local hash chain: this is not
independent custody, and no provider invoice or billing record was
observed.

A safe read-only example is:

  python3 -B herdr_free_route_supervisor.py --state /ABSOLUTE/PRIVATE/STATE --plan

A live call requires the explicit --execute flag, exact --route and
--herdr executable, and an owner-private state parent (mode 0700).
Do not schedule or promote the program under the existing research
HOLD. Before recurring or real-task use, establish a persistent,
independent and shared upstream quota authority, revocable workload
leases, provider receipt/billing evidence, exact task quality checks
and data classification/privacy controls. Keep AI Horde on public
non-sensitive prompts only; volunteer compute is not a privacy
boundary. The user must approve any state-changing production cutover.

Kilo's official docs confirm the free gateway's anonymous allowance
of 200 requests per HOUR per IP and state that free Auto models may
log or use prompts for training; they do not promise that Kilo's
free routing has independent physical compute or private code handling.
OVH's official anonymous ceiling is 2 requests per minute per IP
and model. The supervisor uses a much more conservative local
one-attempt-per-day policy and still cannot reserve global quotas.

Sources:
https://kilo.ai/docs/gateway/authentication
https://kilo.ai/docs/gateway/models-and-providers
https://docs.ovhcloud.com/en/guides/public-cloud/ai-machine-learning/ai-endpoints-capabilities
https://www.aihorde.net/

## Persistent private research quota ledger — November 9, 16:xx ET

The earlier three successful HERDR research observations were imported
to a durable local research quota journal on Destroyer at
~/.local/state/herdr-free-research/daily/receipts.jsonl.
Both directories use mode 0700 and the journal uses 0600.

The imported historical entries have kind prior_observation and
outcome historical_local_witness. They do NOT purport to be start-
before-network receipts, independent custody, or authenticated vendor
billing receipts. Source evidence is the local
2026-11-09-ANONYMOUS-HERDR-EXECUTION.json research artifact, validated
against exact OVH, Kilo, and AI Horde model identities and prior
one-shot outcomes. All three routes are denied for another
November 9 UTC test. A second import was refused. The physically
executed live Kilo duplicate probe was denied before any model
request; an unknown route was similarly denied.

To prevent starting a new daily quota by changing directories,
the live CLI now requires the pinned persistent research state on
Destroyer. Offline mocks and explicitly injected unit-test runners
can continue to use disposable state. These changes do not enforce
quotas at the provider or across nodes and services.

The existing three provider canaries also now compute a strict
exact_answer_passed result for the fixed public task asking for
ORBIT. The supervisor only accepts a live canary if this result is
true in addition to a matching HERDR broker receipt, HTTP 200,
a nonempty response, and one sent request. An incorrect response
consumes its single daily attempt and remains HOLD without retry.

The earlier three verified live model turns checked nonempty model
text and local matched receipts, but NOT exact-answer correctness.
Those historical turns therefore remain quality UNVERIFIED and are
not retroactively promoted to quality passes. No new live calls
were made to test the revised quality gate on November 9.

The state journal is not a shared quota ledger, independent signed
observer, or production approval. A same-UID actor can replace
local state and other fleet agents may consume the upstream quota.
Keep unattended dispatch, confidential prompts and paid fallbacks
disabled until independent custody, global reservations, account
entitlements, privacy and billing are approved.

## Cross-consumer free-route audit, November 9, 2026

New read-only herdr_cross_consumer_audit.py reconciles Destroyer's
HERDR research plan against x1-370's 9router receipt ledger. It
does not run an LLM, read credentials, or print prompts, session IDs,
account numbers or private paths. It is restricted to the three
already proven anonymous routes: ovh, kilo and horde. The parser
matches request-start and result records by attemptId, rejects
duplicates and orphan results, and counts request starts rather
than just successful completions. Torn, malformed, future-dated,
insecure or missing sources fail closed.

Run from the x1-370 research worktree:

    P=pilot/omnigent_herdr
    ssh -o BatchMode=yes destroyer \
      'python3 -B - --state "$HOME/.local/state/herdr-free-research/daily" --plan' \
      < "$P/herdr_free_route_supervisor.py" \
      | python3 -B "$P/herdr_cross_consumer_audit.py" \
          --9router-receipts "$HOME/.local/state/9router-fleet-poc/receipts.jsonl" \
          --herdr-plan -

The sanitized result is stored locally as
2026-11-09-CROSS-CONSUMER-FREE-USE-AUDIT.json.
As of November 9 22:10 UTC, HERDR had one previously observed canary
for each route and 9router had zero November 9 starts on those
routes; 9router's corresponding historical start/result identities
matched, with zero unresolved attempts. All three remained HOLD
for production and global free quota remained UNKNOWN.

These counters do not constitute a shared cross-host quota
reservation, independent vendor invoice, provider rate-limit check,
shared IP identity, or signed receipt custody. The audit never
modifies the 9router timer, OpenCode, HERDR quota state, credentials,
network routing or production settings.

### Kilo charge and exact identity check

Kilo documents cost_microdollars and is_byok in non-streaming
usage data. Its free-variant models are recorded at zero gateway
cost, while BYOK requests may be billed by the upstream provider.
Updated herdr_kilo_anonymous_canary.py requires an integer
cost_microdollars equal to zero and explicit is_byok=false before
claiming Kilo gateway self-reported zero charge. Its response model
must also match the exact requested free-model ID. The supervisor
requires those checks plus the exact expected answer, HTTP 200,
one provider request and a matching HERDR return receipt before
a future Kilo research canary can PASS.

A missing, positive, string or boolean cost value, an alternate
model ID, a BYOK request, or a wrong answer now returns HOLD without
retry. The prior live Kilo canary did not record these usage fields,
so it remains a successful nonempty response, not an independently
attested zero-billing or exact-quality pass. No new model request
was sent in this cross-consumer audit iteration.

Official docs:
https://kilo.ai/docs/gateway/usage-and-billing
https://kilo.ai/docs/gateway/authentication
https://openrouter.ai/collections/free-models/
https://docs.cohere.com/docs/north-mini-code-1.0
https://developers.cloudflare.com/workers-ai/platform/pricing/

## Fourth HERDR route: Deathstar local Qwen3 Ollama (Nov 9)

This is an already-hosted localhost API with no cloud-provider billing,
not an eleventh independent external free account/quota group.
Local inference still consumes electricity.

Read-only fleet inventory found an installed 378 MiB
qwen3-0.6b:latest in Ollama on Deathstar, with approximately
17 GiB available RAM. Ollama's /api/ps initially showed no
resident model. A read-only /api/show inspection found a
13-character model template without Qwen ChatML role tokens.
Ordinary chat/generate tests gave unrelated answers. Using
a Qwen ChatML request-local raw prompt, think=false,
keep_alive=0, and a 32-token limit returned HTTP 200,
exactly ORBIT and normal stop in 1.18 seconds in the
direct localhost test. No Modelfile or server config was edited.

The new herdr_deathstar_local_canary.py executed a real
hash-verified HERDR 0.9.1 guest on Destroyer within a
rootless, network-unshared Bubblewrap sandbox. It used
an ephemeral AF_UNIX broker and existing host-only
SSH authentication to reach Deathstar's 127.0.0.1:11434
Ollama endpoint. Agent forwarding and SSH forwarding
were disabled; no private credentials or model raw text
were exported into the guest. The allowlisted remote script
verified the exact installed model size below 1 GiB,
zero initially loaded models and >2 GiB available memory.
The fixed generation used an exact model, fixed synthetic
prompt, no cloud endpoint and keep_alive=0.

A physical live HERDR canary passed: HTTP 200, exact ORBIT,
matching HERDR/broker receipt, expected model identity and
normal model stop. A later read-only /api/ps showed zero
models loaded. An offline physical supervisor mock also
passed with durable start and terminal receipts, and
rejected the next same-day attempt with zero extra model calls.

The research supervisor now has FOUR discrete routes:
ovh, kilo, horde (external), and deathstar (local).
Deathstar's previously witnessed live result is stored as
2026-11-09-DEATHSTAR-LOCAL-HERDR-WITNESS.json and was
imported into the pinned private Destroyer daily journal
only as a prior_observation, NOT as a fabricated
start-before-network receipt. The journal now has four
November 9 records; all four routes are ineligible
for another same-day test. A reimport was denied.

The updated read-only 9router/HERDR reconciliation
explicitly distinguishes three external provider sources
from the one local Deathstar route. Sanitized evidence:
2026-11-09-CROSS-CONSUMER-FREE-USE-AUDIT-WITH-LOCAL.json.

Xwing LM Studio's loaded large model timed out without
final text; OptiPlex's loaded 0.8B model returned text
but failed the exact answer. Both remain HOLD rather
than being admitted on connectivity alone.

One synthetic exact-answer success is not a general
quality benchmark, and the broker receipt is local
first-party evidence, not independent signed custody.
No continuously running worker, production endpoint,
privacy policy or account billing gate was modified.

Official documentation:
https://github.com/QwenLM/Qwen3/blob/main/docs/source/getting_started/concepts.md
https://docs.ollama.com/api
https://lmstudio.ai/docs/developer/openai-compat

## Anonymous BlockRun free model research canary, November 9

BlockRun is a new fourth anonymous external research gateway
and the fifth HERDR path when counting Deathstar local Ollama.
Its official docs publish 30 free requests/minute and 300/hour
per IP, provided the exact model is currently marked free.
Sources:
https://blockrun.ai/docs/api-reference/models
https://blockrun.ai/docs/api-reference/rate-limits

A public, unauthenticated HTTPS model catalog request from
Destroyer returned 117 models and a unique entry for
poolside/laguna-xs-2.1 with billing_mode free and numeric
zero input/output pricing.

The BlockRun canary requires a fresh, exact, zero-priced
catalog model before it can send one fixed synthetic task.
The isolated HERDR guest has no network, credentials or
wallet. The host broker disables redirects/proxies and
has no paid fallback. The response must have the exact
model ID, correct ORBIT answer and matching HERDR receipt.
A paid/missing model, incorrect answer, model substitution,
payment demand or missing rate evidence returns HOLD.

The source-controlled research supervisor added BlockRun
as a fifth route BEFORE the physical request. The
Destroyer pinned persistent journal originally permitted
only BlockRun for November 9; its other four paths were
already used. An offline HERDR mock passed with zero
provider calls. One live supervised attempt then returned
canary_pass, one provider request, and HERDR attribution.
Its durable start and terminal records were verified,
and no repeat same-day route is available in that journal.

First-party observation metadata:
2026-11-09-BLOCKRUN-HERDR-CANARY.json.
This is NOT an independent signed provider invoice or
fleet-wide quota lease. Independent gateway quota does not
imply distinct physical model capacity. Production and
confidential payload routing remain HOLD.

The research inventory now includes a BlockRun dynamic
free-catalog quota pool, separate from Cohere Direct and
Kilo, and no permanent price entitlement is inferred.
The broker has eleven qualified candidate quota pools
including account-based conditional-free and trials.
Deathstar local is not an external quota group.

Cross-consumer read-only reconciliation now counts four
external gateway/provider route names (OVH, Kilo, AI Horde
and BlockRun) plus the Deathstar local route. Sanitized
five-route results:
2026-11-09-CROSS-CONSUMER-FREE-USE-AUDIT-WITH-BLOCKRUN.json.

On Xwing, the installed OpenCode client had an OpenRouter
credential entry but no OpenCode Console credential entry.
Only provider-name presence was examined; no secret values
were exposed. The Console free routes are still unverified.
OpenRouter exact free models are documented, but account
quota and independently witnessed cost are unverified.

No paid fallback, new persistent service, production release,
unattended schedule, agent coding session, or private task
routing was authorized by this one-shot research result.

## BlockRun fallback-header safety refinement

Official BlockRun FAQ:
https://blockrun.ai/faq
says unavailable models may be auto-substituted with an
X-Fallback-Model response header. It also says it retains
limited request copies for abuse/billing investigations,
and free upstream providers may train on prompts. The
BlockRun route remains PUBLIC SYNTHETIC ONLY; it does not
accept user code, credentials, project files or secrets.

After the first physical research acceptance, the BlockRun
canary was strengthened to inspect the response header.
Any present X-Fallback-Model now returns
FALLBACK_MODEL_HOLD. The supervisor additionally requires
explicit fallback_header_absent=true for a future
canary_pass. Offline tests cover a fallback header that
conflicts with an otherwise apparently correct response
body, and verify that the single provider attempt is
still consumed rather than retried.

The earlier live BlockRun response did match the returned
model ID, and the supervisor at that time recorded
canary_pass. The fallback header was NOT captured in
the previous witness, so the true upstream model identity
cannot be retroactively verified. The machine-readable
research witness now explicitly says this and does not
claim that the newer acceptance rule was met. No repeat
provider call was issued after that research session.
