# AGENTS.md

Instructions for coding agents working in this repository. Humans should start with [README.md](README.md).

## Status: work in progress

SLOF is under active development in the `slo-framework/` submodule. This evaluation repository is a work in progress and lags behind it.

- This repository does **not** have to stay in parity with the SLOF repo. Experiments, Locust scripts, notebooks and reports here may use older specs, flags or APIs.
- Don't treat a mismatch with the current SLOF code as a bug to fix here, and don't update evaluation code to match SLOF unless asked.
- When the two disagree, the code in `slo-framework/` is the source of truth for how SLOF works. Say so when it matters for the task instead of silently "fixing" either side.
- Changes to SLOF itself belong in the `slo-framework/` submodule and follow its own [AGENTS.md](slo-framework/AGENTS.md).
- The submodule folder is not called `slof`, because SLOF ships a Python package `slof`. A folder of that name in the repository root would shadow it for code run from there.
