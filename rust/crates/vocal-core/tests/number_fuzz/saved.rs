//! The measurements of a finished recording, fed sound that no recording should hold.

use crate::signals::{Rng, clip, noise, offset, square, tone, voice};
use vocal_core::prob_pitch::{ProbPitchConfig, ProbPitchFrame, track_pitch_viterbi};
use vocal_core::{
    burg, cpps, formant_peaks, harmonics, hnr, intensity, ltas, mp3, perturbation, pitch, quality,
    resonance_scale_batch, roots, saved, saved_stage2, sibilant_batch,
};

const MP3: &[u8] = include_bytes!("../../../../../spikes/fixtures/cmu-slt-a0001-mono.mp3");
const ODD: [f64; 14] = [
    f64::NAN,
    f64::INFINITY,
    f64::NEG_INFINITY,
    f64::MAX,
    f64::MIN,
    f64::MIN_POSITIVE,
    5e-324,
    0.0,
    -0.0,
    -1.0,
    1.0,
    0.01,
    75.0,
    16_000.0,
];
const RATES: [u32; 12] = [
    0,
    1,
    199,
    200,
    7_999,
    8_000,
    8_001,
    11_025,
    44_100,
    192_000,
    768_000,
    u32::MAX,
];

fn range(value: Option<f64>, low: f64, high: f64, what: &str) {
    if let Some(v) = value {
        assert!((low..=high).contains(&v), "{what} {v}");
    }
}

fn check_track(track: &[ProbPitchFrame], floor: f64, ceiling: f64) {
    for frame in track {
        assert!(frame.time_s.is_finite() && (0.0..=1.0).contains(&frame.confidence));
        assert_eq!(frame.voiced, frame.f0_hz.is_some());
        range(frame.f0_hz, floor, ceiling, "tracked pitch");
    }
}

/// Every measurement that takes samples and a rate. Real recordings reach the core as
/// finite samples no larger than an `f32`, so only those must give finite numbers.
fn measure_all(x: &[f64], rate: u32) {
    let hz = f64::from(rate);
    let real = x.iter().all(|s| s.abs() <= f64::from(f32::MAX));
    let limit = if real { 1e4 } else { f64::INFINITY };
    // The tracker sizes its window from the rate; recordings reach it at 16 kHz or below.
    if rate <= 44_100
        && let Ok(track) = track_pitch_viterbi(x.to_vec(), rate, &ProbPitchConfig::default())
    {
        check_track(&track, 60.0, 700.0);
    }
    if let Ok(e) = pitch::estimate_f0(x, rate, &pitch::PitchOptions::default()) {
        range(e.f0_hz, 74.99, 600.01, "pitch");
        assert!((0.0..=1.0).contains(&e.confidence));
    }
    if let Ok(q) = quality::estimate_live_quality(x, rate, 0.001, 0.0) {
        range(q.brightness, 0.0, 1.0, "brightness");
        range(q.periodicity, 0.0, 1.0, "periodicity");
    }
    range(hnr::hnr_db(x, rate, 75.0), -200.0, 100.0, "HNR");
    range(cpps::extract_cpps(x.to_vec(), rate), 0.0, 300.0, "CPPS");
    let level = intensity::intensity(x, rate, 75.0);
    if real {
        range(level.mean_db, -300.0, 1e3, "intensity");
        assert!(level.values_db.iter().all(|v| v.is_finite()));
    }
    if let Some(l) = ltas::ltas(x, rate).filter(|_| real) {
        range(l.alpha_ratio_db, -limit, limit, "alpha ratio");
        range(l.hammarberg_index_db, -limit, limit, "Hammarberg index");
        range(l.spectral_slope_db_per_oct, -limit, limit, "slope");
    }
    let p = perturbation::perturbation(x, hz, &[150.0, 151.0, 0.0, 149.0, 150.0], 0.005, 0.01);
    if real {
        range(p.jitter_local_percent, 0.0, 100.0, "jitter");
        range(p.shimmer_local_percent, 0.0, 100.0, "shimmer");
    }
    let h = harmonics::harmonics(x, hz, 150.0, &[600.0, 1_500.0, 2_600.0], &[90.0; 3]);
    range(h.raw_h1_h2_db, -limit, limit, "H1-H2");
    range(h.h1_a3_db, -limit, limit, "H1-A3");
    for frame in burg::track(x, rate, 5_500, 5).unwrap_or_default() {
        assert!(frame.iter().all(|v| v.is_finite() && *v >= 0.0));
    }
    if !x.is_empty() {
        let filter = formant_peaks::SHIPPED_PEAK_FILTER;
        if let Ok(Some(f)) = formant_peaks::estimate_frame_formants(x, rate, 5_500.0, 0.0, &filter)
        {
            assert!(f.is_sorted() && f[0] > 0.0 && f[2] < 5_500.0);
        }
    }
    if let Ok(v) = saved::measure("clipping", x, &[], &[hz]) {
        assert!((0.0..=1.0).contains(&v[0]), "clipping {v:?}");
    }
    let times: Vec<f64> = (0..20).map(|i| f64::from(i) * 0.01).collect();
    if let Ok(v) = saved::measure("levels", x, &times, &[hz]) {
        assert!(!real || v.iter().all(|v| !v.is_infinite()));
    }
    for band in sibilant_batch::sibilant_batch(x, &times, x, hz, &[])
        .into_iter()
        .flatten()
    {
        assert!((0.0..=11_000.0).contains(&band.peak_freq_hz));
    }
    let _ = resonance_scale_batch::measure(x, rate, &times, &[150.0; 20]);
}

