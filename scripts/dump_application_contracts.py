"""Export browser boundary schemas from canonical Python models and wire envelopes."""

from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path
from typing import get_type_hints

from pydantic import TypeAdapter, create_model

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts.worker_contracts import worker_definitions
from vocal_analyzer.engine.analyzer import (
    VALID_SIBILANT_ANALYSIS_METHODS,
    VALID_SPEAKER_SIMILARITY_METHODS,
)
from vocal_analyzer.engine.transcription import SUPPORTED_BACKENDS, SUPPORTED_MODELS
from vocal_analyzer.models.profiles import builtin_goal_profiles
from vocal_analyzer.models.results import AnalysisResult, FormantResult
from vocal_analyzer.models.session import CAPTURE_FIELDS, SESSION_HEADLINE_KEYS
from vocal_analyzer.models.timeline import AlignmentData, TimelineData
from vocal_analyzer.models.transcription import TranscriptResult
from vocal_analyzer.realtime.models import RealtimeConfig, RealtimePacket
from vocal_analyzer.summaries.metric_registry import MetricDisplay
from vocal_analyzer.summaries.passage_vowels import ReadingVowels, VowelBaseline
from vocal_analyzer.summaries.timeline_resonance import F1F3Resonance
from vocal_analyzer.web.dto.analysis_settings import AnalysisSettings
from vocal_analyzer.web.dto.config import AppConfigView, ConfigUpdate
from vocal_analyzer.web.dto.exercises import ExerciseLibraryView
from vocal_analyzer.web.dto.jobs import ActiveJobList
from vocal_analyzer.web.dto.practice import (
    PracticeRecordCreate,
    PracticeRecordList,
    PracticeRecordView,
)
from vocal_analyzer.web.dto.preferences import PreferencesPatch
from vocal_analyzer.web.dto.profile import ProfilesView
from vocal_analyzer.web.dto.reference import ReferenceList, ReferenceView
from vocal_analyzer.web.dto.similarity_trajectory import SimilarityTrajectoryView
from vocal_analyzer.web.dto.take_context import RecordId, TakeContextView
from vocal_analyzer.web.layout_types import DISPLAY_SURFACES, LAYOUT_SURFACES
from vocal_analyzer.web.preferences import (
    CHANT_LEVEL_MAX,
    CHANT_LEVEL_MIN,
    SCHEMA_VERSION,
    Preferences,
)
from vocal_analyzer.web.transcript_api import TranscriptEdit
from vocal_analyzer.web.ui_catalog import SurfaceCatalog


