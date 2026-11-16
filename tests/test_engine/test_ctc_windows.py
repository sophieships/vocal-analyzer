"""Where a long take is cut into windows; a 1 s limit and a 20 ms grid keep the sums by hand."""

from vocal_analyzer.engine.ctc_windows import Window, WindowPlan, plan_windows


def _plan(duration_s: float, words: list[tuple[float, float]], *, pad_s: float) -> WindowPlan:
    plan = plan_windows(duration_s, words, grid_s=0.02, limit_s=1.0, pause_s=0.2, pad_s=pad_s)
    rounded = tuple(
        Window(
            round(w.start_s, 4),
            round(w.end_s, 4),
            w.first_word,
            w.stop_word,
            w.lead_filler,
            w.trail_filler,
        )
        for w in plan.windows
    )
    return WindowPlan(rounded, plan.too_long)


def test_a_take_within_the_limit_is_one_window_over_all_of_it() -> None:
    assert _plan(0.9, [(0.1, 0.3), (0.5, 0.7)], pad_s=0.1) == WindowPlan((Window(0.0, 0.9, 0, 2),))


def test_the_window_ends_in_the_longest_pause_of_its_later_half() -> None:
    # The 0.40 s pause after the first word lies in the first half of the window, so the cut
    # takes the 0.25 s pause between 0.80 and 1.05: it reads 0.10 s of it on each side (to
    # 0.90, and from 0.95, floored to the grid at 0.94). The last window stops 0.1 s after the
    # last word, so the rest of the take is not read.
    words = [(0.10, 0.20), (0.60, 0.70), (0.75, 0.80), (1.05, 1.20), (1.30, 1.50)]
    assert _plan(2.5, words, pad_s=0.1) == WindowPlan(
        (Window(0.0, 0.90, 0, 3), Window(0.94, 1.60, 3, 5))
    )


def test_without_a_pause_the_cut_is_padded_with_a_filler_on_both_sides() -> None:
    # Words meet with no gap. The first window starts 0.05 s before the first word, at 0.04,
    # so it may end at 1.04; the latest boundary whose padded edge fits is 0.90 (0.90 + 0.05).
    # The next window starts 0.05 s before that boundary, at 0.85 floored to 0.84.
    words = [
        (0.10, 0.30),
        (0.30, 0.50),
        (0.50, 0.70),
        (0.70, 0.90),
        (0.90, 1.10),
        (1.10, 1.30),
        (1.30, 1.50),
    ]
    assert _plan(1.6, words, pad_s=0.05) == WindowPlan(
        (
            Window(0.04, 0.95, 0, 4, trail_filler=True),
            Window(0.84, 1.6, 4, 7, lead_filler=True),
        )
    )


def test_a_word_longer_than_the_window_is_left_out_and_named() -> None:
    # The first window can only cut after the first word (0.325 + 0.05). The window after it
    # starts at 0.325 - 0.05, floored to 0.26, and the 1.25 s second word leaves no cut within
    # 1 s of that, so the second word is skipped and the next window starts at its padded
    # boundary, 1.625 - 0.05 floored to 1.56.
    words = [(0.10, 0.30), (0.35, 1.60), (1.65, 1.90)]
    assert _plan(2.0, words, pad_s=0.05) == WindowPlan(
        (
            Window(0.04, 0.375, 0, 1, trail_filler=True),
            Window(1.56, 2.0, 2, 3, lead_filler=True),
        ),
        too_long=(1,),
    )


def test_a_stretch_without_words_is_not_read() -> None:
    # 4.7 s between the two words: each window reads 0.1 s of it.
    assert _plan(6.0, [(0.10, 0.30), (5.00, 5.20)], pad_s=0.1) == WindowPlan(
        (Window(0.0, 0.40, 0, 1), Window(4.9, 5.30, 1, 2))
    )
