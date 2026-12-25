//! Writes generated and extreme sound with the native build's answers, for `wasm.mjs` to
//! repeat in WebAssembly, where `usize` has 32 bits and a panic ends the instance.
//!
//! `NUMBER_FUZZ_CASES` names the directory: `data.bin` holds every array, little-endian, and
//! `cases.jsonl` one case per line, whose arrays are `[kind, byte offset, count]`. Numbers
//! are written as their bits, so nothing is lost on the way. From `rust/`:
//!
//! ```text
//! NUMBER_FUZZ_CASES=<directory> cargo test --release -p vocal-core --test number_fuzz \
//!     wasm_cases -- --ignored
//! node crates/vocal-core/tests/number_fuzz/wasm.mjs <directory>
//! ```

use std::path::Path;

use vocal_core::analyzer::StreamingAnalyzer;
use vocal_core::config::AnalyzerConfig;
use vocal_core::prob_pitch::{ProbPitchConfig, track_pitch_viterbi};
use vocal_core::prob_pitch_stream::{FixedLagPitchSmoother, frames_to_json};
use vocal_core::resampling::StreamingDecimator;
use vocal_core::resonance_scale_batch::{Estimate, measure as scale};
use vocal_core::saved::{formants::Score, measure, preprocess_saved_audio};
use vocal_core::session::accept_pcm_json;
use vocal_core::{burg, cpps, hnr, intensity, ltas, perturbation, sibilant_batch};

use crate::case_file::{Answer, Cases, joined, message, mp3s, or_nan, shapes};
use crate::signals::{narrow, random_cuts, split};

const RATES: [u32; 6] = [8_000, 8_001, 16_000, 44_100, 48_000, 191_999];

