//! Pitch frames use the decoder mask. Formants get an independent inclusive time gate.
use super::*;

pub(super) fn assemble(d: &Json, samples: &[f64]) -> Result<Json> {
    let rate = finite("rate", d.get("rate"))?;
    let bin = (samples.len() / 4000).max(1);
    let waveform = samples
        .chunks_exact(bin)
        .map(|chunk| {
            let peak = if samples.len() <= 4000 {
                chunk[0]
            } else {
                chunk.iter().fold(0_f64, |p, x| p.max(x.abs()))
            };
            Float(round(peak, 6))
        })
        .collect();
    let mut pitch = vec![];
    let supplied = d.field("voiced");
    let mut voiced = vec![];
    for row in d.field("pitch").items() {
        let t = finite("time", row.items().first())?;
        let hz = finite("pitch", row.items().get(1))?;
        let value = if hz > 0. {
            if supplied == &Null {
                voiced.push(t);
            }
            Float(round(hz, 1))
        } else {
            Null
        };
        pitch.push(Array(vec![Float(round(t, 4)), value]));
    }
    if let Array(times) = supplied {
        voiced = times
            .iter()
            .map(|x| finite("voiced", Some(x)))
            .collect::<Result<_>>()?;
    }
    if !voiced.is_sorted() {
        return fail("Voiced times must be sorted");
    }
    let limit = d.number("tolerance").unwrap_or(0.02) + 1e-9;
    let mut tracks = vec![];
    for row in d.field("formants").items() {
        let t = finite("time", row.items().first())?;
        let i = voiced.partition_point(|x| *x < t);
        let near = voiced[i.saturating_sub(1)..(i + 1).min(voiced.len())]
            .iter()
            .any(|v| (v - t).abs() <= limit);
        let mut frame = vec![Float(round(t, 4))];
        for k in 1..=3 {
            let v = finite("pole", row.items().get(k)).ok().filter(|_| near);
            frame.push(v.map_or(Null, |x| Float(round(x, 1))));
        }
        tracks.push(Array(frame));
    }
    let first = d.value("first");
    let step = d.value("step");
    let intensity = d
        .field("intensity")
        .items()
        .iter()
        .enumerate()
        .filter_map(|(i, x)| {
            let db = finite("intensity", Some(x)).ok()?;
            Some(Array(vec![
                Float(round(first + i as f64 * step, 4)),
                Float(round(db, 1)),
            ]))
        })
        .collect();
    Ok(object([
        ("duration", d.field("duration").clone()),
        ("pitch_contour", Array(pitch)),
        ("formant_tracks", Array(tracks)),
        ("intensity_contour", Array(intensity)),
        ("waveform_samples", Array(waveform)),
        ("waveform_sample_rate", Float(rate / bin as f64)),
    ]))
}
