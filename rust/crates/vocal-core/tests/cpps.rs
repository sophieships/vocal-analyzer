use vocal_core::cpps::extract_cpps;

#[test]
fn noisy_pulse_train_matches_reference_on_short_and_overlapping_windows() {
    let pcm: Vec<_> = (0..1801_i64)
        .map(|i| {
            let noise = ((i * 323 + 79).pow(2) % 1009 - 504) as f64 / 10000.0;
            noise + if i % 56 == 0 { 0.5 } else { 0.0 }
        })
        .collect();
    assert_eq!(extract_cpps(pcm[..501].to_vec(), 10000), Some(13.07));
    assert_eq!(extract_cpps(pcm, 10000), Some(10.88));
}

#[test]
fn undefined_measurements_have_no_value() {
    assert_eq!(extract_cpps(vec![], 16000), None);
    assert_eq!(extract_cpps(vec![0.5; 20], 10000), None);
    assert_eq!(extract_cpps(vec![0.0; 2000], 16000), None);
    for sample in [f64::NAN, f64::INFINITY, f64::NEG_INFINITY] {
        let mut pcm = vec![0.2; 1200];
        pcm[900] = sample;
        assert_eq!(extract_cpps(pcm, 10000), None);
    }
}
