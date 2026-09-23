# Test fixtures

Short audio clips committed so CI runs are deterministic across
machines and platforms. The `transcription-smoke.yml` workflow uses the WAV
file to exercise the faster-whisper transcription path end-to-end on Linux
amd64. The browser parity harness (`spikes/praat_browser`) analyzes all three
files.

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

## `cmu-slt-a0001-mono.mp3` and `cmu-slt-a0001-stereo-44100.mp3`

MP3 encodings of `cmu-slt-a0001.wav`, committed because no MP3 encoder is
available at run time. They are public domain like their source.

- `cmu-slt-a0001-mono.mp3`: 16 kHz mono, 32 kbit/s.
- `cmu-slt-a0001-stereo-44100.mp3`: 44.1 kHz stereo, 128 kbit/s; the right
  channel is the left channel scaled by 0.8.

Regenerate with LAME 3.100 and FFmpeg 7.1:

```bash
lame --quiet --noreplaygain -m m -b 32 spikes/fixtures/cmu-slt-a0001.wav \
    spikes/fixtures/cmu-slt-a0001-mono.mp3
ffmpeg -i spikes/fixtures/cmu-slt-a0001.wav \
    -af "aresample=44100:resampler=soxr,pan=stereo|c0=c0|c1=0.8*c0" \
    -c:a pcm_s16le -bitexact /tmp/cmu-slt-a0001-stereo-44100.wav
lame --quiet --noreplaygain -m s -b 128 --resample 44.1 \
    /tmp/cmu-slt-a0001-stereo-44100.wav spikes/fixtures/cmu-slt-a0001-stereo-44100.mp3
```
