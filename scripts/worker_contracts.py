"""The browser worker's message protocol as JSON Schema.

WorkerRequest is every message the application posts to the analysis worker and
WorkerEvent every message the worker answers with. dump_application_contracts.py
folds both into the application schema with the helpers and shared fragments it
already built, so the two files always describe the same envelope.
"""

from __future__ import annotations

from collections.abc import Callable


def worker_definitions(
    obj: Callable[..., dict],
    array: Callable[[dict], dict],
    nullable: Callable[[dict], dict],
    *,
    artifact: dict,
    edited_transcript: dict,
    envelope: dict,
    report_ref: dict,
    settings: dict,
    sha256: dict,
    string: dict,
    number: dict,
    typed_words: dict,
) -> dict[str, dict]:
    def message(kind: str, fields: dict, optional: tuple[str, ...] = ()) -> dict:
        return {
            **obj(
                {**envelope, "type": {"const": kind}, **fields},
                [key for key in (*envelope, "type", *fields) if key not in optional],
            ),
            "additionalProperties": False,
        }

    embedding = {"type": "array", "prefixItems": [
        {"type": "array", "items": number, "minItems": 256, "maxItems": 256}, string, string,
    ], "minItems": 3, "maxItems": 3}
    worker_request = {
        "oneOf": [
            message(
                "analyze",
                {
                    "audio": artifact,
                    "filename": string,
                    "speakerEmbedding": embedding,
                    "referenceEmbedding": embedding,
                    "speakerUnavailableReason": string,
                    # A re-analysis with the person's words analyses them instead of Whisper's.
                    "editedTranscript": edited_transcript,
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
                (
                    "speakerEmbedding",
                    "referenceEmbedding",
                    "speakerUnavailableReason",
                    "editedTranscript",
                ),
            ),
            message(
                "present",
                {
                    "report": report_ref,
                    "config": {"$ref": "#/$defs/AppConfig"},
                    "preferences": {"$ref": "#/$defs/Preferences"},
                },
            ),
            message(
                "exercises",
                {
                    "reports": array(report_ref),
                    "config": {"$ref": "#/$defs/AppConfig"},
                    "preferences": {"$ref": "#/$defs/Preferences"},
                },
            ),
            # Saving the person's words: the recording's stored edit and report, and the words
            # as the PUT /sessions/{id}/transcript body carries them.
            message(
                "edit-transcript",
                {
                    "previous": nullable(edited_transcript),
                    "result": nullable(report_ref),
                    "words": typed_words,
                },
            ),
            message("cancel", {}),
            message("release", {"artifacts": array(artifact)}),
        ]
    }
    # The worker's WebAssembly memory after the operation; it never shrinks.
    heap_bytes = {"type": "integer", "minimum": 0}
    worker_event = {
        "oneOf": [
            message("ready", {"capabilities": array(string)}),
            message("progress", {"progress": {"$ref": "#/$defs/JobProgress"}}),
            message(
                "result",
                {"result": report_ref, "artifacts": array(artifact), "heapBytes": heap_bytes},
            ),
            message(
                "exercises-result",
                {"result": {"$ref": "#/$defs/ExerciseLibrary"}, "heapBytes": heap_bytes},
            ),
            message(
                "edit-transcript-result", {"result": edited_transcript, "heapBytes": heap_bytes}
            ),
            message("cancelled", {}),
            message("error", {"error": {"$ref": "#/$defs/OperationError"}}),
        ]
    }
    return {"WorkerRequest": worker_request, "WorkerEvent": worker_event}
