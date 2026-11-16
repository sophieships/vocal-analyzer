from benchmarks.phone_aligner.long_take_report import summary, tenths_ms, vowels


def test_a_difference_of_exactly_20_ms_counts_as_within_20_ms() -> None:
    # 34.5625 - 34.5425 is 0.020000000000003126 in floating point.
    differences = [tenths_ms(34.5625, 34.5425), tenths_ms(1.0025, 1.0225), tenths_ms(5.0, 5.0205)]
    assert differences == [200, 200, 205]
    assert summary(differences) == {"median_ms": 20.0, "p90_ms": 20.4, "within_20ms": 0.6667}


def test_vowels_are_keyed_by_word_and_position_among_the_words_vowels() -> None:
    phones = [
        ["K", 0.1, 0.2, 0],
        ["AE1", 0.2, 0.3, 0],
        ["T", 0.3, 0.4, 0],
        ["AH0", 0.5, 0.6, 1],
        ["B", 0.6, 0.7, 1],
        ["IY1", 0.7, 0.8, 1],
    ]
    assert vowels(phones) == {(0, 0): (0.2, 0.3), (1, 0): (0.5, 0.6), (1, 1): (0.7, 0.8)}
