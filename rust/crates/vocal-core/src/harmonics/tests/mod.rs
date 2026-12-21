use super::*;

#[test]
fn factored_harmonics_match_full_fft_across_threshold() {
    let full = |x: &[f64], n, bands: Bands| {
        let y = fft::rfft(x, n).unwrap();
        Some(bands.map(|b| {
            y[b].iter()
                .map(|z| libm::hypot(z.re, z.im))
                .fold(0., f64::max)
        }))
    };
    let x: Vec<_> = (0..(1 << 20) + 37)
        .map(|i| {
            let phase = TAU * 183.1 * i as f64 / 16000.;
            libm::sin(phase) + 0.57 * libm::sin(phase * 2.) + 0.12 * libm::cos(phase * 17.)
        })
        .collect();
    for samples in [&x[..1 << 20], &x[..]] {
        let run = |spectrum| {
            measure(
                samples,
                16000.,
                183.1,
                &[500., 1500., 3100.],
                &[70., 100., 150.],
                spectrum,
            )
        };
        let expected = run(full);
        assert!(expected.h1_a3_db.is_some() && expected.corrected_h1_h2_db.is_some());
        assert_eq!(run(peaks), expected);
    }
}

#[test]
fn factored_peaks_match_amplitudes_across_row_nyquist_and_wrap() {
    let n = 1 << 21;
    let mut samples = vec![0.; n / 2 + 1];
    for i in (1..samples.len()).step_by(197) {
        samples[i] = libm::sin(0.123 * i as f64);
    }
    let bands = [32760..32780, 65200..65600, 890000..891111];
    let spectrum = fft::rfft(&samples, n).unwrap();
    let actual = peaks(&samples, n, bands.clone()).unwrap();
    for (range, peak) in bands.into_iter().zip(actual) {
        let expected = spectrum[range]
            .iter()
            .map(|z| libm::hypot(z.re, z.im))
            .fold(0., f64::max);
        assert!((expected - peak).abs() < 1e-10);
    }
}

#[test]
fn unrepresentable_frequency_grid_withholds_harmonics() {
    // At 16 points the bin spacing rounds to zero or puts Nyquist beyond bin 8.
    for rate in [f64::from_bits(22), f64::from_bits(6)] {
        let result = harmonics(&[0.25; 16], rate, f64::from_bits(1), &[], &[]);
        assert_eq!(result, Harmonics::default());
    }
}
