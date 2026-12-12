//! Supplied text for the built-in Practice exercises.

use crate::segments::{Segment, SegmentSequence};

fn segment(id: &str) -> Segment {
    Segment {
        id: id.into(),
        text: None,
        title: None,
        instruction: None,
        syllables: vec![],
        feedback: "default",
        shows_supplied_text: false,
        advance: "manual",
    }
}

fn sequence(id: &str, title: &str, segments: Vec<Segment>) -> SegmentSequence {
    SegmentSequence {
        id: id.into(),
        title: title.into(),
        segments,
        end: "wrap",
        start: "first",
        description: String::new(),
        group: None,
        supplied_group: None,
    }
}

pub fn darker_brighter() -> SegmentSequence {
    let parts = [
        ("darker", "A · Darker", "Hold a darker 'ah'."),
        (
            "brighter",
            "B · Brighter",
            "Try a brighter 'ah' on the same note.",
        ),
    ];
    let segments = parts
        .into_iter()
        .map(|(id, title, instruction)| Segment {
            title: Some(title.into()),
            instruction: Some(instruction.into()),
            ..segment(id)
        })
        .collect();
    SegmentSequence {
        end: "stop",
        ..sequence("darker-brighter", "Same note", segments)
    }
}

pub fn standard_passage() -> SegmentSequence {
    let lines = [
        (
            "market",
            "On Saturday morning I walked to the market by the river.",
        ),
        (
            "shore",
            "The air was cool and fresh, and boats were tied up near the shore.",
        ),
        (
            "honey",
            "I bought some bread, a bag of green apples and a small pot of honey.",
        ),
        (
            "bench",
            "Then I sat down on a bench in the sunshine and watched the shoppers pass.",
        ),
        ("next-week", "Should we go back next week?"),
        (
            "easy-start",
            "I think so; it was an easy, pleasant start to the day.",
        ),
    ];
    sequence(
        "standard-passage",
        "Standard passage",
        lines
            .into_iter()
            .map(|(id, text)| Segment {
                text: Some(text.into()),
                ..segment(id)
            })
            .collect(),
    )
}

pub fn stair_phrases() -> SegmentSequence {
    let phrases = [
        ("call", ["Call", "me", "when", "you're", "home"]),
        ("noon", ["I'll", "see", "you", "at", "noon"]),
        ("lemon", ["Ma", "ny", "lem", "on", "trees"]),
        ("walk", ["We", "can", "walk", "a", "while"]),
        ("rain", ["Rain", "on", "the", "win", "dow"]),
    ];
    sequence(
        "stair-phrases",
        "Five-syllable phrases",
        phrases
            .into_iter()
            .map(|(id, words)| Segment {
                syllables: words.map(String::from).into(),
                advance: "loop",
                ..segment(id)
            })
            .collect(),
    )
}

// General American English. In the ah chains an r after the vowel would lower F3.
pub fn vowel_chains() -> Vec<SegmentSequence> {
    let vowels = [
        (
            "ee",
            "as in see",
            [
                [
                    "see",
                    "see three",
                    "see three trees",
                    "we see three green trees",
                    "we see three green trees each evening",
                ],
                [
                    "keep",
                    "keep sweet",
                    "keep sweet peas",
                    "Jean keeps sweet peas",
                    "Jean keeps sweet peas each week",
                ],
            ],
        ),
        (
            "eh",
            "as in bed",
            [
                [
                    "bed",
                    "red bed",
                    "ten red beds",
                    "Ben sent ten red beds",
                    "Ben sent ten red beds, then left",
                ],
                [
                    "fed",
                    "fed Jen",
                    "fed Jen eggs",
                    "Fred fed Jen eggs",
                    "Fred fed Jen eggs, then fresh bread",
                ],
            ],
        ),
        (
            "ay",
            "as in day",
            [
                [
                    "rain",
                    "gray rain",
                    "gray rain came",
                    "gray rain came today",
                    "gray rain came late today, they say",
                ],
                [
                    "name",
                    "same name",
                    "same name today",
                    "Jane gave the same name today",
                    "Jane gave the same name eight days straight",
                ],
            ],
        ),
        (
            "ah",
            "as in father, in General American English; no r follows the vowel, because r moves the reading",
            [
                [
                    "hot",
                    "hot pot",
                    "Tom's hot pot",
                    "Tom got a hot pot",
                    "Tom got a hot pot on top",
                ],
                [
                    "spa",
                    "calm spa",
                    "Mom's calm spa",
                    "Bob got a calm spa job",
                    "Bob got a calm spa job like Mom's",
                ],
            ],
        ),
        (
            "oh",
            "as in go",
            [
                [
                    "go",
                    "go home",
                    "go home slowly",
                    "Joe goes home slowly",
                    "Joe goes home slowly over snow",
                ],
                [
                    "boat",
                    "old boat",
                    "old gold boat",
                    "Rose rows an old gold boat",
                    "Rose rows an old gold boat alone",
                ],
            ],
        ),
        (
            "oo",
            "as in too",
            [
                [
                    "moon",
                    "blue moon",
                    "two blue moons",
                    "Sue drew two blue moons",
                    "Sue drew two blue moons in June",
                ],
                [
                    "soup",
                    "cool soup",
                    "cool soup at noon",
                    "Lou's cool soup at noon",
                    "Lou spoons cool soup at noon, too",
                ],
            ],
        ),
    ];
    let mut sequences = Vec::new();
    for (vowel, description, chains) in vowels {
        for (index, steps) in chains.into_iter().enumerate() {
            let name = format!("{vowel}-{}", index + 1);
            let segments = steps
                .into_iter()
                .enumerate()
                .map(|(step, text)| Segment {
                    text: Some(text.into()),
                    instruction: Some("Chant it on one note first, then say it naturally.".into()),
                    ..segment(&format!("{name}-{}", step + 1))
                })
                .collect();
            sequences.push(SegmentSequence {
                description: description.into(),
                group: Some(format!("chain-{vowel}")),
                end: "stop",
                ..sequence(&format!("chain-{name}"), vowel, segments)
            });
        }
    }
    sequences
}
