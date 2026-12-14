## Benchmarks (BENCHMARKS.md)

.PHONY: bench
bench: ## Run the benchmark harness (BENCH_ARGS accepts suite/corridor options)
	uv run python -m benchmarks.run $(BENCH_ARGS)

BENCH_SHARED_CACHE ?= $(HOME)/.cache/vocal-analyzer/benchmarks

.PHONY: bench-cache-link
bench-cache-link: ## Read and keep downloaded corpora in BENCH_SHARED_CACHE, so a new worktree downloads none of them again
	@mkdir -p benchmarks/.cache
	@for name in downloads corpus; do \
		if [ -L "benchmarks/.cache/$$name" ]; then \
			echo "benchmarks/.cache/$$name is linked to $$(readlink "benchmarks/.cache/$$name")"; \
		elif [ -e "benchmarks/.cache/$$name" ]; then \
			echo "benchmarks/.cache/$$name holds this checkout's own files; move them away to link it"; exit 1; \
		else \
			mkdir -p "$(BENCH_SHARED_CACHE)/$$name" && \
			ln -s "$(BENCH_SHARED_CACHE)/$$name" "benchmarks/.cache/$$name" && \
			echo "benchmarks/.cache/$$name -> $(BENCH_SHARED_CACHE)/$$name"; \
		fi; \
	done

.PHONY: bench-munson-dolquist
bench-munson-dolquist: ## Run the OSF stimulus suite, including workbook support for a cold cache
	uv run --extra perception python -m benchmarks.run --suite munson-dolquist $(BENCH_ARGS)

.PHONY: bench-munson-dolquist-report
bench-munson-dolquist-report: ## Report workbook comparisons, perturbations and /s/ bands (RUN_DIR=...)
	uv run --extra perception python -m benchmarks.validation.munson_dolquist_report "$(RUN_DIR)"

.PHONY: bench-palette-vowels
bench-palette-vowels: ## Compare the local Palette run's vowel nuclei with TextGrid intervals (RUN_DIR=...)
	@uv run python -m benchmarks.validation.palette_vowels "$(RUN_DIR)"

.PHONY: bench-l2-arctic-sibilants
bench-l2-arctic-sibilants: ## Report corrected sibilant diagnostics (L2_ARCTIC_DIR=... L2_ARCTIC_OUT=...)
	@test -n "$(L2_ARCTIC_DIR)" -a -n "$(L2_ARCTIC_OUT)" || { \
		echo "Set L2_ARCTIC_DIR and L2_ARCTIC_OUT." >&2; exit 1; }
	uv run python -m benchmarks.validation.l2_arctic_sibilants "$(L2_ARCTIC_DIR)" "$(L2_ARCTIC_OUT)"

.PHONY: bench-compare
bench-compare: ## Run a suite and compare it to the registry baseline (SUITE=public-seed CORRIDOR=off)
	@command -v jq >/dev/null 2>&1 || { echo "bench-compare requires jq"; exit 1; }
	@tmp=$$(mktemp) && \
	trap 'rm -f "$$tmp"' EXIT && \
	baseline=$$(uv run python -c 'import sys; from vocal_analyzer.benchmark_reader.baselines import latest_blessed_baseline, registry_key; suite, corridor = sys.argv[1:]; name = latest_blessed_baseline(suite, corridor=corridor); sys.exit(f"No blessed baseline for registry key {registry_key(suite, corridor=corridor)!r}.") if name is None else print(name)' $(SUITE) $(CORRIDOR)) && \
	uv run python -m benchmarks.run --suite $(SUITE) --subset $(BENCH_SUBSET) --corridor $(CORRIDOR) --json > "$$tmp" && \
	run_dir=$$(jq -er .run_dir "$$tmp") && \
	uv run python -m benchmarks.compare against-baseline "$$run_dir" "$$baseline" --suite $(SUITE) --subset $(BENCH_SUBSET) --exit-nonzero-on-fail && \
	uv run python -m benchmarks.validation_report "$$run_dir"

.PHONY: bench-smoke
bench-smoke: SUITE=public-seed
bench-smoke: BENCH_SUBSET=smoke
bench-smoke: bench-compare ## Run hosted-style public benchmark smoke and baseline compare

.PHONY: bench-gold
bench-gold: SUITE=gold-standard
bench-gold: BENCH_SUBSET=all
bench-gold: bench-compare ## Run gold-standard benchmark, compare, and write validation report

.PHONY: bench-robustness
bench-robustness: SUITE=public-seed
bench-robustness: BENCH_SUBSET=robustness
bench-robustness: bench-compare ## Run recording-stressor robustness subset and warning contracts

.PHONY: bench-corridor
bench-corridor: SUITE=sustained-vowel
bench-corridor: BENCH_SUBSET=all
bench-corridor: CORRIDOR=on
bench-corridor: bench-compare ## Run sustained-vowel with the formant-ceiling search on and compare to its corridor-on baseline

.PHONY: bench-repeatability
bench-repeatability: ## Measure headline-metric spread across re-encodes of the public corpus (takes minutes)
	uv run python -m benchmarks.repeatability --output benchmarks/.artifacts/repeatability.json $(REPEATABILITY_ARGS)

