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
