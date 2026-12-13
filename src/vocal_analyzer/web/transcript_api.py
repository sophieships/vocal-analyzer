"""The person's edited transcript of a saved session: ``PUT /sessions/{id}/transcript``.

A PUT replaces the whole edited transcript with what ``apply_transcript_edit``
(``models/edited_transcript.py``) makes of the words, the rule the browser build runs too.
A later re-analysis with ``transcript_source=edited`` runs with these words instead of
Whisper's (``sessions_api.rerun_session``).
"""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from vocal_analyzer.models.edited_transcript import (
    EditedTranscript,
    PlacedWord,
    apply_transcript_edit,
    utc_now,
)
from vocal_analyzer.storage.edited_transcripts import (
    load_edited_transcript,
    save_edited_transcript,
)
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.storage.preferences import locked_preferences
from vocal_analyzer.web import analysis_runtime, job_records, preferences
from vocal_analyzer.web.errors import (
    CODE_VALIDATION_FAILED,
    WRITE_GUARD_RESPONSES,
    ApiError,
    ApiErrorEnvelope,
    RaisedApiError,
)

transcript_router = APIRouter()
logger = logging.getLogger(__name__)

#: The most words one edited transcript holds; a 30-minute reading at 200 words a minute
#: has 6,000.
MAX_EDITED_WORDS = 20_000


class TypedWord(BaseModel):
    """One word as the person typed it, with the span in seconds of the row they typed it
    into as an optional placement hint (both or neither, start <= end)."""

    model_config = ConfigDict(extra="forbid")

    text: str
    start: float | None = Field(default=None, allow_inf_nan=False)
    end: float | None = Field(default=None, allow_inf_nan=False)

    @model_validator(mode="after")
    def _hint_is_a_span(self) -> TypedWord:
        if (self.start is None) != (self.end is None):
            raise ValueError("a word's start and end are given together or not at all")
        if self.start is not None and self.end is not None and self.start > self.end:
            raise ValueError("a word's start must not be after its end")
        return self


class TranscriptEdit(BaseModel):
    """The person's words for the whole recording, in order, one word per item."""

    model_config = ConfigDict(extra="forbid")

    words: list[TypedWord] = Field(max_length=MAX_EDITED_WORDS)


def stored_edited_transcript(store: JobStore, job_id: str) -> EditedTranscript | None:
    """A session's edited transcript; None when it has none or its sidecar is unreadable."""
    try:
        return load_edited_transcript(store, job_id)
    except (OSError, ValueError):
        logger.warning("The edited transcript of %s could not be read.", job_id, exc_info=True)
        return None


def rerun_transcript_edit(session_id: str) -> EditedTranscript:
    """The edited words a re-analysis of ``session_id`` runs with; 422 when it has none."""
    edited = stored_edited_transcript(analysis_runtime._get_job_store(), session_id)
    if edited is None:
        raise _invalid("This recording has no edited transcript to analyze with.")
    return edited


def _invalid(message: str) -> RaisedApiError:
    return RaisedApiError(ApiError(code=CODE_VALIDATION_FAILED, message=message, status=422))


def _put_transcript_sync(session_id: str, typed: list[TypedWord]) -> EditedTranscript:
    with locked_preferences(preferences.get_preferences_path()):
        session = job_records.load_saved_session(session_id)
        store = analysis_runtime._get_job_store()
        try:
            edited = apply_transcript_edit(
                stored_edited_transcript(store, session_id),
                session.result,
                [PlacedWord(word.text, word.start, word.end) for word in typed],
                edited_at=utc_now(),
            )
        except ValueError as exc:
            raise _invalid(str(exc)) from exc
        save_edited_transcript(store, session_id, edited)
        return edited


@transcript_router.put(
    "/sessions/{session_id}/transcript",
    response_model=EditedTranscript,
    responses={
        400: {"model": ApiErrorEnvelope},
        **WRITE_GUARD_RESPONSES,
        404: {"model": ApiErrorEnvelope},
    },
)
async def put_session_transcript(session_id: str, edit: TranscriptEdit) -> JSONResponse:
    """Replace a saved session's edited transcript with ``words`` and return what was stored.

    Unchanged words keep Whisper's timing and ignore hints; changed runs share the time of the
    Whisper words they replace by character count. A word typed into a "No words" row carries
    that row's start and end; the reading may send its row's span on every word, and only
    inserted words (ones replacing no Whisper word) read it: they share the span by character
    count, clamped to the gap between the Whisper words around them. When every word carries a
    span, a word counts as unchanged only against a Whisper word in its row's reach, so a phrase
    said several times keeps each saying's times. Inserted words without a span take a
    zero-length span after the word before them. A recording without Whisper words
    takes an edit whose every word carries a span. 404 for an unknown session; 422 for a
    malformed body or span, a word with spaces, or a session with no Whisper words and an
    unplaced word. The body is the stored shape (``EditedTranscript.to_dict``), which leaves
    out a Whisper word's unknown probability.
    """
    edited = await asyncio.to_thread(_put_transcript_sync, session_id, edit.words)
    return JSONResponse(edited.to_dict())
