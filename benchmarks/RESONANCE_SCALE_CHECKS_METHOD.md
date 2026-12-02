# Resonance scale check procedures

[Run the checks and read the results](RESONANCE_SCALE_CHECKS.md).

1. **Known formant change.** The envelope of every frame is resampled along frequency by
   ratios 0.80, 0.90, 0.95, 1.00, 1.05, 1.10 and 1.20, linearly in log power, so a peak at f
   moves to r·f; F0 and aperiodicity are unchanged. For r below 1 the frequencies that would
   read the envelope above 8 kHz hold its value at 8 kHz: at 0.80 the top 1.6 kHz is flat, all
   of it above the 5.5 kHz the fit uses. For r above 1 the source above 8/r kHz moves past
   8 kHz and is dropped. Per ratio: the spread of the change, how often the ratio range the two intervals
   allow (after's low over before's high, to after's high over before's low) holds the true
   ratio, and per speaker the least-squares slope, with intercept, of the measured on the true
   change through the ratios that have a reading. The range is wider than either 95 % interval
   and has no nominal coverage of its own.
2. **Pitch change, envelope fixed.** WORLD F0 multiplied by 0.5, 0.75, 1.5 and 2.0; envelope
   and aperiodicity unchanged. The imposed median F0 of each file is recorded so the changes can
   be read by absolute pitch, in bands below 150, 150–300, 300–450 and from 450 Hz.
3. **Breathier source, envelope fixed.** The D4C aperiodicity (0 periodic, 1 noise) of every
   frame and frequency is multiplied by 10^(g/20) and capped at 1, for g = 10 and 20 dB; F0 and
   envelope unchanged. This is a vocoder manipulation of real speech, standing in for real
   breathy speech with a known answer, which the suite lacks; the answer is no change.
4. **Noise.** White Gaussian noise added to the original at 30, 20 and 10 dB below the whole
   file's mean power, with a seed per speaker and level. Per level: the change, how often the
   noisy interval excludes the clean scale, the median of the analysis's own SNR estimate, how
   many files that estimate puts under the 30 dB warning, and the largest change among the
   files it does not.
5. **Channel.** An 8th-order Butterworth low-pass (causal, `scipy.signal.sosfilt`) at 4 kHz and
   at 3.4 kHz, and the original resampled to 8 kHz and back to 16 kHz with Praat's resampler.
   The statistic proposed to flag them uses only the harmonic frames the fit reads: per frame,
   the mean level of the harmonics between 3.6 and 5.5 kHz minus the mean level of those
   between 1 and 3.4 kHz, in dB; the median over frames with harmonics in both bands. Its
   distribution is reported for the original, each noise level and each channel, with the
   threshold that separates the filtered files from the original and noisy ones with the
   fewest errors. The engine does not use it.
6. **Narrow content.** All usable frames of the run (no frame cap) are read once; each frame's
   best template at the full fit is taken from `frame_costs`. For m = 1, 2, 4, 8, 16 and 32, 12
   times per speaker, m of the templates in use (all of them when fewer than m are in use) are drawn
   and the fit is restricted to the frames assigned to them. A draw is kept when the engine would give that restricted fit an estimate
   (300 frames or more, minimum inside the shift range, variety at least 6.5, margin at least
   0.3). Each kept draw is
   compared with two controls of the same frame count: m runs of consecutive usable voiced frames
   of near-equal count placed at random, which matches the clustering of a few speech sounds into few
   stretches of time, and frames drawn at random. The table gives the 95th percentile of the
   absolute change from the speaker's full fit in each column. A speaker whose full fit the
   engine withholds, for any reason, has no draws.
