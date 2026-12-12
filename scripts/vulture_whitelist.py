from sqlite3 import Connection

from onnxruntime import SessionOptions
from pydantic import BaseModel

from vocal_analyzer.engine.capture_conditions import CaptureComparison, compare_capture_conditions
from vocal_analyzer.engine.ctc_alignment import CtcWav2Vec2AlignmentBackend
from vocal_analyzer.engine.pitch import VoicedFrameInfo, extract_pitch
from vocal_analyzer.engine.resonance_scale_curve import CurveShape
from vocal_analyzer.exercises.segments import Segment
from vocal_analyzer.models.profiles import goal_profile_target_state
from vocal_analyzer.perception.features import FEATURE_METHOD_FIELDS
from vocal_analyzer.summaries.metric_registry import MetricCategory
from vocal_analyzer.summaries.presentation import present_report
from vocal_analyzer.web.realtime_sessions import RealtimeSession, RealtimeSessionStats

BaseModel.model_config  # Pydantic reads model configuration when building subclasses.
compare_capture_conditions  # Public API for comparing two stored recordings.
CaptureComparison.comparable  # Callers can check compatibility without parsing reason codes.
Connection.row_factory  # sqlite3 reads this setting when creating cursors.
CtcWav2Vec2AlignmentBackend  # benchmarks/phone_aligner/ctc.py constructs this backend.
CtcWav2Vec2AlignmentBackend.model_bytes  # benchmarks/phone_aligner/ctc.py reports the model size.
SessionOptions.intra_op_num_threads  # ONNX Runtime reads this option when creating the session.
VoicedFrameInfo.total_frames  # benchmarks/repeatability.py records the pitch frame count.
extract_pitch  # benchmarks/validation/hillenbrand_analysis.py extracts the pitch track.
CurveShape.competitor  # benchmarks/resonance_scale/checks_report.py converts the index to a scale.
Segment.instruction  # Segment.to_dict serializes it through asdict for the exercise library.
FEATURE_METHOD_FIELDS  # benchmarks/perception/pvqd_voice_quality.py reads the method stamps.
goal_profile_target_state  # scripts/migrate_exercise_callers.py targets this public function.
present_report  # Python reference for tests/test_web/test_browser_presentation.py.
# MetricCategory(value) decodes these names from the shared presenter.
MetricCategory.SECONDARY
MetricCategory.DETAIL
MetricCategory.WARNING
RealtimeSessionStats.received_samples  # WebSocket tests need the input count while analysis is blocked.
RealtimeSession.stats  # Discard tests need the final drop counts after the output queue is cleared.
