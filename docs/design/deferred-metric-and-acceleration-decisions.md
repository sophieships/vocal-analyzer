# Deferred Metric and Acceleration Decisions

Date: 2026-05-06

This note resolves three decision-gated backlog items by keeping the default
application small, deterministic, and benchmarkable. These are not permanent
research rejections; they are product decisions for the current pre-release
scope.

## Acoustic Breathiness Index

Decision: do not add ABI yet.

Rationale:

- The current voice-quality baseline already includes CPPS, corrected
  H1*-H2*, H1*-A3*, residual H1*, HNR, and SNR-aware confidence messaging.
- ABI would require several new extractors that are not otherwise needed:
  glottal-to-noise excitation ratio, extra cepstral measures, and multiple
  spectral-slope bands.
- Multiple ABI variants are published. Until the project chooses one variant
  and defines benchmark fixtures for it, adding an index would create a
  difficult-to-validate aggregate score.

Reopen criteria:

- Select a single ABI variant and cite the exact formula.
- Add fixture-level expected ranges and failure-mode tests.
- Show that ABI adds actionable signal beyond CPPS and the existing
  corrected voice-quality ladder.

Resolves: #105.

## Hardware-Accelerated Transcription

Decision: local MLX acceleration ships; CUDA does not.

The `transcribe` extra installs faster-whisper (CTranslate2) as the
cross-platform default and, on Darwin arm64, mlx-whisper alongside it. Backend
selection is `--backend auto|faster-whisper|mlx` on `vocal-analyzer transcribe`
(default `auto`, which prefers MLX on Apple Silicon when mlx-whisper is
installed and falls back to faster-whisper everywhere else). The choice is
persisted with `vocal-analyzer config set whisper-backend`.

Docker GPU support stays out of the default image: CUDA needs a separately
validated image and host setup, and the default `make up` path stays CPU-only
and portable. Reopen criteria for CUDA: add a GPU image or Compose override
plus an acceptance smoke on a validated NVIDIA host using
`ctranslate2.get_cuda_device_count()` and a real
`WhisperModel(..., device="cuda")` load.

Resolves: #121.

## Phone-Level Sibilant Segmentation

Decision: do not add MFA or Allosaurus yet. Keep the dependency-free
energy/ZCR detector and the transcript word-gated path as the supported
sibilant methods.

Rationale:

- The current implementation intentionally caps heuristic confidence at
  `moderate` and documents why it cannot distinguish /s/ from neighboring
  fricatives with phone-level certainty.
- MFA would add a heavyweight dictionary/acoustic-model workflow; Allosaurus
  would add a neural phone recognizer. Both need install-footprint and accuracy
  validation before becoming part of the product surface.
- The existing word-gated mode already improves precision when transcription
  is available without requiring another large optional dependency.

Reopen criteria:

- Pick exactly one phone segmentation dependency and put it behind an optional
  extra.
- Add shared reference clips comparing heuristic, word-gated, and phone-level
  /s/ intervals.
- Raise confidence above `moderate` only for phone-level results whose
  interval quality passes those fixtures.

Resolves: #131.
