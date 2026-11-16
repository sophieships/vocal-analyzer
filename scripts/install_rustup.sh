#!/usr/bin/env bash
# Install rustup, with no toolchain, into $CARGO_HOME/bin unless an earlier run finished it.
#
# rustup-init is pinned by version and sha256. CI (scripts/ci_rust_toolchain.sh) and the
# Docker image's toolchain stage both install rustup with this script, then install the
# toolchain rust/rust-toolchain.toml pins. RUSTUP_HOME and CARGO_HOME must be set.
set -euo pipefail

: "${RUSTUP_HOME:?}" "${CARGO_HOME:?}"
rustup_version=1.29.2
# rustup-init writes rustup before cargo and the other proxies, so an install counts as done
# only once this marker follows its last step, and an interrupted one runs again.
done_marker="$CARGO_HOME/rustup-init-$rustup_version.done"
if [ -e "$done_marker" ]; then
  exit 0
fi
case "$(uname -s) $(uname -m)" in
  "Linux x86_64")
    triple=x86_64-unknown-linux-gnu
    sha256=5be191e8c70a5007074254cb74d78dbfdd25cd5a61c27de7b8e5410122ec24f4
    ;;
  "Linux aarch64")
    triple=aarch64-unknown-linux-gnu
    sha256=a9c168dbea81a84671c6b7a5c1795cb0eb699020110d107ddfca427bd797e697
    ;;
  "Darwin arm64")
    triple=aarch64-apple-darwin
    sha256=f7c7e11eb2e07f006e532a8aaac77b32f4527d305ac386c0c633ca6133d35ca9
    ;;
  *)
    echo "::error::No pinned rustup-init for $(uname -s) $(uname -m)."
    exit 1
    ;;
esac

# rustup-init picks its behaviour from its file name, so the download keeps that name. It
# lands under RUSTUP_HOME, where the next attempt clears what a failed one left.
dir="$RUSTUP_HOME/rustup-init"
rm -rf -- "${dir:?}"
mkdir -p "$dir"
init="$dir/rustup-init"
curl --proto '=https' --tlsv1.2 -fsSL -o "$init" \
  "https://static.rust-lang.org/rustup/archive/$rustup_version/$triple/rustup-init"
# macOS's sha256sum takes no --check from standard input, so the digest is compared here.
actual="$(sha256sum "$init" | cut -d ' ' -f 1)"
if [ "$actual" != "$sha256" ]; then
  echo "::error::rustup-init $rustup_version for $triple has sha256 $actual, not $sha256."
  exit 1
fi
chmod +x "$init"
"$init" -y --no-modify-path --profile minimal --default-toolchain none
rm -rf -- "${dir:?}"
"$CARGO_HOME/bin/rustup" set auto-self-update disable
touch "$done_marker"
