"""The depth, the competing minimum and the margin of a resonance scale cost curve."""

from vocal_analyzer.engine.resonance_scale_curve import CurveShape, curve_shape, local_minima


def test_local_minima_count_an_end_point_lower_than_its_one_neighbour():
    # Index 0 is under its neighbour 3, index 2 under 3 and 4, index 5 under 4; the run of
    # two 4s is no minimum.
    assert local_minima([1.0, 3.0, 2.0, 4.0, 4.0, 0.0]) == [0, 2, 5]


def test_a_run_of_equal_costs_under_both_sides_is_one_minimum_at_its_first_index():
    assert local_minima([5.0, 2.0, 2.0, 2.0, 6.0, 1.0, 7.0]) == [1, 5]
    assert local_minima([3.0, 3.0, 3.0]) == [0]


def test_a_curve_with_one_minimum_has_no_competitor_and_a_margin_of_one():
    assert curve_shape([5.0, 3.0, 1.0, 3.0, 5.0]) == CurveShape(
        margin=1.0, depth=4.0, competitor=None
    )


def test_a_second_minimum_seven_bins_away_is_no_competitor():
    curve = [10.0] * 49
    curve[10], curve[17] = 0.0, 1.0

    assert curve_shape(curve).margin == 1.0


def test_a_second_minimum_eight_bins_away_competes():
    curve = [10.0] * 49
    curve[10], curve[18] = 0.0, 1.0

    assert curve_shape(curve) == CurveShape(margin=0.1, depth=10.0, competitor=18)


def test_a_distant_run_of_costs_equal_to_the_best_has_a_margin_of_zero():
    curve = [10.0] * 49
    curve[10], curve[30], curve[31] = 0.0, 0.0, 0.0

    assert curve_shape(curve) == CurveShape(margin=0.0, depth=10.0, competitor=30)


def test_the_margin_keeps_its_full_precision():
    # 2.9996 of a depth of 10 is under 0.3; rounded to four places it is not.
    curve = [10.0] * 49
    curve[10], curve[30] = 0.0, 2.9996

    assert curve_shape(curve).margin < 0.3


def test_an_end_point_minimum_competes():
    curve = [10.0] * 49
    curve[0], curve[24] = 2.0, 0.0

    assert curve_shape(curve) == CurveShape(margin=0.2, depth=10.0, competitor=0)


def test_the_lowest_of_several_distant_minima_competes():
    curve = [10.0] * 49
    curve[5], curve[24], curve[40] = 6.0, 0.0, 3.0

    assert curve_shape(curve) == CurveShape(margin=0.3, depth=10.0, competitor=40)


def test_two_equal_minima_have_a_margin_of_zero_and_the_first_is_the_best():
    curve = [10.0] * 49
    curve[10], curve[30] = 0.0, 0.0

    assert curve_shape(curve) == CurveShape(margin=0.0, depth=10.0, competitor=30)
