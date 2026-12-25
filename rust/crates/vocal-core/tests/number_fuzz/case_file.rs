//! The file format shared with `wasm.mjs`, and the sounds nobody expects.

use std::fs::File;
use std::io::{BufWriter, Write};
use std::panic::{AssertUnwindSafe, catch_unwind};
use std::path::Path;

use vocal_core::mp3;

use crate::signals::{Rng, clip, noise, offset, square, tone, voice};

/// What a call gave. A missing number is NaN and a missing result is `Null`.
pub enum Answer {
    F64(Vec<f64>),
    F32(Vec<f32>),
    Text(String),
    Null,
    Error,
}

pub type Slot = String;

pub struct Cases {
    data: BufWriter<File>,
    at: usize,
    lines: BufWriter<File>,
    pub count: usize,
    pub panics: Vec<String>,
}

impl Cases {
    pub fn new(directory: &Path) -> Self {
        std::fs::create_dir_all(directory).unwrap();
        let open = |name| BufWriter::new(File::create(directory.join(name)).unwrap());
        Self {
            data: open("data.bin"),
            at: 0,
            lines: open("cases.jsonl"),
            count: 0,
            panics: Vec::new(),
        }
    }

    pub fn put(&mut self, kind: &str, count: usize, bytes: &[u8]) -> Slot {
        // Eight-byte alignment lets the reader view the arrays in place.
        let padded = bytes.len().next_multiple_of(8);
        self.data.write_all(bytes).unwrap();
        self.data
            .write_all(&[0; 8][..padded - bytes.len()])
            .unwrap();
        let slot = format!(r#"["{kind}",{},{count}]"#, self.at);
        self.at += padded;
        slot
    }

    pub fn f64s(&mut self, x: &[f64]) -> Slot {
        let bytes: Vec<u8> = x.iter().flat_map(|v| v.to_le_bytes()).collect();
        self.put("f64", x.len(), &bytes)
    }

    pub fn f32s(&mut self, x: &[f32]) -> Slot {
        let bytes: Vec<u8> = x.iter().flat_map(|v| v.to_le_bytes()).collect();
        self.put("f32", x.len(), &bytes)
    }

    /// `text` is a string argument, `args` the scalars and `cuts` the chunk lengths.
    pub fn case(
        &mut self,
        (op, name): (&str, &str),
        text: &str,
        inputs: &[&Slot],
        args: &[f64],
        cuts: &[usize],
        run: impl FnOnce() -> Answer,
    ) {
        let want = match catch_unwind(AssertUnwindSafe(run)) {
            Ok(Answer::F64(x)) => self.f64s(&x),
            Ok(Answer::F32(x)) => self.f32s(&x),
            Ok(Answer::Text(text)) => self.put("text", text.len(), text.as_bytes()),
            Ok(Answer::Null) => self.put("null", 0, &[]),
            Ok(Answer::Error) => self.put("error", 0, &[]),
            Err(_) => {
                self.panics.push(format!("{op} {name} {args:?}"));
                self.put("panic", 0, &[])
            }
        };
        let inputs: Vec<&str> = inputs.iter().map(|slot| slot.as_str()).collect();
        let args: Vec<_> = args
            .iter()
            .map(|a| format!(r#""{:016x}""#, a.to_bits()))
            .collect();
        writeln!(
            self.lines,
            r#"{{"op":"{op}","name":"{name}","text":{text:?},"inputs":[{}],"args":[{}],"cuts":{cuts:?},"want":{want}}}"#,
            inputs.join(","),
            args.join(","),
        )
        .unwrap();
        self.count += 1;
    }
}

/// Every kind of sound nobody expects, at one rate.
pub fn shapes(rate: u32, seconds: f64) -> Vec<(&'static str, Vec<f64>)> {
    let speech = voice(180.0, 0.7, seconds, rate);
    let with = |value: f64| {
        let mut x = speech.clone();
        let middle = x.len() / 2;
        x[middle] = value;
        x
    };
    let half = f64::from(rate) / 2.0;
    let mut late_step = vec![0.0; speech.len()];
    late_step[speech.len() - 1] = 1.0;
    vec![
        ("empty", Vec::new()),
        ("one sample", vec![0.5]),
        ("two samples", vec![0.5, -0.5]),
        ("silence", vec![0.0; speech.len()]),
        ("negative zero", vec![-0.0; speech.len()]),
        ("last sample only", late_step),
        ("a NaN", with(f64::NAN)),
        ("an infinity", with(f64::INFINITY)),
        ("one f64::MAX", with(f64::MAX)),
        ("f64::MAX square", square(150.0, f64::MAX, seconds, rate)),
        (
            "f32::MAX tone",
            tone(150.0, f64::from(f32::MAX), seconds, rate),
        ),
        ("1e160 voice", voice(120.0, 1e160, seconds, rate)),
        ("subnormal f64", square(150.0, 5e-324, seconds, rate)),
        ("1e-160 voice", voice(120.0, 1e-160, seconds, rate)),
        ("subnormal f32", tone(150.0, 1e-42, seconds, rate)),
        ("constant", vec![0.5; speech.len()]),
        ("offset voice", offset(&speech, 0.9)),
        ("huge offset", offset(&speech, 1e9)),
        ("square", square(200.0, 1.0, seconds, rate)),
        ("clipped voice", clip(&speech, 40.0)),
        ("noise", noise(u64::from(rate), 0.8, seconds, rate)),
        ("50 Hz", tone(50.0, 0.5, seconds, rate)),
        ("75 Hz", tone(75.0, 0.5, seconds, rate)),
        ("800 Hz", tone(800.0, 0.5, seconds, rate)),
        ("near Nyquist", tone(half - 1.0, 0.5, seconds, rate)),
        ("voice", speech),
    ]
}

/// Valid frame headers in front of noise, which decodes to loud garbage, some with quiet
/// noise that keeps more of the frame meaningful, and some cut short.
fn compressed() -> Vec<Vec<u8>> {
    let mut rng = Rng::new(3);
    let frames = [
        ([0xFF, 0xFB, 0x90, 0x00], 417),
        ([0xFF, 0xFB, 0x90, 0xC0], 417),
        ([0xFF, 0xF3, 0x40, 0x40], 208),
        ([0xFF, 0xFD, 0x80, 0x00], 417),
        ([0xFF, 0xFF, 0x40, 0x00], 136),
        ([0xFF, 0xFB, 0x00, 0x00], 300),
        ([0x49, 0x44, 0x33, 0x04], 50),
    ];
    let mut streams = Vec::new();
    for (index, (header, size)) in frames.iter().cycle().take(210).enumerate() {
        let mask = if index < 105 { 255 } else { 17 };
        let mut bytes = Vec::new();
        for _ in 0..rng.below(1, 12) {
            bytes.extend(header);
            bytes.extend((4..*size).map(|_| rng.next() as u8 & mask));
        }
        bytes.truncate(bytes.len() - rng.below(0, 5));
        streams.push(bytes);
    }
    streams
}

pub fn joined(parts: impl Iterator<Item = Result<String, String>>) -> Answer {
    let lines: Vec<_> = parts
        .map(|part| part.unwrap_or_else(|error| format!("error: {error}")))
        .collect();
    Answer::Text(lines.join("\n"))
}

pub fn or_nan(value: Option<f64>) -> f64 {
    value.unwrap_or(f64::NAN)
}

pub fn message(error: vocal_core::InvalidArgument) -> Answer {
    Answer::Text(error.0.to_owned())
}

pub fn split<'a, T>(x: &'a [T], cuts: &[usize]) -> impl Iterator<Item = &'a [T]> {
    let mut rest = x;
    cuts.iter().map(move |cut| {
        let (chunk, tail) = rest.split_at(*cut);
        rest = tail;
        chunk
    })
}

pub fn mp3s(cases: &mut Cases) {
    for (index, bytes) in compressed().iter().enumerate() {
        let slot = cases.put("u8", bytes.len(), bytes);
        let name = format!("stream {index}");
        cases.case(("mp3", &name), "", &[&slot], &[], &[], || {
            mp3::decode(bytes, 1 << 28).map_or(Answer::Null, |(mut samples, rate)| {
                samples.push(rate as f32);
                Answer::F32(samples)
            })
        });
    }
}
