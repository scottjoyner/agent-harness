# Terminal-Bench 4 evidence policy

Sanitized, reproducible **official** task result summaries live here. Raw agent
trajectories, screenshots, task payloads, benchmark oracle/verifier content,
secrets, and large environment files remain outside Git in `.tb4-runs/`.

`r9700-pi-baseline-20261028.json` comes from Harbor 0.25.0, official
`terminal-bench/terminal-bench@4.0.0`, Pi 0.85.1, using the private
R9700-backed endpoint exposing `joyner-toolcall`. The physical model is
MiniCPM5-1B-Q4_K_M.gguf (verified from the running host process command),
not a model named `joyner-toolcall`. This one trial involved an image task
without image input support and is **not** an overall benchmark estimate.

Task verifier reward is 0.0, with 0/1 successes; the diagnostics summarize
model/agent behavior without adjusting the reward. Read an actual local run via
`python -m tb4.report <harbor-job-directory>`.

Never feed these benchmark tasks or privileged verifier content back into model
training or automated prompt improvement; use an independent development set.
