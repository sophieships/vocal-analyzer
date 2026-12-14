# Included by the top-level Makefile; run these targets from the repository root.

## Resonance scale benchmarks (benchmarks/RESONANCE_SCALE.md, RESONANCE_SCALE_CHECKS.md)

.PHONY: bench-resonance-scale-train
bench-resonance-scale-train: ## Train the resonance scale templates on LibriSpeech dev-clean and rewrite the packaged artifact (RESONANCE_SCALE_ARGS="--workers 6 --out PATH")
	uv run python -m benchmarks.resonance_scale.train $(RESONANCE_SCALE_ARGS)

.PHONY: bench-resonance-scale-heldout
bench-resonance-scale-heldout: ## No-change SEM and MDC95 of the resonance scale on held-out LibriSpeech test-clean runs of 2, 4 and 8 utterances (HELDOUT_ARGS="--workers 6" NO_CHANGE_ARGS="--workers 6")
	uv run python -m benchmarks.resonance_scale.heldout --output benchmarks/.artifacts/resonance-scale/heldout-groups.json $(HELDOUT_ARGS)
	uv run python -m benchmarks.no_change --groups-json benchmarks/.artifacts/resonance-scale/heldout-groups.json --output benchmarks/.artifacts/resonance-scale/heldout.json $(NO_CHANGE_ARGS)

.PHONY: bench-resonance-scale-checks
bench-resonance-scale-checks: ## Resonance scale checks with known changes on held-out LibriSpeech runs: formant, pitch, breathiness, noise, channel, content (CHECKS_ARGS="--workers 4 --speakers N --checks a,b")
	uv run python -m benchmarks.resonance_scale.heldout --output benchmarks/.artifacts/resonance-scale/heldout-groups.json $(HELDOUT_ARGS)
	uv run --group pitch-bench python -m benchmarks.resonance_scale.checks $(CHECKS_ARGS)

.PHONY: bench-resonance-replay
bench-resonance-replay: $(NODE_DEPS) ## Compare native research examples with the regular vowel and saved speech bindings
	cd rust && cargo build --locked --release -p vocal-core --features resonance-replay --example contrast --example speech_scale
	uv run python -m benchmarks.resonance_replay

.PHONY: build-paired-vowels
build-paired-vowels:
	cd rust && cargo build --locked --release -p vocal-core --features resonance-replay --example paired_vowels

.PHONY: bench-paired-vowels
bench-paired-vowels: build-paired-vowels ## Replay same-note synthetic controls in both orders through the fixed-lag pitch tracker
	uv run python -m benchmarks.paired_vowels

.PHONY: bench-paired-challenge
bench-paired-challenge: build-paired-vowels ## Cross source, pitch and tract changes on high “oo” in both orders
	uv run python -m benchmarks.paired_vowel_challenge

.PHONY: bench-paired-performances
bench-paired-performances: build-paired-vowels $(NODE_DEPS) ## Compare public SVD development holds and exact copies (SVD_METADATA=...)
	$(if $(SVD_METADATA),,$(error Set SVD_METADATA to the directory with voice_data.csv and data.tail))
	uv run python -m benchmarks.paired_vowel_performances "$(SVD_METADATA)"

.PHONY: build-paired-worker
build-paired-worker:
	cd rust && cargo build --locked --release -p vocal-core --features resonance-replay --example paired_vowels --target wasm32-unknown-unknown

.PHONY: bench-paired-browser
bench-paired-browser: build-paired-vowels build-paired-worker $(NODE_DEPS) ## Compare paced worker arrivals with native paired vowel readings
	uv run python -m benchmarks.paired_browser "$(CARGO_TARGET_DIR)/wasm32-unknown-unknown/release/examples/paired_vowels.wasm"
