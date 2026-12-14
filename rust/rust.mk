## Rust estimator core (rust/, docs/adr/0012-rust-estimator-core.md)

# The toolchain rust/rust-toolchain.toml pins applies to every cargo run under rust/.
CARGO_TARGET_DIR ?= $(CURDIR)/rust/target
export CARGO_TARGET_DIR
BUILT_VOCAL_CORE_WASM := $(CARGO_TARGET_DIR)/wasm32-unknown-unknown/release/vocal_core_wasm.wasm
# A panic message embeds its source path. Cargo passes workspace paths relative to rust/ and
# the standard library's as /rustc/<commit>/; a dependency's path under CARGO_HOME is
# written as /cargo, so the module's bytes do not depend on where the checkout or Cargo's
# registry is. Every cargo run for wasm32 gets the flag, so Clippy and builds share one cache.
export CARGO_TARGET_WASM32_UNKNOWN_UNKNOWN_RUSTFLAGS := --remap-path-prefix=$(CARGO_HOME)=/cargo

# Keep production restrictions off test and example targets. Forbid prevents
# a source attribute from weakening a library check.
RUST_LIB_LINTS := -D warnings -F unfulfilled_lint_expectations \
	-F clippy::indexing_slicing -F clippy::unwrap_used -F clippy::expect_used -F clippy::panic \
	-F clippy::missing_errors_doc -F clippy::missing_panics_doc \
	-F clippy::missing_safety_doc -F clippy::undocumented_unsafe_blocks

.PHONY: rust-check
rust-check: ## Check Rust formatting, run Clippy with warnings denied (native and wasm32) and run the Rust tests
	cd rust && cargo fmt --all --check
	cd rust && cargo clippy --locked --workspace --all-targets --all-features -- -D warnings
	cd rust && cargo clippy --locked --workspace --all-features --lib --no-deps -- $(RUST_LIB_LINTS)
	cd rust && cargo clippy --locked -p vocal-core -p vocal-core-wasm --lib --no-deps \
		--target wasm32-unknown-unknown -- $(RUST_LIB_LINTS)
	cd rust && cargo clippy --locked -p vocal-core --features resonance-replay --example paired_vowels --target wasm32-unknown-unknown -- -D warnings
	cd rust && cargo test --locked --workspace
	cd rust && cargo test --locked -p vocal-core --features resonance-replay --lib --test resonance_snapshot replay
	cd rust && cargo test --locked -p vocal-core --features resonance-replay --example paired_vowels

.PHONY: rust-wasm
rust-wasm: ## Build the WebAssembly core (vocal_core_wasm.wasm under CARGO_TARGET_DIR)
	cd rust && cargo build --locked --release -p vocal-core-wasm --target wasm32-unknown-unknown

# The browser release ships the module committed in web/vocal-core, so `make web-build`
# needs no Rust toolchain (docs/adr/0012-rust-estimator-core.md, decision 6).
.PHONY: rust-wasm-pin
rust-wasm-pin: rust-wasm ## Copy the built WebAssembly core into web/vocal-core and pin its SHA-256 for the browser release
	node web/vocal-core/pin.mjs write "$(BUILT_VOCAL_CORE_WASM)"

.PHONY: rust-wasm-check
rust-wasm-check: rust-wasm ## Check that the committed WebAssembly core and its pin are what the source builds
	node web/vocal-core/pin.mjs check "$(BUILT_VOCAL_CORE_WASM)"

.PHONY: rust-develop
rust-develop: ## Rebuild the Python binding into .venv after rust/ changed, keeping what make sync installed
	uv sync --inexact

.PHONY: rust-parity
rust-parity: rust-develop rust-wasm ## Hold the Rust core to the committed reference packets, and native to WebAssembly output
	VOCAL_REQUIRE_RUST_CORE=1 VOCAL_CORE_WASM="$(BUILT_VOCAL_CORE_WASM)" uv run pytest -q tests/test_rust_core