#[test]
fn every_short_length_at_every_rate_is_measured_or_withheld() {
    let source = voice(120.0, 0.5, 0.05, 8_000);
    for rate in RATES {
        for n in (0..40).chain((40..source.len()).step_by(61)) {
            measure_all(&source[..n], rate);
        }
    }
}

#[test]
fn extreme_samples_never_become_a_measurement_out_of_range() {
    let base = voice(150.0, 0.5, 0.12, 8_000);
    for value in ODD {
        measure_all(&vec![value; 900], 8_000);
        let mut one = base.clone();
        one[500] = value;
        measure_all(&one, 8_000);
    }
    for hz in [0.0, 60.0, 700.0, 3_999.0, 4_000.0] {
        measure_all(&tone(hz, 0.5, 0.12, 8_000), 8_000);
        measure_all(&square(hz, 1.0, 0.12, 8_000), 8_000);
    }
    let loud = f64::from(f32::MAX);
    measure_all(&base.iter().map(|s| s * loud).collect::<Vec<_>>(), 8_000);
    measure_all(&clip(&base, 20.0), 8_000);
    measure_all(&noise(5, 1.0, 0.12, 8_000), 8_000);
}

#[test]
fn odd_settings_are_refused_or_measured_within_them() {
    let x = voice(150.0, 0.5, 0.12, 8_000);
    for a in ODD {
        let _ = hnr::hnr_db(&x, 8_000, a);
        let _ = intensity::intensity(&x, 8_000, a);
        let _ = harmonics::harmonics(&x, a, 150.0, &[a; 3], &[a; 3]);
        let _ = harmonics::harmonics(&x, 8_000.0, a, &[600.0, 1_500.0, a], &[a; 3]);
        let _ = sibilant_batch::sibilant_batch(&x, &[a, 0.0, 9e9, a], &x, a, &[a, a]);
        let _ = resonance_scale_batch::measure(&x, 8_000, &[a, a + 0.01], &[a, 150.0]);
        for b in ODD {
            for (rate, first, hop) in [(8_000.0, a, b), (a, b, 0.01), (8_000.0, 0.005, a)] {
                let p = perturbation::perturbation(&x, rate, &[150.0, b, 150.0, a], first, hop);
                range(p.jitter_local_percent, 0.0, 100.0, "jitter");
                range(p.shimmer_local_percent, 0.0, 100.0, "shimmer");
            }
            let config = ProbPitchConfig {
                pitch_floor_hz: a,
                pitch_ceiling_hz: b,
                ..ProbPitchConfig::default()
            };
            if let Ok(track) = track_pitch_viterbi(x.clone(), 8_000, &config) {
                check_track(&track, a, b);
            }
        }
    }
}

#[test]
fn saved_operations_survive_random_rows_and_arguments() {
    let names = [
        "quartiles",
        "pitch_summary",
        "clipping",
        "levels",
        "ceilings",
        "corridor",
        "medians",
        "dispersion",
        "vtl",
        "stable",
        "merge",
        "classify",
        "aggregate",
        "score",
        "nuclei",
        "",
    ];
    let mut rng = Rng::new(11);
    let mut pick = |n: usize| -> Vec<f64> {
        (0..n)
            .map(|_| match rng.below(0, 3) {
                0 => ODD[rng.below(0, ODD.len())],
                1 => rng.unit(),
                _ => 6_000.0 * rng.unit(),
            })
            .collect()
    };
    for round in 0..150 {
        for name in names {
            let x = pick(round % 49);
            let mut y = pick(round % 13);
            y.sort_by(f64::total_cmp);
            for count in 0..5 {
                let mut args = pick(count);
                if name == "nuclei" && count == 4 {
                    // Hosts pass the contour's own hop and the recording's length.
                    args[1] = 0.01;
                    args[2] = args[2].min(10.0);
                }
                let _ = saved::measure(name, &x, &y, &args);
            }
        }
        let _ = roots::roots(&pick(round % 20));
    }
    for request in [
        "",
        "{}",
        "[",
        "{\"action\":\"timeline\"}",
        "{\"action\":\"perception\"}",
    ] {
        let _ = saved_stage2::saved_stage2_json(request, &[f64::NAN; 3]);
    }
}

