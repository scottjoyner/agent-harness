# Official Terminal-Bench 4.0 / Pi harness

This is **not** the historical `run_terminal_bench.py` toy evaluator. This runner
executes official `terminal-bench/terminal-bench@4.0.0` tasks with Harbor's supported
`pi` installed-agent adapter, **using official Harbor verifiers**. It records
complete raw jobs separately and never manufactures benchmark scores.

## Requirements

- Python 3.12+, Docker daemon, Harbor 0.25.0, network access to the pinned TB4
  dataset and Pi npm package, and an OpenAI-compatible model endpoint.
- Set `TB4_LOCAL_API_KEY` to your endpoint's key. For a no-auth *private*
  endpoint, use a non-secret placeholder. Never commit real tokens.
- Host needs enough free disk and RAM for task containers. GPU/large tasks
  may require a cloud environment and must be reported as infrastructure-blocked
  rather than scored as model failures.

## Safe canary

```bash
python3 -m venv .venv
.venv/bin/pip install harbor==0.25.0
export TB4_LOCAL_API_KEY=local-no-auth  # private, no-auth endpoint only
.venv/bin/python -m unittest discover -s tests -p 'test_tb4_runner.py' -v
.venv/bin/python -m tb4.runner preflight --harbor .venv/bin/harbor \
  --endpoint http://xwing:1234/v1 --model openai/ornith-1.5-35b-a3b-apex-mtp \
  --job-name tb4-pi-preflight
.venv/bin/python -m tb4.runner run --harbor .venv/bin/harbor \
  --endpoint http://xwing:1234/v1 --model openai/ornith-1.5-35b-a3b-apex-mtp \
  --tasks 1 --concurrency 1 --job-name tb4-pi-ornith-one
```

The model name, endpoint, availability, and installed tools must be checked
anew on each fleet node. The first canary is **not** a full TB4 score.

## Reproducibility and evaluation rules

- Dataset stays pinned to major version 4; Pi CLI to 0.85.1, Harbor to 0.25.0.
- Every unique job has a manifest, CLI log, and nested Harbor job artifacts under
  `.tb4-runs/<job-name>/`. This directory is gitignored, not uploaded publicly.
- Pi receives the versioned `pi-task-prompt.md`. `prompt_sha256` is recorded.
- A task passes only if Harbor's verifier reports a passing reward. A dry run,
  process exit zero, or response text is **not** a benchmark pass.
- Include attempted tasks, run counts, environment errors, timeouts, model
  catalog ID, raw evidence paths, and exact code commit when reporting.
- Compare fixed task sets and attempts, not cherry-picked runs; the Epoch AI
  review of TB4 v4.0.0 flagged numerous verifier defects, so track task IDs.
- Never expose benchmark hidden tests or oracle answers to Pi; don't train on
  evaluation tasks. Tune using separate development tasks instead.

## Analyze actual results

```bash
.venv/bin/python -m tb4.report \
  .tb4-runs/tb4-pi-r9700-real1-20261028/harbor/tb4-pi-r9700-real1-20261028 \
  --output .tb4-runs/tb4-pi-r9700-real1-20261028/diagnostics.json
```

The report reads **official** `verifier_result.rewards.reward` and records Pi
tool-loop errors. Image-modality mismatch is an explanatory flag, **not** a pass
or an excluded task. Benchmark scores are never adjusted using these flags.
