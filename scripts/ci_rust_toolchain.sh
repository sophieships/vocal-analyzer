#!/usr/bin/env bash
# Install the Rust toolchain rust/rust-toolchain.toml pins, for every CI job that builds the
# core: the job "Rust core" and each job whose uv sync builds the package's binding.
#
# rustup-init is pinned by version and sha256, and rustup installs the channel the toolchain
# file names. The fleet runners share one host and one user: there rustup, Cargo's registry
# and one build directory per runner persist under the user's cache, so a toolchain installs
# once, and installs take a lock. Hosted runners install into RUNNER_TEMP on every run.
set -euo pipefail

rustup_version=1.29.2
case "$(uname -m)" in
  x86_64)
    triple=x86_64-unknown-linux-gnu
    sha256=5be191e8c70a5007074254cb74d78dbfdd25cd5a61c27de7b8e5410122ec24f4
    ;;
  aarch64)
    triple=aarch64-unknown-linux-gnu
    sha256=a9c168dbea81a84671c6b7a5c1795cb0eb699020110d107ddfca427bd797e697
    ;;
  *)
    echo "::error::No pinned rustup-init for $(uname -m)."
    exit 1
    ;;
esac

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
  # rustup-init writes rustup before cargo and the other proxies, so an install counts as
  # done only once this marker follows its last step, and an interrupted one runs again.
  done_marker="$CARGO_HOME/rustup-init-$rustup_version.done"
  if [ ! -e "$done_marker" ]; then
    # rustup chooses what to do from the name it runs under, so the installer keeps its name.
    # It lands under RUSTUP_HOME, where the next attempt clears what a failed one left.
    init_dir="$RUSTUP_HOME/rustup-init"
    rm -rf -- "${init_dir:?}"
    mkdir -p "$init_dir"
    init="$init_dir/rustup-init"
    curl --proto '=https' --tlsv1.2 -fsSL -o "$init" \
      "https://static.rust-lang.org/rustup/archive/$rustup_version/$triple/rustup-init"
    echo "$sha256  $init" | sha256sum --check --quiet
    chmod +x "$init"
    "$init" -y --no-modify-path --profile minimal --default-toolchain none
    rm -rf -- "${init_dir:?}"
    "$CARGO_HOME/bin/rustup" set auto-self-update disable
    touch "$done_marker"
  fi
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