.PHONY: bench-no-change
bench-no-change: ## SEM and MDC95 per displayed metric from unchanged-voice recordings (NO_CHANGE_ARGS="--workers 6")
	uv run python -m benchmarks.no_change --output benchmarks/.artifacts/no-change.json $(NO_CHANGE_ARGS)

include benchmarks/resonance_scale/resonance_scale.mk

.PHONY: bench-tube-truth
bench-tube-truth: ## Render the tube-model corpus and tabulate saved-analysis error against its true resonances (takes minutes)
	uv run python -m benchmarks.tube.report --output benchmarks/.artifacts/tube-truth $(TUBE_TRUTH_ARGS)

.PHONY: bench-prob-pitch-cache
bench-prob-pitch-cache: ## Populate the pitch comparison cache, including research-only OPENGLOT
	uv run --group pitch-bench python -m benchmarks.validation.prob_pitch_cache

.PHONY: bench-prob-pitch
bench-prob-pitch: ## Compare Praat, Viterbi and fixed-lag pitch on cached corpora
	uv run python -m benchmarks.validation.prob_pitch

.PHONY: bench-pitch-voicing-cache
bench-pitch-voicing-cache: ## Cache only the EGG development targets and the competing voices
	uv run python -m benchmarks.validation.prob_pitch_cache --voicing

.PHONY: bench-pitch-voicing
bench-pitch-voicing: ## Score pitch and voicing against EGG and filtered Praat (PRAAT=...)
	$(if $(PRAAT),,$(error Set PRAAT to the Praat 7.0.03 executable))
	uv run python -m benchmarks.validation.pitch_voicing "$(PRAAT)"

.PHONY: bench-neural-pitch
bench-neural-pitch: ## Score the SwiftF0 pitch candidate beside shipped pitch (NEURAL_PITCH_ARGS="--take ID=PATH ...")
	uv run --extra neural --group pitch-bench python -m benchmarks.neural_pitch $(NEURAL_PITCH_ARGS)

.PHONY: bench-ptdb-expansion
bench-ptdb-expansion: ## Score 400 PTDB-TUG rows with EGG screening; downloads about 600 MB (PTDB_EXPANSION_ARGS="--workers 3")
	uv run python -m benchmarks.ptdb_expansion $(PTDB_EXPANSION_ARGS)

.PHONY: bench-keele-fda
bench-keele-fda: ## Compare KEELE and FDA pitch references from the research-local cache
	uv run python -m benchmarks.keele_fda $(KEELE_FDA_ARGS)

.PHONY: bench-hillenbrand
bench-hillenbrand: ## Score the research-local Hillenbrand vowel corpus; downloads about 22 MB
	uv run python -m benchmarks.validation.hillenbrand_report $(HILLENBRAND_ARGS)

.PHONY: bench-ceiling-scorecard
bench-ceiling-scorecard: ## Score formant-ceiling window stability and acceptance rows (CEILING_SCORECARD_ARGS="--private-dir DIR")
	uv run --group anchors python -m benchmarks.ceiling_scorecard $(CEILING_SCORECARD_ARGS)

.PHONY: bench-avid
bench-avid: ## Run the local AVID effort suite; caches a 9.95 GB ZIP (AVID_ARGS="--out <dir>")
	uv run python -m benchmarks.validation.avid_run $(AVID_ARGS)
.PHONY: bench-vctk-report
bench-vctk-report: ## Summarize a VCTK continuity run (VCTK_REPORT_ARGS="<run-dir> --rows <output.json>")
	@uv run python -m benchmarks.validation.vctk_report $(VCTK_REPORT_ARGS)

.PHONY: bench-reed-gender
bench-reed-gender: ## Run the research-local Reed EGG and formant study (downloads about 2.5 GB)
	uv run python -m benchmarks.validation.reed_gender_report

.PHONY: bench-phone-aligner
bench-phone-aligner: ## Score phone aligners on LibriSpeech test-clean; downloads about 1.2 GB (PHONE_ALIGNER_ARGS="--per-speaker 20")
	uv run --extra transcribe --extra neural python -m benchmarks.phone_aligner.run $(PHONE_ALIGNER_ARGS)

.PHONY: bench-cohorts
bench-cohorts: ## Audit historical selections and SVD assignments from source metadata
	$(if $(SVD_METADATA),,$(error Set SVD_METADATA to the directory with voice_data.csv and data.tail))
	uv run python -m benchmarks.validation.cohort_audit "$(SVD_METADATA)"

.PHONY: bench-audit
bench-audit: ## Validate registry-pinned baseline bundles and provenance
	uv run python -m benchmarks.baseline_audit

.PHONY: bench-sensitivity
bench-sensitivity: ## Run registered synthetic sensitivity diagnostics (requires published freeze)
	uv run python -m benchmarks.sensitivity $(SENSITIVITY_ARGS)

.PHONY: bench-openglot
bench-openglot: ## Compare OPENGLOT pressure/source pairs in the research-local cache (about 183 MB)
	uv run python -m benchmarks.validation.openglot_report $(OPENGLOT_ARGS)

.PHONY: bench-vocal-weight
bench-vocal-weight: ## Compare microphone cues with EGG contact and synthetic phonation contrasts
	uv run python -m benchmarks.validation.vocal_weight $(VOCAL_WEIGHT_ARGS)
