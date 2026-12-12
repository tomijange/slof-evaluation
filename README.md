# SLOF evaluation

This repository includes [SLOF](https://github.com/tomijange/slof), the SLO
framework, as a Git submodule in `slo-framework/`. The submodule is installed in
editable mode, so changes made under `slo-framework` are used immediately by the
Python packages and CLI.

The folder is not called `slof`, because SLOF ships a Python package `slof` with
the models of its results database. A `slof` folder in the repository root would
shadow that package for scripts and notebooks run from here.

## Setup

```bash
git clone --recurse-submodules <this-repository-url>
# or, after a regular clone:
git submodule update --init --recursive

python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

The upstream engine package is named `oxn`, and its CLI is `oxn`:

```bash
oxn --help
oxn setup
```

To update the pinned SLOF revision:

```bash
./scripts/update-slof.sh
git commit -m "Update SLOF submodule"
```
