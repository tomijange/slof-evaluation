# SLOF evaluation

This repository includes [SLOF](https://github.com/tomijange/slof) as a Git
submodule. The submodule is installed in editable mode, so changes made under
`slof` are used immediately by the Python package and CLI.

## Setup

```bash
git clone --recurse-submodules <this-repository-url>
# or, after a regular clone:
git submodule update --init --recursive

python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

The upstream package is named `oxn`, and its CLI is `oxn`:

```bash
oxn --help
oxn setup
```

To update the pinned SLOF revision:

```bash
./scripts/update-slof.sh
git commit -m "Update SLOF submodule"
```
