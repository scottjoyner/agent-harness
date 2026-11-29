# Draft HOLD record — 2026-11-29

Verification method: `gh pr view <n> --json number,title,state,body,url,headRefName,baseRefName` against `scottjoyner/agent-harness`, read 2026-11-29. All three PRs are **OPEN** against `master`.

This record documents the holds only. It does **not** lift, waive, or bypass any HOLD/NO-GO condition, and it authorizes no merge, dispatch, deployment, production write, or service cutover.

| PR | Title | State | Head branch |
| --- | --- | --- | --- |
| [#18](https://github.com/scottjoyner/agent-harness/pull/18) | Research: guarded Herdr + Omnigent multi-agent pilot | OPEN | `research/herdr-omnigent-pilot-20261018` |
| [#19](https://github.com/scottjoyner/agent-harness/pull/19) | research: deny-only free-model capability shadow and agent-role evidence | OPEN | `research/free-first-capability-shadow-20261022` |
| [#20](https://github.com/scottjoyner/agent-harness/pull/20) | TB4: Harbor/Pi harness, guarded fleet GPU gateway, and verifier diagnostics | OPEN | `feature/tb4-pi-harness-20261028` |

## PR #18 — guarded Herdr + Omnigent pilot

- **HOLD language (verbatim):** "**HOLD**: Do not merge or deploy from this preparatory PR."
- **Supporting deny-by-default boundary (verbatim):** "No installs, agent launches, auth changes, public tunnels, auto-updates, merges, source dispatch, or production writes in this PR. The roster is **not** an active runtime policy."
- **Exact gates to lift (verbatim from the PR):**
  1. Node-specific tool installation
  2. Actual pin/quota/auth probes
  3. Physical OS sandbox negative tests
  4. Independent review receipts
  5. Protected branch gates
  6. Investigate native/ACP tool calls that may bypass Omnigent policy hooks

The PR states these are required "before executing agents." None are recorded as satisfied here.

## PR #19 — deny-only free-model capability shadow

- **HOLD language (verbatim):** "**Draft / NOT FOR DEPLOYMENT.** Results are task-specific synthetic research only. `dispatch_allowed=false`, `fleet_dispatch_enabled=false`, and `production_admitted=false` are invariant. No provider route, paid fallback, account quota, or hardware lease is being authorized."
- **Exact gates to lift (verbatim from the PR), all required "before any future dispatch integration":**
  1. Independently verify exact-model free pricing
  2. Account entitlement
  3. Remaining quota
  4. Billing and auto-reload guard
  5. Privacy/retention
  6. Shared physical upstream lease / anti-replay / revocation
  7. Actual served-model identity
  8. Safe fleet resource reservation

## PR #20 — TB4 Harbor/Pi harness and guarded GPU gateway

- **HOLD language (verbatim):** "No merge authorized." and "Both repos remain drafts. No production source mutation, public exposure, service cutover or unattended new benchmark execution authorized."
- **Stated honest limits (verbatim):** "No independently measured per-turn latency or GPU tok/s, GPU energy/watts, certified complete trace coverage or live producer heartbeat. Missing is not zero. The tests do not establish a TB4 success." Also: "No claims of successful TB4 tasks, SOTA, or representative resolution rates."
- **Exact gates to lift (verbatim from the PR "Next" list):**
  1. Stronger command validation/recovery
  2. Capability-aware routing (text vs image)
  3. Held-out independent development corpus
  4. Full-suite resource planning

The PR additionally flags the missing evidence above (per-turn latency / GPU tok/s, GPU energy/watts, certified complete trace coverage, live producer heartbeat, an actual TB4 success) as not yet established. Companion draft integration: `scottjoyner/trace-viewer` PR #6; field contract: `docs/TB4_TELEMETRY_FIELD_CONTRACT.md` on that repo's `feature/tb4-telemetry-bridge-20261029` branch.

## Summary

All three drafts remain in HOLD/NO-GO state as of this record. Each gate above is a prerequisite, not a completed step; this document changes no PR state and grants no authorization.
