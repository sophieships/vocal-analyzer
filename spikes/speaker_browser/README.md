# Speaker numerical parity probe

The probe reuses the public speech fixture from `spikes/fixtures`, the shared
NumPy Fbank extractor, the production browser inference worker, and the pinned
WeSpeaker model. It keeps user audio and user data directories out of the run.

Prepare using the owned runtime distribution (the `browser-runtime-*` artifact of
a successful "Browser acoustic runtime" run, fetched with `gh run download`) and
the native environment from `make sync` (NumPy 2.4.4 / Parselmouth 0.4.7 / ONNX
Runtime 1.24.3):

```sh
VOCAL_ANALYZER_DATA_DIR=/tmp/speaker-data VOCAL_ANALYZER_CONFIG_DIR=/tmp/speaker-config PYTHONPATH=src uv run python spikes/speaker_browser/prepare.py /tmp/speaker-probe --model /path/to/voxceleb_resnet34_LM.onnx --runtime /path/to/browser-runtime/distribution
node spikes/praat_browser/run.cjs /tmp/speaker-probe /tmp/speaker-results /path/to/chrome
node spikes/praat_browser/run.cjs /tmp/speaker-probe /tmp/speaker-results-firefox firefox
uv run python spikes/speaker_browser/compare.py /tmp/speaker-probe/native.json /tmp/speaker-results/browser.json spikes/speaker_browser/evidence.json
uv run python spikes/speaker_browser/compare.py /tmp/speaker-probe/native.json /tmp/speaker-results-firefox/browser.json spikes/speaker_browser/evidence-firefox.json
```

The runner requires Playwright. The prepared directory contains copied runtime
and model assets, native feature/embedding values, current application source,
and the compiled production speaker worker. The comparison exits nonzero on
an incomplete browser run, changed tensor shape, or numerical tolerance failure.
Committed compact evidence retains fixture/model/runtime hashes and environment
versions; raw vectors, browser screenshots, and network traces stay in `/tmp`.
