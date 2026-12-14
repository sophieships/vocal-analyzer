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

.PHONY: bench-paired-vowels
bench-paired-vowels: ## Replay same-note synthetic controls in both orders through the fixed-lag pitch tracker
	cd rust && cargo build --locked --release -p vocal-core --features resonance-replay --example paired_vowels
	uv run python -m benchmarks.paired_vowels
