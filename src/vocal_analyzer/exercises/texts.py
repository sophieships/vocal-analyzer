"""Supplied text for the built-in reading and stair exercises."""

from typing import Final

from vocal_analyzer.exercises.segments import Segment, SegmentSequence

# The standard passage in the recording guide, with one sentence per segment.
STANDARD_PASSAGE: Final = SegmentSequence(
    id="standard-passage",
    title="Standard passage",
    start="first",
    end="wrap",
    segments=(
        Segment("market", "On Saturday morning I walked to the market by the river."),
        Segment("shore", "The air was cool and fresh, and boats were tied up near the shore."),
        Segment("honey", "I bought some bread, a bag of green apples and a small pot of honey."),
        Segment(
            "bench", "Then I sat down on a bench in the sunshine and watched the shoppers pass."
        ),
        Segment("next-week", "Should we go back next week?"),
        Segment("easy-start", "I think so; it was an easy, pleasant start to the day."),
    ),
)

STAIR_PHRASES: Final = SegmentSequence(
    id="stair-phrases",
    title="Five-syllable phrases",
    start="first",
    end="wrap",
    segments=(
        Segment("call", syllables=("Call", "me", "when", "you're", "home"), advance="loop"),
        Segment("noon", syllables=("I'll", "see", "you", "at", "noon"), advance="loop"),
        Segment("lemon", syllables=("Ma", "ny", "lem", "on", "trees"), advance="loop"),
        Segment("walk", syllables=("We", "can", "walk", "a", "while"), advance="loop"),
        Segment("rain", syllables=("Rain", "on", "the", "win", "dow"), advance="loop"),
    ),
)