#[test]
fn damaged_mp3_is_refused_or_decodes_within_the_budget() {
    let mut rng = Rng::new(7);
    let check = |bytes: &[u8], budget: usize| {
        if let Ok((pcm, rate)) = mp3::decode(bytes, budget) {
            assert!(!pcm.is_empty() && pcm.len() <= budget && rate > 0);
            assert!(pcm.iter().all(|s| s.is_finite()));
        }
    };
    let head = &MP3[..3_000];
    for end in (0..500).chain((500..head.len()).step_by(37)) {
        check(&head[..end], 1 << 20);
    }
    for budget in [0, 1, 500, 1_152] {
        check(head, budget);
    }
    for _ in 0..60 {
        let mut bytes = head.to_vec();
        bytes[rng.below(0, 3_000)] ^= 1 << rng.below(0, 8);
        check(&bytes, 1 << 20);
    }
    let junk: Vec<u8> = (0..4_000).map(|_| rng.next() as u8).collect();
    check(&junk, 1 << 20);
}

#[test]
fn half_the_level_or_a_constant_offset_keeps_pitch_noise_and_cepstrum() {
    for f0 in [110.0, 210.0] {
        let x: Vec<f64> = voice(f0, 0.5, 0.4, 8_000)
            .iter()
            .zip(noise(3, 0.002, 0.4, 8_000))
            .map(|(a, b)| a + b)
            .collect();
        let measure = |x: &[f64]| {
            let track = track_pitch_viterbi(x.to_vec(), 8_000, &ProbPitchConfig::default());
            let pitch: Vec<f64> = track.unwrap().iter().map(|f| f.f0_hz.unwrap()).collect();
            let p = perturbation::perturbation(x, 8_000.0, &vec![f0; pitch.len()], 0.025, 0.01);
            let others = [
                hnr::hnr_db(x, 8_000, 75.0).unwrap(),
                cpps::extract_cpps(x.to_vec(), 8_000).unwrap(),
                p.jitter_local_percent.unwrap(),
            ];
            (pitch, others)
        };
        let (pitch, others) = measure(&x);
        let half: Vec<f64> = x.iter().map(|s| s * 0.5).collect();
        for changed in [half, offset(&x, 0.1)] {
            let (p, o) = measure(&changed);
            // A tenth of a percent is far below what anyone can hear or act on.
            assert!(p.iter().zip(&pitch).all(|(a, b)| (a - b).abs() < 0.001 * b));
            // Results are rounded to 0.1 dB, 0.01 dB and 0.001 percent.
            for ((a, b), step) in o.iter().zip(others).zip([0.11, 0.021, 0.0021]) {
                assert!((a - b).abs() < step, "{f0} {a} {b}");
            }
        }
    }
}

#[test]
#[ignore = "known failure: a pulse in silence reads as perfectly harmonic"]
fn a_single_click_has_no_harmonics_to_noise_ratio() {
    let mut x = vec![0.0; 1_000];
    x[500] = 1.0;
    // One pulse repeats nothing, so there is no harmonic part to compare with noise.
    assert_eq!(hnr::hnr_db(&x, 8_000, 75.0), None);
}

#[test]
#[ignore = "known failure: a constant offset takes up a pole of the formant fit"]
fn a_constant_offset_keeps_the_formants() {
    let x = voice(110.0, 0.05, 0.3, 8_000);
    let medians = |x: &[f64]| {
        let frames = burg::track(x, 8_000, 4_000, 4).unwrap();
        [1, 2, 3].map(|k| {
            let column: Vec<f64> = frames.iter().map(|r| r[k]).collect();
            vocal_core::numeric::median(&column)
        })
    };
    for (a, b) in medians(&x).iter().zip(medians(&offset(&x, 0.1))) {
        // Formant tracks of one vowel vary by more than one percent between frames.
        assert!((a - b).abs() < 0.01 * a, "{a} {b}");
    }
}

#[test]
fn a_constant_has_no_harmonics_to_noise_ratio() {
    for constant in [0.01, 0.1, 0.3] {
        assert_eq!(hnr::hnr_db(&vec![constant; 900], 8_000, 75.0), None);
    }
}

#[test]
fn an_offset_keeps_the_intensity() {
    let x = tone(150.0, 0.1, 0.4, 8_000);
    let db = |x: &[f64]| intensity::intensity(x, 8_000, 75.0).mean_db.unwrap();
    // The mean is rounded to 0.01 dB.
    assert!((db(&x) - db(&offset(&x, 0.1))).abs() < 0.021);
}

#[test]
fn clipping_counts_both_signs() {
    for sample in [1.0_f32, -1.0] {
        let levels = vocal_core::levels::compute_level_metrics(&[sample; 4], 1e-4, 0.999).unwrap();
        assert_eq!(levels.clipping_fraction, 1.0);
    }
}
