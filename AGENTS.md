# AGENTS.md

Instructions for coding agents working in this repository. Humans should start with [README.md](README.md).

## Status: work in progress

SLOF is under active development in the `slof/` submodule. This evaluation repository is a work in progress and lags behind it.

- This repository does **not** have to stay in parity with the SLOF repo. Experiments, Locust scripts, notebooks and reports here may use older specs, flags or APIs.
- Don't treat a mismatch with the current SLOF code as a bug to fix here, and don't update evaluation code to match SLOF unless asked.
- When the two disagree, the code in `slof/` is the source of truth for how SLOF works. Say so when it matters for the task instead of silently "fixing" either side.
- Changes to SLOF itself belong in the `slof/` submodule and follow its own [AGENTS.md](slof/AGENTS.md).
