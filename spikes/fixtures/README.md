# Spike fixtures

Short audio clips used by spike harnesses (`spikes/whisper_eval.py`) and
the `whisper-eval-linux.yml` CI workflow. These are committed so CI
runs are deterministic across machines and platforms.

## `cmu-slt-a0001.wav`

Source: [CMU Arctic](http://festvox.org/cmu_arctic/) — `cmu_us_slt_arctic`
voice, utterance `arctic_a0001`.

- Content: "Author of the danger trail, Philip Steels, etc."
- Duration: ~3.4 s, 16 kHz, mono, 16-bit PCM
- License: public domain (CMU Arctic is distributed for unrestricted use).

Regenerate via:

```bash
curl -o spikes/fixtures/cmu-slt-a0001.wav \
    http://festvox.org/cmu_arctic/cmu_arctic/cmu_us_slt_arctic/wav/arctic_a0001.wav
```
