## Rust estimator core (rust/, docs/adr/0012-rust-estimator-core.md)

# rustup installs cargo into $(CARGO_HOME)/bin without putting it on PATH, and the
# toolchain rust/rust-toolchain.toml pins applies to every cargo run under rust/.
CARGO_HOME ?= $(HOME)/.cargo
CARGO_TARGET_DIR ?= $(CURDIR)/rust/target
export CARGO_TARGET_DIR
WITH_CARGO := PATH="$(CARGO_HOME)/bin:$$PATH"
VOCAL_CORE_WASM := $(CARGO_TARGET_DIR)/wasm32-unknown-unknown/release/vocal_core_wasm.wasm

.PHONY: rust-check
rust-check: ## Check Rust formatting, run Clippy with warnings denied (native and wasm32) and run the Rust tests
	cd rust && $(WITH_CARGO) cargo fmt --all --check
	cd rust && $(WITH_CARGO) cargo clippy --locked --workspace --all-targets -- -D warnings
	cd rust && $(WITH_CARGO) cargo clippy --locked -p vocal-core-wasm --target wasm32-unknown-unknown -- -D warnings
	cd rust && $(WITH_CARGO) cargo test --locked --workspace

.PHONY: rust-wasm
rust-wasm: ## Build the WebAssembly core (vocal_core_wasm.wasm under CARGO_TARGET_DIR)
	cd rust && $(WITH_CARGO) cargo build --locked --release -p vocal-core-wasm --target wasm32-unknown-unknown

.PHONY: rust-develop
rust-develop: ## Build the Python binding and install it into .venv (make sync removes it)
	$(WITH_CARGO) uv sync --inexact --group rust-core --reinstall-package vocal-analyzer-core

.PHONY: rust-parity
rust-parity: rust-develop rust-wasm ## Compare the Rust core with the Python reference, and native with WebAssembly output
	VOCAL_REQUIRE_RUST_CORE=1 VOCAL_CORE_WASM="$(VOCAL_CORE_WASM)" uv run pytest -q tests/test_rust_core
