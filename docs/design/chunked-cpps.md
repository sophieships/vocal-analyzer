# Chunked CPPS

Recordings with more than 5,000 CPPS frames (10 s) compute CPPS a chunk of frames at a
time instead of from one whole-recording cepstrogram, so cepstrogram memory no longer
grows with duration. The whole-recording 10 kHz resample and the per-frame output
array still do. Peak resident memory of a fresh process running `extract_cpps`
(macOS arm64, one run each) fell from 820.9 to 343.7 MB for 120 s of audio and from
1,273.6 to 575.3 MB for 300 s. The frame count and first frame time are Praat's,
computed from the original sound as "To PowerCepstrogram" computes them. The 10 kHz
resample and the pre-emphasis are Praat's own, so every window reads the samples of
the whole-recording analysis. Chunks overlap by more frames than the 10 ms time
smoothing reaches. Recordings up to one chunk still use Praat's whole-recording
analysis, and their values are unchanged.

When the resample has an even sample count, every window start falls halfway between
two samples (a window tie). Praat's whole-recording analysis decides each tie per frame
by floating-point rounding, and the decision differs between builds: native arm64 fuses
the frame-time multiply-add, while WebAssembly and x86-64 do not. Chunks always take the
later sample, the direction of Praat's rounding rule (decided 15 Nov 2026). Replaying
Praat's per-frame choice reproduces Mac Praat exactly, but costs about 40 % more CPPS
time on those recordings and needs platform detection.

So on tie recordings longer than one chunk the stored value can change in the second
decimal. Measured on macOS arm64: RAVDESS actor 2 repeated to 10.9 s, 5.68 → 5.69 dB;
a 60 s synthetic Klatt vowel, 21.37 → 21.40 dB; pitch-shifted speech resynthesis at
60 s, −0.006 dB in the mean. Recordings without ties do not change.

On voice recordings the tie effect varies from frame to frame with the signal and
mostly averages out. Pure tones and constant input are the known exception: every
frame meets the tie at the same signal phase, so the difference does not average out.
A 60 s sine at 255 Hz moves +0.573 dB (9.36 → 9.93), a 60 s sine at 180 Hz +0.202 dB
(8.65 → 8.85), and 12 s of constant 0.2 +0.298 dB (9.24 → 9.54).

`cpps_db` keeps method version 1. The estimator is unchanged: the same frames, the
same parameters and the same mean over frames. The tie choice is the one part Praat
itself leaves to floating-point rounding, and Praat's own browser and Mac builds
already store different values from it at the same version. On recorded voice the
chunked difference is the same size as that build difference, so a new version would
mark as a different method values that differ by less than the installed and browser
values do under one version.

`python -m benchmarks.cpps_parity` is the parity gate for changes to this computation.
It runs the chunked computation on every recording at least one 100 ms window long, at
the production chunk size and a small one, and reports each class separately. Shorter
recordings are listed as skipped, because Praat shortens its window to them and
production analyses them whole. Each recording must match Praat's frame count and
first frame time, and report no stored value exactly when Praat reports none. Its
mean per-frame CPP must be within 0.005 dB of Praat's without window ties and within
0.1 dB with them. Forced onto short corpus files, the tie rule missed Praat by up to
0.096 dB (synthetic 1.2 s vowels) and 0.048 dB (RAVDESS, 3.6 s); Praat's own browser
build missed its Mac build by up to 0.008 dB on the same files. The 0.1 dB bound holds
for voice recordings only. The gate also generates the three tone and constant signals
above on every run and holds them, as a class of their own, to 0.6 dB, so a change
that makes them worse fails.
