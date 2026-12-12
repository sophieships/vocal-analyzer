use core::f64::consts::TAU;
use vocal_core::{hnr::hnr_db, intensity::intensity, ltas::ltas};

fn tone(length: usize) -> Vec<f64> {
    (0..length)
        .map(|i| 0.3 * libm::sin(TAU * 200.0 * i as f64 / 16000.0))
        .collect()
}

#[test]
fn hnr_separates_periodic_and_noisy_signals() {
    let mut x = tone(8000);
    assert!(hnr_db(&x, 16000, 75.0).unwrap() > 80.0);
    let mut seed = 123_u32;
    for sample in &mut x {
        seed = seed.wrapping_mul(1664525).wrapping_add(1013904223);
        *sample += 0.2 * (f64::from(seed) / f64::from(u32::MAX) - 0.5);
    }
    assert!((10.0..13.0).contains(&hnr_db(&x, 16000, 75.0).unwrap()));
}

#[test]
fn silence_has_a_finite_intensity_floor_and_no_hnr() {
    for level in [0.0, 0.1] {
        let samples = vec![level; 16000];
        assert_eq!(hnr_db(&samples, 16000, 75.0), None);
        let contour = intensity(&samples, 16000, 75.0);
        assert_eq!(contour.mean_db, Some(-300.0));
        assert_eq!(contour.values_db, vec![-300.0; 86]);
    }
}

#[test]
fn incomplete_windows_are_unavailable() {
    let x = tone(100);
    assert_eq!(hnr_db(&x, 16000, 75.0), None);
    assert_eq!(intensity(&x, 16000, 75.0).mean_db, None);
    assert!(ltas(&x, 16000).is_none());
}

#[test]
fn intensity_tracks_level_after_removing_dc() {
    let mut x = tone(16000);
    let base = intensity(&x, 16000, 100.0);
    assert_eq!(base.mean_db, Some(80.51));
    for sample in &mut x {
        *sample = 0.1 + 2.0 * *sample;
    }
    let louder = intensity(&x, 16000, 100.0);
    assert_eq!(louder.mean_db, Some(86.53));
    assert_eq!(louder.values_db.len(), 117);
}

#[test]
fn overlapping_ltas_windows_preserve_total_power() {
    let spectrum = ltas(&tone(320000), 16000).unwrap();
    assert!((spectrum.band_power.iter().sum::<f64>() - 0.045).abs() < 1e-10);
    assert!(spectrum.band_power[1] + spectrum.band_power[2] > 0.044);
}

#[test]
fn low_nyquist_still_allows_a_slope_fit() {
    let spectrum = ltas(&tone(8000), 8000).unwrap();
    assert_eq!(spectrum.alpha_ratio_db, None);
    assert_eq!(spectrum.hammarberg_index_db, None);
    assert!(spectrum.spectral_slope_db_per_oct.unwrap() < 0.0);
}
