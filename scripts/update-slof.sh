#!/usr/bin/env bash

set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
slof_dir="$repo_root/slo-framework"

git -C "$repo_root" submodule update --init --recursive slo-framework

if [[ -n "$(git -C "$slof_dir" status --porcelain)" ]]; then
  echo "Error: slof has uncommitted changes; commit or stash them before updating." >&2
  exit 1
fi

git -C "$slof_dir" fetch --prune origin

default_branch="$(
  git -C "$slof_dir" symbolic-ref --quiet --short refs/remotes/origin/HEAD 2>/dev/null \
    | sed 's#^origin/##' \
    || true
)"

if [[ -z "$default_branch" ]]; then
  if git -C "$slof_dir" show-ref --verify --quiet refs/remotes/origin/main; then
    default_branch="main"
  elif git -C "$slof_dir" show-ref --verify --quiet refs/remotes/origin/master; then
    default_branch="master"
  else
    echo "Error: could not determine the default branch of slof." >&2
    exit 1
  fi
fi

target="origin/$default_branch"
if ! git -C "$slof_dir" show-ref --verify --quiet "refs/remotes/$target"; then
  echo "Error: remote branch $target does not exist." >&2
  exit 1
fi

git -C "$slof_dir" switch --detach "$target"
git -C "$repo_root" add slo-framework

revision="$(git -C "$slof_dir" rev-parse --short HEAD)"
echo "SLOF updated and staged at $revision ($target)."
