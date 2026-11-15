#!/usr/bin/env bash
# Install the Rust toolchain rust/rust-toolchain.toml pins, for every CI job that builds the
# core: the job "Rust core" and each job whose uv sync builds the package's binding.
#
# scripts/install_rustup.sh installs rustup, and rustup installs the channel the toolchain
# file names. The Linux fleet runners share one host and one user: there rustup, Cargo's
# registry and one build directory per runner persist under the user's cache, so a toolchain
# installs once, and installs take a lock. macOS has no flock, so each Mac runner keeps its own
# toolchain in its tool cache; a runner runs one job at a time, so its installs need no lock.
# Hosted runners install into RUNNER_TEMP on every run.
set -euo pipefail

shared=false
if [ "${RUNNER_ENVIRONMENT:-}" != self-hosted ]; then
  root="${RUNNER_TEMP:?}/rust"
  target_dir="$root/target"
elif [ "$(uname -s)" = Darwin ]; then
  root="${RUNNER_TOOL_CACHE:?}/vocal-analyzer-rust"
  target_dir="$root/target"
else
  shared=true
  root="$HOME/.cache/vocal-analyzer/rust"
  target_dir="$root/target/${RUNNER_NAME:?}"
fi
export RUSTUP_HOME="$root/rustup"
export CARGO_HOME="$root/cargo"
mkdir -p "$root"

install_toolchain() {
  scripts/install_rustup.sh
  (cd rust && "$CARGO_HOME/bin/rustup" toolchain install --no-self-update)
}
if [ "$shared" = true ]; then
  (
    flock 9
    install_toolchain
  ) 9>"$root/install.lock"
else
  install_toolchain
fi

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