fn recordings(cases: &mut Cases, rate: u32) {
    let r = f64::from(rate);
    // A rate that shares no factor with the target needs one filter per output phase, so
    // the slowest rate repeats only the sounds that decide a branch.
    let few = ["empty", "a NaN", "f64::MAX square", "noise", "voice"];
    let all = shapes(rate, 0.21).into_iter();
    for (name, x) in all.filter(|(name, _)| rate < 100_000 || few.contains(name)) {
        let name = format!("{name} at {rate}");
        let pcm = cases.f64s(&x);
        let mut run = |op: &str, args: &[f64], f: &dyn Fn() -> Answer| {
            cases.case((op, &name), "", &[&pcm], args, &[], f);
        };
        run("cpps", &[r], &|| {
            Answer::F64(vec![or_nan(cpps::extract_cpps(x.clone(), rate))])
        });
        for floor in [75.0, 10.0, r / 4.0] {
            run("hnr", &[r, floor], &|| {
                Answer::F64(vec![or_nan(hnr::hnr_db(&x, rate, floor))])
            });
        }
        for floor in [75.0, 32.0, r / 2.1] {
            run("intensity", &[r, floor], &|| {
                let i = intensity::intensity(&x, rate, floor);
                let mut out = vec![or_nan(i.mean_db), i.first_time_s, i.step_s];
                out.extend(i.values_db);
                Answer::F64(out)
            });
        }
        run("ltas", &[r], &|| {
            let Some(l) = ltas::ltas(&x, rate) else {
                return Answer::Null;
            };
            let mut out = vec![
                or_nan(l.alpha_ratio_db),
                or_nan(l.hammarberg_index_db),
                or_nan(l.spectral_slope_db_per_oct),
            ];
            out.extend(l.band_power);
            Answer::F64(out)
        });
        for (floor, ceiling, hop, window) in
            [(50.0, 1_100.0, 0.01, 0.05), (75.0, 600.0, 0.03, 0.03)]
        {
            run("pitch", &[r, floor, ceiling, hop, window], &|| {
                let config = ProbPitchConfig {
                    pitch_floor_hz: floor,
                    pitch_ceiling_hz: ceiling,
                    hop_s: hop,
                    window_s: window,
                    ..Default::default()
                };
                track_pitch_viterbi(x.clone(), rate, &config).map_or(Answer::Error, |frames| {
                    let pair = |f: vocal_core::prob_pitch::ProbPitchFrame| {
                        [f.time_s, f.f0_hz.unwrap_or(0.0)]
                    };
                    Answer::F64(frames.into_iter().flat_map(pair).collect())
                })
            });
        }
        for (ceiling, count) in [(5_500_u32, 5_usize), (1_000, 1), (16_000, 3)] {
            run("burg", &[r, f64::from(ceiling), count as f64], &|| {
                let track = || {
                    let mut frames = Vec::new();
                    let mut plan = burg::Plan::new(x.len(), rate, ceiling, count)?;
                    while let Some(range) = plan.input() {
                        plan.append(&x[range], &mut frames)?;
                    }
                    Ok(frames.into_flattened())
                };
                track().map_or_else(message, Answer::F64)
            });
        }
        run("preprocess", &[r, 0.1], &|| {
            let clean = || {
                let mut plan = preprocess_saved_audio(x.len(), rate, true, 0.1)?;
                while let Some(range) = plan.input() {
                    plan.append(&x[range])?;
                }
                plan.finish()
            };
            clean().map_or_else(message, Answer::F64)
        });
        let times: Vec<f64> = (0..21).map(|i| 0.005 + f64::from(i) * 0.01).collect();
        let hz: Vec<f64> = times
            .iter()
            .map(|t| if *t < 0.15 { 180.0 } else { 0.0 })
            .collect();
        let (time, f0) = (cases.f64s(&times), cases.f64s(&hz));
        cases.case(("clip", &name), "clipping", &[&pcm], &[r], &[], || {
            measure("clipping", &x, &[], &[r]).map_or(Answer::Error, Answer::F64)
        });
        cases.case(
            ("levels", &name),
            "levels",
            &[&pcm, &time],
            &[r],
            &[],
            || measure("levels", &x, &times, &[r]).map_or(Answer::Error, Answer::F64),
        );
        cases.case(
            ("perturbation", &name),
            "",
            &[&pcm, &f0],
            &[r, 0.005, 0.01],
            &[],
            || {
                let p = perturbation::perturbation(&x, r, &hz, 0.005, 0.01);
                Answer::F64(vec![
                    or_nan(p.jitter_local_percent),
                    or_nan(p.shimmer_local_percent),
                ])
            },
        );
        cases.case(
            ("score", &name),
            "",
            &[&pcm, &time],
            &[r, 5_500.0, 5.0],
            &[],
            || {
                let score = || {
                    let mut plan = Score::new(x.len(), rate, 5_500, 5, times.clone())?;
                    while let Some(range) = plan.input() {
                        plan.append(&x[range])?;
                    }
                    plan.finish()
                };
                score().map_or_else(message, Answer::F64)
            },
        );
    }
}

/// The two measurements that need seconds of sound, on a few rates.
fn long_recordings(cases: &mut Cases, rate: u32) {
    let r = f64::from(rate);
    let mono = shapes(16_000, 3.5);
    let source = shapes(rate, 3.5);
    let times: Vec<f64> = (0..340).map(|i| 0.02 + f64::from(i) * 0.01).collect();
    let time = cases.f64s(&times);
    let f0 = cases.f64s(&[180.0; 340]);
    let none = cases.f64s(&[]);
    for ((name, x), (_, original)) in mono.iter().zip(&source) {
        let name = format!("{name} at {rate}");
        let (pcm, wide) = (cases.f64s(x), cases.f64s(original));
        cases.case(
            ("scale", &name),
            "",
            &[&wide, &time, &f0],
            &[r],
            &[],
            || match scale(original, rate, &times, &[180.0; 340]) {
                Ok(Estimate::Measured(fields)) => {
                    Answer::F64(fields.iter().map(|(_, v)| *v).collect())
                }
                Ok(Estimate::Withheld(reason)) => Answer::Text(reason.to_owned()),
                Err(error) => message(error),
            },
        );
        cases.case(
            ("sibilants", &name),
            "",
            &[&pcm, &none, &wide],
            &[r],
            &[],
            || {
                let bands = sibilant_batch::sibilant_batch(x, &[], original, r, &[]);
                let numbers = |b: sibilant_batch::Band| {
                    let (m, frames) = (b.moments, b.frame_count as f64);
                    let head = [m.center_of_gravity_hz, m.spread_hz, m.skewness, m.kurtosis];
                    let tail = [
                        b.peak_freq_hz,
                        frames,
                        m.segment_count as f64,
                        m.total_duration_s,
                    ];
                    [head, tail].concat()
                };
                let all = bands.map(|b| b.map_or_else(|| vec![f64::NAN; 8], numbers));
                Answer::F64(all.concat())
            },
        );
    }
}

