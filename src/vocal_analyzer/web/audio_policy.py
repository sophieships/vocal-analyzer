"""Safe media types and disposition for untrusted audio artifacts."""

from pathlib import Path

from starlette.responses import FileResponse

from vocal_analyzer.storage.jobs import Job
from vocal_analyzer.web.errors import CODE_VALIDATION_FAILED, ApiError, RaisedApiError

AUDIO_MEDIA_TYPES = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".aif": "audio/aiff",
    ".aiff": "audio/aiff",
}


def require_audio_suffix(filename: str | Path) -> None:
    """Allow exactly the audio formats the analysis decoder supports."""
    if Path(filename).suffix.lower() not in AUDIO_MEDIA_TYPES:
        raise RaisedApiError(
            ApiError(
                code=CODE_VALIDATION_FAILED,
                message="Unsupported audio format. Supported: .wav, .mp3, .aif, .aiff",
                status=422,
            )
        )


def audio_response(job: Job, audio_path: Path) -> FileResponse:
    """Only decoded results and finalized PCM takes qualify for inline playback.

    Pending or failed uploads remain downloads, even with an audio suffix.
    Legacy artifacts with other suffixes never get an active content type.
    The persisted sidecar suffix, not the user-facing label, sets the type.
    """
    media_type = AUDIO_MEDIA_TYPES.get(audio_path.suffix.lower())
    inline = media_type is not None and job.status in {"done", "held"}
    return FileResponse(
        audio_path,
        media_type=media_type if inline else "application/octet-stream",
        filename=job.filename or audio_path.name,
        content_disposition_type="inline" if inline else "attachment",
        headers={"Content-Security-Policy": "sandbox", "X-Content-Type-Options": "nosniff"},
    )
