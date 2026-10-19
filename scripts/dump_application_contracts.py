"""Export browser boundary schemas from canonical Python models and wire envelopes."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import get_type_hints

from pydantic import TypeAdapter, create_model

from vocal_analyzer.engine.analyzer import (
    VALID_SIBILANT_ANALYSIS_METHODS,
    VALID_SPEAKER_SIMILARITY_METHODS,
)
from vocal_analyzer.engine.transcription import SUPPORTED_BACKENDS, SUPPORTED_MODELS
from vocal_analyzer.models.profiles import BUILTIN_PROFILES
from vocal_analyzer.models.results import AnalysisResult, FormantResult
from vocal_analyzer.models.session import SESSION_HEADLINE_KEYS
from vocal_analyzer.models.timeline import AlignmentData, TimelineData
from vocal_analyzer.models.transcription import TranscriptResult
from vocal_analyzer.realtime.models import RealtimeConfig, RealtimePacket
from vocal_analyzer.summaries.metric_registry import MetricDisplay
from vocal_analyzer.web.dto.analysis_settings import AnalysisSettings
from vocal_analyzer.web.dto.config import AppConfigView, ConfigUpdate
from vocal_analyzer.web.dto.exercises import ExerciseLibraryView
from vocal_analyzer.web.dto.practice import (
    PracticeRecordCreate,
    PracticeRecordList,
    PracticeRecordView,
)
from vocal_analyzer.web.dto.preferences import PreferencesPatch
from vocal_analyzer.web.dto.profile import ProfilesView
from vocal_analyzer.web.dto.reference import ReferenceList, ReferenceView
from vocal_analyzer.web.dto.similarity_trajectory import SimilarityTrajectoryView
from vocal_analyzer.web.dto.synthesis import SketchRequest, SketchView
from vocal_analyzer.web.dto.take_context import RecordId, TakeContextView
from vocal_analyzer.web.layout_types import LAYOUT_SURFACES
from vocal_analyzer.web.preferences import (
    CHANT_LEVEL_MAX,
    CHANT_LEVEL_MIN,
    SCHEMA_VERSION,
    Preferences,
)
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
        "goal_profile": BUILTIN_PROFILES,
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
    model("SketchRequest", SketchRequest)
    model("SketchView", SketchView)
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
    for section in ("layout", "surface_display"):
        definitions["Preferences"]["properties"][section]["propertyNames"] = {
            "enum": list(LAYOUT_SURFACES)
        }
    definitions["SurfaceDisplayPrefs"]["properties"]["chant_level"] |= {
        "minimum": CHANT_LEVEL_MIN,
        "maximum": CHANT_LEVEL_MAX,
    }
    model("PreferencesPatch", PreferencesPatch)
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
            "presented_profile": obj({
                "key": string,
                "display_name": string,
                "basis": {"enum": ["analysis", "current"]},
                "matches_current": boolean,
                "current_key": string,
                "current_display_name": string,
            }),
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
    definitions["Session"] = obj(
        {
            "id": string,
            "label": nullable(string),
            "filename": nullable(string),
            "timestamp": string,
            "result": report_ref,
            "has_audio": boolean,
        }
    )
    definitions["SessionSummary"] = obj(
        {
            "id": string,
            "label": nullable(string),
            "filename": nullable(string),
            "timestamp": string,
            "duration_seconds": nullable(number),
            "headlines": {
                "type": "object",
                "propertyNames": {"enum": list(SESSION_HEADLINE_KEYS)},
                "additionalProperties": number,
            },
            "method_versions": {"$ref": "#/$defs/HeadlineMethodVersions"},
            "has_audio": boolean,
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
        "version": {"const": 1},
        "requestId": {"type": "string", "minLength": 1},
        "jobId": {"type": "string", "minLength": 1},
        "generation": {"type": "integer", "minimum": 0},
    }

    def message(kind: str, fields: dict, optional: tuple[str, ...] = ()) -> dict:
        return {
            **obj({**envelope, "type": {"const": kind}, **fields}, [key for key in (*envelope, "type", *fields) if key not in optional]),
            "additionalProperties": False,
        }

    embedding = {"type": "array", "prefixItems": [
        {"type": "array", "items": number, "minItems": 256, "maxItems": 256}, string, string,
    ], "minItems": 3, "maxItems": 3}
    definitions["WorkerRequest"] = {
        "oneOf": [
            message(
                "analyze",
                {
                    "audio": artifact,
                    "filename": string,
                    "speakerEmbedding": embedding,
                    "referenceEmbedding": embedding,
                    "speakerUnavailableReason": string,
                    # What the job knows about the analysis's origin; the worker adds the
                    # application package's hash and the pipeline writes the report's block.
                    "provenance": obj({
                        "input_sha256": nullable(sha256),
                        "stored_sha256": nullable(sha256),
                        "rerun_of": nullable(string),
                        "runtime": obj({
                            "kind": {"const": "browser"},
                            "runtime_id": string,
                            "runtime_manifest_sha256": sha256,
                        }),
                    }),
                    "settings": settings,
                    "config": {"$ref": "#/$defs/AppConfig"},
                    "preferences": {"$ref": "#/$defs/Preferences"},
                },
                ("speakerEmbedding", "referenceEmbedding", "speakerUnavailableReason"),
            ),
            # `basis` picks the profile a saved report is presented against;
            # without it, the profile the report was analysed with.
            message(
                "present",
                {
                    "report": report_ref,
                    "config": {"$ref": "#/$defs/AppConfig"},
                    "preferences": {"$ref": "#/$defs/Preferences"},
                    "basis": {"enum": ["analysis", "current"]},
                },
                ("basis",),
            ),
            message(
                "exercises",
                {
                    "reports": array(report_ref),
                    "config": {"$ref": "#/$defs/AppConfig"},
                    "preferences": {"$ref": "#/$defs/Preferences"},
                },
            ),
            # `report` is the saved session's report for a take sketch.
            message(
                "synthesize",
                {
                    "sketch": {"$ref": "#/$defs/SketchRequest"},
                    "report": report_ref,
                    "config": {"$ref": "#/$defs/AppConfig"},
                    "preferences": {"$ref": "#/$defs/Preferences"},
                },
                ("report",),
            ),
            message("cancel", {}),
            message("release", {"artifacts": array(artifact)}),
        ]
    }
    # The worker's WebAssembly memory after the operation; it never shrinks.
    heap_bytes = {"type": "integer", "minimum": 0}
    definitions["WorkerEvent"] = {
        "oneOf": [
            message("ready", {"capabilities": array(string)}),
            message("progress", {"progress": {"$ref": "#/$defs/JobProgress"}}),
            message("result", {"result": report_ref, "artifacts": array(artifact), "heapBytes": heap_bytes}),
            message("exercises-result", {"result": {"$ref": "#/$defs/ExerciseLibrary"}, "heapBytes": heap_bytes}),
            message("synthesis-result", {"result": {"$ref": "#/$defs/SketchView"}, "heapBytes": heap_bytes}),
            message("cancelled", {}),
            message("error", {"error": {"$ref": "#/$defs/OperationError"}}),
        ]
    }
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
                "SketchRequest",
                "SketchView",
                "Targets",
                "AuthStatus",
                "AuthCheck",
                "DocsLinks",
                "EvidenceCatalog",
                "BenchmarkPayload",
                "Preferences",
                "PreferencesPatch",
                "AnalysisReport",
                "RealtimeConfig",
                "RealtimeStart",
                "RealtimePacket",
                "JobAccepted",
                "JobProgress",
                "OperationError",
                "Job",
                "Session",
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