def build_schema() -> dict:
    definitions: dict = {}

    def model(name: str, cls: object) -> dict:
        schema = TypeAdapter(cls).json_schema()
        definitions.update(schema.pop("$defs", {}))
        definitions[name] = schema
        return {"$ref": "#/$defs/" + name}

    def obj(properties: dict, required: list[str] | None = None) -> dict:
        return {
            "type": "object",
            "properties": properties,
            "required": list(properties) if required is None else required,
        }

    def array(items: dict) -> dict:
        return {"type": "array", "items": items}

    def nullable(item: dict) -> dict:
        return {"anyOf": [item, {"type": "null"}]}

    string = {"type": "string"}
    number = {"type": "number"}
    boolean = {"type": "boolean"}
    json_object = {"type": "object", "additionalProperties": True}
    # The only in-process AnalysisResult field is intentionally absent from to_dict.
    hints = get_type_hints(AnalysisResult)
    fields = {
        field.name: (
            hints[field.name],
            ...
            if field.default is dataclasses.MISSING and field.default_factory is dataclasses.MISSING
            else None,
        )
        for field in dataclasses.fields(AnalysisResult)
        if field.name != "voiced_times"
    }
    analysis = model("AnalysisResult", create_model("AnalysisResultWire", **fields))
    for name in (
        "f1_median",
        "f2_median",
        "f3_median",
        "f4_median",
        "formant_ceiling_hz",
        "formant_dispersion_hz",
        "vtl_cm",
        "available_modes",
    ):
        member = getattr(FormantResult, name)
        definitions["FormantResult"]["properties"][name] = TypeAdapter(
            get_type_hints(member.fget)["return"]
        ).json_schema()
    definitions["FormantResult"]["properties"]["num_voiced_frames"] = definitions[
        "WholeRecordingFormantAnalysis"
    ]["properties"]["num_voiced_frames"]
    settings = model("AnalysisSettings", AnalysisSettings)
    for key, values in {
        "model": SUPPORTED_MODELS,
        "backend": SUPPORTED_BACKENDS,
        "sibilant_method": VALID_SIBILANT_ANALYSIS_METHODS,
        "speaker_similarity_method": VALID_SPEAKER_SIMILARITY_METHODS,
        "goal_profile": builtin_goal_profiles(),
    }.items():
        definitions["AnalysisSettings"]["properties"][key] = {
            "anyOf": [{"enum": list(values)}, {"type": "null"}]
        }
    model("ConfigUpdate", ConfigUpdate)
    model("AppConfig", AppConfigView)
    definitions["AppConfig"]["properties"]["analysis_settings"] = settings
    model("Profiles", ProfilesView)
    model("ExerciseLibrary", ExerciseLibraryView)
    model("RecordId", RecordId)
    model("TakeContext", TakeContextView)
    model("PracticeRecordCreate", PracticeRecordCreate)
    model("PracticeRecord", PracticeRecordView)
    model("PracticeRecordList", PracticeRecordList)
    model("ReferenceList", ReferenceList)
    model("Reference", ReferenceView)
    model("SimilarityTrajectory", SimilarityTrajectoryView)
    definitions["Targets"] = obj(
        {
            "targets": {
                "type": "object",
                "additionalProperties": nullable(obj({"low": number, "high": number})),
            },
            "target_directions": {"type": "object", "additionalProperties": string},
            "near_margins": {"type": "object", "additionalProperties": number},
        }
    )
    definitions["AuthStatus"] = obj({"required": boolean})
    definitions["AuthCheck"] = obj({"ok": boolean})
    definitions["DocsLinks"] = {"type": "object", "additionalProperties": string}
    definitions["EvidenceCatalog"] = obj(
        {
            "schema_version": string,
            "validation_boundary": string,
            "tiers": json_object,
            "metrics": {"anyOf": [json_object, array(json_object)]},
        },
        ["schema_version"],
    )
    definitions["BenchmarkPayload"] = {"anyOf": [json_object, array(json_object)]}
    model("Preferences", Preferences)
    definitions["Preferences"]["properties"]["schema_version"] = {"const": SCHEMA_VERSION}
    definitions["Preferences"]["required"] = ["schema_version"]
    for section, surfaces in (("layout", LAYOUT_SURFACES), ("surface_display", DISPLAY_SURFACES)):
        definitions["Preferences"]["properties"][section]["propertyNames"] = {
            "enum": list(surfaces)
        }
    definitions["SurfaceDisplayPrefs"]["properties"]["chant_level"] |= {
        "minimum": CHANT_LEVEL_MIN,
        "maximum": CHANT_LEVEL_MAX,
    }
    model("PreferencesPatch", PreferencesPatch)
    for name in ("Preferences", "PreferencesPatch"):
        references = definitions[name]["properties"]["reference_recordings"]
        for option in references.get("anyOf", [references]):
            if option["type"] == "object":
                option["propertyNames"] = {"enum": list(builtin_goal_profiles())}
    metric = model("MetricDisplay", MetricDisplay)
    definitions["HeadlineMethodVersions"] = {
        "type": "object",
        "propertyNames": {"enum": list(SESSION_HEADLINE_KEYS)},
        "additionalProperties": string,
    }
    sha256 = {"type": "string", "pattern": "^[0-9a-f]{64}$"}
    band = obj({"low": number, "high": number})
    definitions["ReportProvenance"] = obj(
        {
            "method_versions": {"type": "object", "additionalProperties": string},
            "analysis_settings": settings,
            "input_sha256": nullable(sha256),
            "stored_sha256": nullable(sha256),
            "runtime": {"anyOf": [
                obj({
                    "kind": {"const": "installed"},
                    "package_version": string,
                    "revision": nullable(string),
                    "revision_source": {"enum": ["build", "git", "none"]},
                }),
                obj({
                    "kind": {"const": "browser"},
                    "runtime_id": string,
                    "runtime_manifest_sha256": sha256,
                    "application_sha256": sha256,
                }),
            ]},
            "profile": obj({
                "key": string,
                "target_bands": {"type": "object", "additionalProperties": band},
                "target_directions": {"type": "object", "additionalProperties": string},
                "overrides": {"type": "object", "additionalProperties": obj({
                    "low": nullable(number), "high": nullable(number),
                })},
            }),
            "rerun_of": string,
            # Present only on a report analyzed with the person's edited transcript.
            "transcript_source": {"const": "edited"},
            "edited_word_count": {"type": "integer", "minimum": 0},
        },
        [
            "method_versions", "analysis_settings", "input_sha256",
            "stored_sha256", "runtime", "profile",
        ],
    )
    report = obj(
        {
            "analysis": analysis,
            "analysis_settings": settings,
            "provenance": {"$ref": "#/$defs/ReportProvenance"},
            "timeline": model("Timeline", TimelineData),
            "resonance_f1_f3": model("F1F3Resonance", F1F3Resonance),
            "reading_vowels": model("ReadingVowels", ReadingVowels),
            "vowel_baseline": model("VowelBaseline", VowelBaseline),
            "alignment": model("Alignment", AlignmentData),
            "metrics": array(metric),
            "metric_evidence": {
                "type": "object",
                "additionalProperties": {"$ref": "#/$defs/MetricEvidence"},
            },
            "evidence_status": json_object,
            "summary": string,
            "transcript": nullable(model("Transcript", TranscriptResult)),
            "transcript_status": nullable(json_object),
            "ranges": {"type": "object", "additionalProperties": obj({
                "metric_name": string, "unit": string,
                "masculine": obj({"low": number, "high": number}),
                "androgynous": obj({"low": number, "high": number}),
                "feminine": obj({"low": number, "high": number}),
            })},
            "targets": definitions["Targets"]["properties"]["targets"],
            "target_directions": {"type": "object", "additionalProperties": string},
            "band_edge_tolerances": {"type": "object", "additionalProperties": number},
            "presented_profile": obj({"key": string, "display_name": string}),
            "near_margins": definitions["Targets"]["properties"]["near_margins"],
            "method_versions": {"$ref": "#/$defs/HeadlineMethodVersions"},
            "runtime_sha256": string,
            "vowel_space_svg": nullable(string),
            "vowel_bars_svg": nullable(string),
        },
        ["analysis"],
    )
    definitions["AnalysisReport"] = report
    report_ref = {"$ref": "#/$defs/AnalysisReport"}
    model("RealtimeConfig", RealtimeConfig)
    definitions["RealtimeStart"] = {
        **definitions["RealtimeConfig"],
        "properties": {
            **definitions["RealtimeConfig"]["properties"],
            **definitions["AnalysisSettings"]["properties"],
            "profile": string,
        },
        "additionalProperties": False,
    }
    model("RealtimePacket", RealtimePacket)
    definitions["JobAccepted"] = obj({"job_id": string})
    model("ActiveJobList", ActiveJobList)
    definitions["JobProgress"] = obj(
        {
            "phase": string,
            "fraction": {"type": "number", "minimum": 0, "maximum": 1},
            "message": string,
            "filename": nullable(string),
        }
    )
    definitions["OperationError"] = obj(
        {"code": string, "message": string, "details": nullable(json_object)}, ["code", "message"]
    )
    definitions["Job"] = obj(
        {
            "id": string,
            "kind": string,
            "status": {"enum": ["held", "queued", "analyzing", "transcribing", "done", "error"]},
            "phase": string,
            "progress": string,
            "filename": nullable(string),
            "label": nullable(string),
            "timestamp": string,
            "created_at": string,
            "updated_at": string,
            "input": json_object,
            "error": nullable({"$ref": "#/$defs/OperationError"}),
            "speaker_vector_error": nullable({"$ref": "#/$defs/OperationError"}),
            "result": nullable(report_ref),
        },
        ["id", "status"],
    )
    # models/edited_transcript.py: the person's words, timed against Whisper's.
    word = {"text": string, "start": number, "end": number}
    joins = {"joins_previous": boolean}
    definitions["EditedTranscript"] = obj(
        {
            "schema": {"const": 1},
            "edited_at": string,
            "whisper_words": array(
                obj(
                    {
                        **word,
                        "probability": {"type": "number", "minimum": 0, "maximum": 1},
                        **joins,
                    },
                    list(word),
                )
            ),
            "words": array(obj({**word, "changed": boolean, **joins}, [*word, "changed"])),
            "consumed_by": nullable(
                obj({"method_version": string, "job_id": string, "at": string})
            ),
        }
    )
    session_fields = {
        "id": string,
        "label": nullable(string),
        "filename": nullable(string),
        "timestamp": string,
        # Null for an entry saved without an analysis.
        "result": nullable(report_ref),
        "has_audio": boolean,
    }
    definitions["Session"] = obj(
        {
            **session_fields,
            "edited_transcript": nullable({"$ref": "#/$defs/EditedTranscript"}),
            "record_id": nullable(string),
        },
        list(session_fields),
    )
    definitions["SessionSummary"] = obj(
        {
            "id": string,
            "label": nullable(string),
            "filename": nullable(string),
            "timestamp": string,
            "duration_seconds": nullable(number),
            "audio_info": obj(
                {key: definitions["AudioInfo"]["properties"][key] for key in CAPTURE_FIELDS},
                ["sample_rate"],
            ),
            "resonance_scale_voiced_s": number,
            "pitch_confidence": definitions["MetricEvidence"]["properties"]["confidence"],
            "pitch_iqr_hz": number,
            "sibilant_cog_hz": number,
            "sibilant_duration_s": number,
            "headlines": {
                "type": "object",
                "propertyNames": {"enum": list(SESSION_HEADLINE_KEYS)},
                "additionalProperties": number,
            },
            "method_versions": {"$ref": "#/$defs/HeadlineMethodVersions"},
            "has_audio": boolean,
            "has_analysis": boolean,
            "record_id": nullable(string),
        },
        ["id", "timestamp"],
    )
    definitions["SessionList"] = obj(
        {
            "items": array({"$ref": "#/$defs/SessionSummary"}),
            "next_cursor": nullable(string),
            "errored": array(json_object),
            "targets": definitions["Targets"]["properties"]["targets"],
            "target_directions": definitions["Targets"]["properties"]["target_directions"],
            "near_margins": definitions["Targets"]["properties"]["near_margins"],
        },
        ["items", "next_cursor"],
    )
    definitions["Catalog"] = obj(
        {
            "surfaces": array(model("SurfaceCatalog", SurfaceCatalog)),
            "fields": array(obj({"key": string, "family": string, "is_family_default": boolean})),
        }
    )
    definitions["RealtimeConfig"]["properties"]["schema_version"] = {"const": "realtime-config-v1"}
    definitions["RealtimePacket"]["properties"]["schema_version"] = {"const": "realtime-packet-v2"}
    definitions["RealtimeStart"]["properties"]["schema_version"] = {"const": "realtime-config-v1"}
    artifact = obj(
        {
            "id": string,
            "kind": {"enum": ["audio", "report", "embedding"]},
            "mediaType": string,
            "byteLength": {"type": "integer", "minimum": 0},
        },
        ["id", "kind"],
    )
    envelope = {
        "version": {"const": 2},
        "requestId": {"type": "string", "minLength": 1},
        "jobId": {"type": "string", "minLength": 1},
        "generation": {"type": "integer", "minimum": 0},
    }

    model("TranscriptEdit", TranscriptEdit)
    definitions.update(worker_definitions(
        obj, array, nullable,
        artifact=artifact, envelope=envelope, report_ref=report_ref, settings=settings,
        sha256=sha256, string=string, number=number,
        edited_transcript={"$ref": "#/$defs/EditedTranscript"},
        typed_words=definitions["TranscriptEdit"]["properties"]["words"],
    ))
    definitions["SessionArchive"] = obj(
        {
            "format": {"const": "vocal-analyzer-session"},
            "version": {"const": 1},
            "session": {"$ref": "#/$defs/Session"},
            "artifacts": array(artifact),
        }
    )
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "ApplicationContracts",
        "type": "object",
        "properties": {
            name: {"$ref": "#/$defs/" + name}
            for name in [
                "AnalysisSettings",
                "AppConfig",
                "ConfigUpdate",
                "Profiles",
                "ExerciseLibrary",
                "RecordId",
                "TakeContext",
                "PracticeRecordCreate",
                "PracticeRecord",
                "PracticeRecordList",
                "ReferenceList",
                "Reference",
                "SimilarityTrajectory",
                "Targets",
                "AuthStatus",
                "AuthCheck",
                "DocsLinks",
                "EvidenceCatalog",
                "BenchmarkPayload",
                "Preferences",
                "PreferencesPatch",
                "AnalysisReport",
                "Transcript",
                "RealtimeConfig",
                "RealtimeStart",
                "RealtimePacket",
                "JobAccepted",
                "ActiveJobList",
                "JobProgress",
                "OperationError",
                "Job",
                "Session",
                "EditedTranscript",
                "SessionList",
                "Catalog",
                "WorkerRequest",
                "WorkerEvent",
                "SessionArchive",
            ]
        },
        "required": [],
        "$defs": definitions,
    }


if __name__ == "__main__":
    Path("web/app/application/schema.json").write_text(
        json.dumps(build_schema(), indent=2, sort_keys=True) + "\n"
    )
