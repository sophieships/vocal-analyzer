"""Home's one-time goal question for someone whose feminine profile was
written for them as the old default (goal_profile_origin = legacy_default)."""

from __future__ import annotations

from tests.test_web.home_practice_harness import list_rows, scenario_dom


def test_home_asks_a_legacy_default_user_to_keep_feminine_or_choose(
    rendered_scenarios: dict[str, str],
) -> None:
    dom = scenario_dom(rendered_scenarios, "home_goal_legacy_default.json")
    assert dom.count('id="home-goal-notice"') == 1
    assert (
        "Your recordings are shown against the feminine reference, the old default. "
        "Keep it or choose a goal."
    ) in dom
    assert "Keep the feminine reference" in dom
    assert 'href="#settings"' in dom


def test_home_does_not_ask_someone_who_chose_a_goal(rendered_scenarios: dict[str, str]) -> None:
    dom = scenario_dom(rendered_scenarios, "home_empty.json")
    assert "home-goal-notice" not in dom


def test_keeping_the_feminine_reference_removes_the_question(
    rendered_scenarios: dict[str, str],
) -> None:
    dom = scenario_dom(rendered_scenarios, "home_goal_legacy_default_keep.json")
    assert "home-goal-notice" not in dom
    assert [name for _, name, _ in list_rows(dom)] == ["take"]


def test_a_failed_keep_leaves_the_question_and_says_why(
    rendered_scenarios: dict[str, str],
) -> None:
    dom = scenario_dom(rendered_scenarios, "home_goal_legacy_default_keep_failure.json")
    assert dom.count('id="home-goal-notice"') == 1
    assert "Couldn't save your goal: disk full" in dom
