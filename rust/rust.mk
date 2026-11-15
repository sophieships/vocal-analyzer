## Rust estimator core (rust/, docs/adr/0012-rust-estimator-core.md)

# The toolchain rust/rust-toolchain.toml pins applies to every cargo run under rust/.
CARGO_TARGET_DIR ?= $(CURDIR)/rust/target
export CARGO_TARGET_DIR
VOCAL_CORE_WASM := $(CARGO_TARGET_DIR)/wasm32-unknown-unknown/release/vocal_core_wasm.wasm

.PHONY: rust-check
rust-check: ## Check Rust formatting, run Clippy with warnings denied (native and wasm32) and run the Rust tests
	cd rust && cargo fmt --all --check
	cd rust && cargo clippy --locked --workspace --all-targets -- -D warnings
	cd rust && cargo clippy --locked -p vocal-core-wasm --target wasm32-unknown-unknown -- -D warnings
	cd rust && cargo test --locked --workspace

.PHONY: rust-wasm
rust-wasm: ## Build the WebAssembly core (vocal_core_wasm.wasm under CARGO_TARGET_DIR)
	cd rust && cargo build --locked --release -p vocal-core-wasm --target wasm32-unknown-unknown

.PHONY: rust-develop
rust-develop: ## Rebuild the Python binding into .venv after rust/ changed, keeping what make sync installed
	uv sync --inexact

.PHONY: rust-parity
rust-parity: rust-develop rust-wasm ## Compare the Rust core with the Python reference, and native with WebAssembly output
	VOCAL_REQUIRE_RUST_CORE=1 VOCAL_CORE_WASM="$(VOCAL_CORE_WASM)" uv run pytest -q tests/test_rust_core