fn streams(cases: &mut Cases, rate: u32) {
    for (name, x) in shapes(rate, 0.25) {
        let cuts = random_cuts(u64::from(rate), x.len(), rate as usize / 20);
        let name = format!("{name} at {rate}");
        let pcm = cases.f64s(&x);
        let args = [f64::from(rate), 16_000.0, 63.0];
        cases.case(("decimator", &name), "", &[&pcm], &args, &cuts, || {
            let mut decimator = StreamingDecimator::new(rate, 16_000, 63).unwrap();
            Answer::F32(
                split(&x, &cuts)
                    .flat_map(|c| decimator.process(c))
                    .collect(),
            )
        });
        cases.case(("smoother", &name), "", &[&pcm], &args[..1], &cuts, || {
            let config = ProbPitchConfig::default();
            let mut smoother = FixedLagPitchSmoother::new(rate, config, 10).unwrap();
            let mut said: Vec<_> = split(&x, &cuts)
                .map(|c| smoother.push_samples(c).and_then(|f| frames_to_json(&f)))
                .collect();
            said.push(frames_to_json(&smoother.flush()));
            joined(
                said.into_iter()
                    .map(|part| part.map_err(|e| e.0.to_owned())),
            )
        });
    }
}

fn live(cases: &mut Cases, rate: u32) {
    let config = format!(
        r#"{{"schema_version":"realtime-config-v1","sample_rate_hz":{rate},"enabled_metrics":["levels","pitch","rolling_pitch","sibilants","quality","resonance","resonance_scale"]}}"#
    );
    let hop = rate as usize / 50;
    for (name, x) in shapes(rate, 0.5) {
        let x = narrow(&x);
        let pcm = cases.f32s(&x);
        let bytes: Vec<u8> = x.iter().flat_map(|v| v.to_le_bytes()).collect();
        let hops: Vec<_> = x.chunks(hop).map(<[f32]>::len).collect();
        let odd = random_cuts(u64::from(rate) + 1, x.len(), 3 * hop);
        for (way, cuts) in [("hops", hops), ("one chunk", vec![x.len()]), ("cuts", odd)] {
            let mut at = 0;
            let mut text = config.clone();
            for cut in &cuts {
                let time = at as f64 / f64::from(rate);
                text += &format!("\n{{\"timestamp_s\":{time:?}}}");
                at += cut;
            }
            let sizes: Vec<_> = cuts.iter().map(|cut| cut * 4).collect();
            let name = format!("{name} at {rate}, {way}");
            cases.case(("live", &name), &text, &[&pcm], &[], &sizes, || {
                let mut session =
                    StreamingAnalyzer::new(AnalyzerConfig::from_json(&config).unwrap()).unwrap();
                joined(
                    split(&bytes, &sizes)
                        .zip(text.lines().skip(1))
                        .map(|(c, meta)| {
                            accept_pcm_json(&mut session, c, meta, &mut || 0.0).map_err(|e| e.0)
                        }),
                )
            });
        }
    }
}

#[test]
#[ignore = "writes the cases for wasm.mjs, and needs NUMBER_FUZZ_CASES"]
fn native_answers_are_written_for_webassembly_to_repeat() {
    let directory = std::env::var_os("NUMBER_FUZZ_CASES").expect("a directory for the cases");
    let mut cases = Cases::new(Path::new(&directory));
    for rate in RATES {
        recordings(&mut cases, rate);
        streams(&mut cases, rate);
        live(&mut cases, rate);
    }
    for rate in [16_000, 44_100] {
        long_recordings(&mut cases, rate);
    }
    mp3s(&mut cases);
    println!("{} cases", cases.count);
    assert!(cases.panics.is_empty(), "{:#?}", cases.panics);
}
