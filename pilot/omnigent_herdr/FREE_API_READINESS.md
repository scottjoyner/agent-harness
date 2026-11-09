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
