"""Exercise definitions from one synthetic pitch summary."""

from types import SimpleNamespace

from vocal_analyzer.exercises.library import exercise_library
from vocal_analyzer.exercises.models import ExerciseDefinition
from vocal_analyzer.models.profiles import FEMININE_REFERENCE, VoiceGoalProfile


def exercises_by_id(
    low: float = 150.0,
    anchor: float = 180.0,
    high: float = 220.0,
    goal: VoiceGoalProfile = FEMININE_REFERENCE,
) -> dict[str, ExerciseDefinition]:
    result = SimpleNamespace(pitch=SimpleNamespace(min=low, median=anchor, max=high))
    library = exercise_library([result], goal)
    return {item["id"]: ExerciseDefinition.from_dict(item) for item in library["items"]}
