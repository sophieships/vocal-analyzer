#!/usr/bin/env bash
# Install the Rust toolchain rust/rust-toolchain.toml pins, for every CI job that builds the
# core: the job "Rust core" and each job whose uv sync builds the package's binding.
#
# scripts/install_rustup.sh installs rustup, and rustup installs the channel the toolchain
# file names. The fleet runners share one host and one user: there rustup, Cargo's registry
# and one build directory per runner persist under the user's cache, so a toolchain installs
# once, and installs take a lock. Hosted runners install into RUNNER_TEMP on every run.
set -euo pipefail

if [ "${RUNNER_ENVIRONMENT:-}" = self-hosted ]; then
  root="$HOME/.cache/vocal-analyzer/rust"
  target_dir="$root/target/${RUNNER_NAME:?}"
else
  root="${RUNNER_TEMP:?}/rust"
  target_dir="$root/target"
fi
export RUSTUP_HOME="$root/rustup"
export CARGO_HOME="$root/cargo"
mkdir -p "$root"

(
  flock 9
  scripts/install_rustup.sh
  cd rust
  "$CARGO_HOME/bin/rustup" toolchain install --no-self-update
) 9>"$root/install.lock"

# A build directory grows with every dependency and toolchain change; past 8 GiB it
# starts over.
if [ -d "$target_dir" ] && [ "$(du -sk "$target_dir" | cut -f1)" -gt $((8 * 1024 * 1024)) ]; then
  rm -rf -- "${target_dir:?}"
fi

{
  echo "RUSTUP_HOME=$RUSTUP_HOME"
  echo "CARGO_HOME=$CARGO_HOME"
  echo "CARGO_TARGET_DIR=$target_dir"
} >> "${GITHUB_ENV:?}"
echo "$CARGO_HOME/bin" >> "${GITHUB_PATH:?}"
