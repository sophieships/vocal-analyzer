from pathlib import Path

from scripts.check_exercise_migration import ROOT, SITES, check, source_files
from scripts.migrate_exercise_callers import rewrite


def test_current_tree_matches_the_migration_allowlist() -> None:
    assert check(ROOT, source_files(ROOT)) == 0


def test_migration_check_rejects_a_new_import_in_an_existing_caller(tmp_path, capsys) -> None:
    caller = Path("caller.py")
    for file in SITES:
        (tmp_path / file).parent.mkdir(exist_ok=True)
        (tmp_path / file).write_text("")
    (tmp_path / SITES[0]).write_text(
        "caller.py\tfrom vocal_analyzer.models.profiles import get_profile\n"
    )
    (tmp_path / caller).write_text(
        "from vocal_analyzer.models.profiles import get_profile\n"
        "from vocal_analyzer.models.profiles import validate_profile_key as validate\n"
    )

    assert check(tmp_path, [caller]) == 1
    assert capsys.readouterr().out == (
        "caller.py:2: Use the shared Rust goal-profile and exercise-list migration path: "
        "from vocal_analyzer.models.profiles import validate_profile_key as validate\n"
    )


def test_migration_check_rejects_a_new_call_through_an_existing_import(tmp_path, capsys) -> None:
    caller = Path("caller.py")
    for file in SITES:
        (tmp_path / file).parent.mkdir(exist_ok=True)
        (tmp_path / file).write_text("")
    (tmp_path / SITES[0]).write_text(
        "caller.py\tfrom vocal_analyzer.models.profiles import get_profile\n"
        "caller.py\tget_profile('feminine_reference')\n"
    )
    (tmp_path / caller).write_text(
        "from vocal_analyzer.models.profiles import get_profile\n"
        'first = get_profile("feminine_reference")\n'
        'second = get_profile("masculine_reference")\n'
    )

    assert check(tmp_path, [caller]) == 1
    assert capsys.readouterr().out == (
        "caller.py:3: Use the shared Rust goal-profile and exercise-list migration path: "
        "get_profile('masculine_reference')\n"
    )


def test_codemod_rewrites_installed_goal_profile_calls_and_keeps_other_code() -> None:
    source = """from vocal_analyzer.models.profiles import (
    BUILTIN_PROFILES,
    BandOverride,
    get_profile as load_profile,
    resolve_effective_profile,
    validate_profile_key,
)

# Keep the label and the Python override model.
label = "get_profile"
def classify(key, value):
    key = validate_profile_key(key)
    profile = resolve_effective_profile(load_profile(key), {"pitch": BandOverride(low=160)})
    return label, tuple(BUILTIN_PROFILES), profile.target_state(
        "pitch", value
    )
"""
    expected = """from vocal_analyzer.models.profiles import goal_profile_target_state
from vocal_analyzer.models.profiles import (
    builtin_goal_profiles,
    profile_for as load_profile,
    resolve_goal_profile,
    validate_goal_profile_key,
)
from vocal_analyzer.models.profiles import BandOverride

# Keep the label and the Python override model.
label = "get_profile"
def classify(key, value):
    key = validate_goal_profile_key(key)
    profile = resolve_goal_profile(load_profile(key), {"pitch": BandOverride(low=160)})
    return label, tuple(builtin_goal_profiles()), goal_profile_target_state(
        profile, "pitch", value
    )
"""

    assert rewrite(source) == expected


def test_codemod_rewrites_exercise_target_calls() -> None:
    source = """from vocal_analyzer.exercises.targets import derive_exercise_target_profile
profile = derive_exercise_target_profile(results, saved_pitch_anchor_hz=185)
"""
    expected = """from vocal_analyzer.exercises.targets import exercise_target_profile
profile = exercise_target_profile(results, saved_pitch_anchor_hz=185)
"""
    assert rewrite(source) == expected
