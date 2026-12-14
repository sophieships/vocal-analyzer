//! Native-only controlled changes for benchmarks.contrast_replay. One identical
//! pitch stream feeds all variants. The baseline is checked against the full replay.
use std::io::{self, Read};
use vocal_core::analyzer::StreamingAnalyzer;
use vocal_core::config::AnalyzerConfig;
use vocal_core::json::{Json, object};
use vocal_core::resonance_snapshot::SnapshotAblation;
use vocal_core::resonance_snapshot::calibration::CalibrationError;
use vocal_core::resonance_snapshot_stream::StreamingSnapshotSession;

const RATE: u32 = 48_000;
const HOP: usize = 960;

fn main() {
    let mut args = std::env::args().skip(1);
    let config = AnalyzerConfig::from_json(&args.next().unwrap()).unwrap();
    let glide_len: usize = args.next().unwrap().parse().unwrap();
    let mut bytes = Vec::new();
    io::stdin().read_to_end(&mut bytes).unwrap();
    let (words, extra) = bytes.as_chunks::<4>();
    assert!(extra.is_empty());
    let pcm: Vec<_> = words.iter().map(|&w| f32::from_le_bytes(w)).collect();
    let (blocks, extra) = pcm.as_chunks::<HOP>();
    assert!(extra.is_empty());
    let (glide, trial) = blocks.split_at(glide_len);

    let variants = [
        ("baseline", false, false, false),
        ("pitch", true, false, false),
        ("support", false, true, false),
        ("tilt", false, false, true),
        ("combined", true, true, true),
    ];
    let mut sessions = variants.map(|(name, shared, common_support, weighted_tilt)| {
        let mut session = StreamingSnapshotSession::new(RATE).unwrap();
        session.start_calibration();
        let options = SnapshotAblation {
            common_support,
            weighted_tilt,
        };
        (name, session, shared, options, Vec::new())
    });
    let mut frames = Vec::new();
    for (calibrating, samples) in [(true, glide), (false, trial)] {
        let mut live = StreamingAnalyzer::new(config.clone()).unwrap();
        for (i, block) in samples.iter().enumerate() {
            let time = (i * HOP) as f64 / f64::from(RATE);
            let packets = live.accept_samples(block, RATE, time, &mut || 0.0).unwrap();
            assert_eq!(packets.len(), 1);
            let frame = &packets[0].frame;
            let f0 = frame
                .f0_hz
                .filter(|_| frame.voiced && !frame.reasons.contains(&"pitch_ambiguous"));
            if !calibrating {
                frames.push(frame.to_wire());
            }
            for (_, session, shared, options, results) in &mut sessions {
                if !calibrating && !session.has_snapshot() {
                    continue;
                }
                let pitch = shared.then_some((frame.timestamp_s, f0));
                let (value, gap) = session.accept_replay(block, pitch, *options).unwrap();
                if !calibrating {
                    let reading = value.get("match").unwrap().clone();
                    results.push(Json::Array(vec![
                        reading,
                        gap.map_or(Json::Null, Json::Float),
                    ]));
                }
            }
        }
        if calibrating {
            for (_, session, ..) in &mut sessions {
                if let Err(reason) = session.finish_calibration() {
                    assert_eq!(reason, CalibrationError::InsufficientVoicedFrames);
                }
            }
        }
    }
    let trials = Json::Object(
        sessions
            .into_iter()
            .map(|(name, _, shared, _, results)| {
                (
                    name.to_owned(),
                    object([
                        ("shared", Json::Bool(shared)),
                        ("results", Json::Array(results)),
                    ]),
                )
            })
            .collect(),
    );
    let report = object([("frames", Json::Array(frames)), ("trials", trials)]);
    println!("{}", report.dump(false).unwrap());
}
