use vocal_core::InvalidArgument;
use vocal_core::resampling::{DEFAULT_NUM_TAPS, StreamingDecimator};

fn tone(rate_hz: u32, frequency_hz: f64, seconds: f64) -> Vec<f64> {
    let count = (f64::from(rate_hz) * seconds) as usize;
    (0..count)
        .map(|index| {
            let phase = 2.0 * core::f64::consts::PI * frequency_hz * index as f64;
            0.5 * libm::sin(phase / f64::from(rate_hz))
        })
        .collect()
}

fn decimate_in_chunks(rate_hz: u32, samples: &[f64], chunk_sizes: &[usize]) -> Vec<f32> {
    let mut decimator = StreamingDecimator::new(rate_hz, 16_000, DEFAULT_NUM_TAPS).unwrap();
    let mut output = Vec::new();
    let mut start = 0;
    for &size in chunk_sizes.iter().cycle() {
        if start >= samples.len() {
            break;
        }
        let end = (start + size).min(samples.len());
        output.extend(decimator.process(&samples[start..end]));
        start = end;
    }
    output
}

fn rms(values: &[f32]) -> f64 {
    let total: f64 = values.iter().map(|&v| f64::from(v) * f64::from(v)).sum();
    (total / values.len() as f64).sqrt()
}

fn bits(values: &[f32]) -> Vec<u32> {
    values.iter().map(|value| value.to_bits()).collect()
}

#[test]
fn chunked_decimation_at_an_integer_ratio_equals_whole_stream_decimation_bit_for_bit() {
    for rate_hz in [48_000, 32_000] {
        let samples = tone(rate_hz, 440.0, 0.5);
        let whole = decimate_in_chunks(rate_hz, &samples, &[samples.len()]);
        for chunks in [&[960][..], &[1, 7, 128, 961, 3]] {
            let chunked = decimate_in_chunks(rate_hz, &samples, chunks);
            assert_eq!(
                bits(&chunked),
                bits(&whole),
                "{rate_hz} Hz in chunks {chunks:?}"
            );
        }
    }
}

#[test]
fn chunked_decimation_at_44_1_khz_stays_within_one_float32_step_of_whole_stream() {
    // The fractional read head restarts from each chunk's origin, so a position can round
    // differently than in one pass, and its float32 sample then lands one step away (23 of
    // 8000 samples here).
    let samples = tone(44_100, 440.0, 0.5);
    let whole = decimate_in_chunks(44_100, &samples, &[samples.len()]);
    let chunked = decimate_in_chunks(44_100, &samples, &[960]);
    assert_eq!(chunked.len(), whole.len());
    for (a, b) in chunked.iter().zip(&whole) {
        assert!(
            (a - b).abs() <= f32::EPSILON * a.abs().max(b.abs()),
            "{a} vs {b}"
        );
    }
}

#[test]
fn half_a_second_at_48_khz_gives_8000_samples_at_16_khz() {
    let samples = tone(48_000, 440.0, 0.5);
    assert_eq!(decimate_in_chunks(48_000, &samples, &[960]).len(), 8_000);
}

#[test]
fn a_tone_in_the_formant_band_keeps_its_level() {
    // 0.5 amplitude sine: RMS 0.35355. The first 100 output samples hold the filter's
    // start-up transient (201 taps at 48 kHz span 67 output samples).
    let output = decimate_in_chunks(48_000, &tone(48_000, 1_000.0, 0.5), &[960]);
    assert!((rms(&output[100..]) - 0.353_553).abs() < 0.001);
}

#[test]
fn a_tone_above_the_16_khz_nyquist_is_removed() {
    // 11 kHz would alias to 5 kHz; the stopband leaves under 1e-3 of its RMS.
    let output = decimate_in_chunks(48_000, &tone(48_000, 11_000.0, 0.5), &[960]);
    assert!(rms(&output[100..]) < 3.5e-4);
}

#[test]
fn a_source_at_or_below_16_khz_passes_through_as_float32() {
    let mut decimator = StreamingDecimator::new(8_000, 16_000, DEFAULT_NUM_TAPS).unwrap();
    assert!(decimator.is_identity());
    assert_eq!(decimator.output_rate_hz(), 8_000);
    assert_eq!(decimator.process(&[0.1, -0.25]), vec![0.1_f32, -0.25]);
}

#[test]
fn an_empty_chunk_yields_nothing_and_keeps_the_state() {
    let samples = tone(44_100, 300.0, 0.1);
    let mut decimator = StreamingDecimator::new(44_100, 16_000, DEFAULT_NUM_TAPS).unwrap();
    let mut with_empty = decimator.process(&samples[..1000]);
    assert!(decimator.process(&[]).is_empty());
    with_empty.extend(decimator.process(&samples[1000..]));
    assert_eq!(
        with_empty,
        decimate_in_chunks(44_100, &samples, &[samples.len()])
    );
}

#[test]
fn invalid_configurations_are_rejected() {
    assert_eq!(
        StreamingDecimator::new(0, 16_000, 201).unwrap_err(),
        InvalidArgument("sample rates must be positive")
    );
    assert_eq!(
        StreamingDecimator::new(48_000, 16_000, 2).unwrap_err(),
        InvalidArgument("num_taps must be at least 3")
    );
    assert_eq!(
        StreamingDecimator::new(48_000, 16_000, usize::MAX).unwrap_err(),
        InvalidArgument("num_taps exceeds addressable memory")
    );
}
