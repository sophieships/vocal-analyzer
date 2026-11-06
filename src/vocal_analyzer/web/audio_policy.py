"""Safe media types and disposition for untrusted audio artifacts."""

from pathlib import Path

from starlette.datastructures import MutableHeaders
from starlette.responses import FileResponse
from starlette.types import Message, Receive, Scope, Send

from vocal_analyzer.engine.audio import FFMPEG_EXTENSIONS, FFMPEG_MISSING_MESSAGE, ffmpeg_available
from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.web.errors import (
    CODE_VALIDATION_FAILED,
    ApiError,
    RaisedApiError,
    api_error_response,
)

AUDIO_MEDIA_TYPES = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".aif": "audio/aiff",
    ".aiff": "audio/aiff",
    ".flac": "audio/flac",
    ".m4a": "audio/mp4",
}

AUDIO_RESPONSE_CONTENT = {
    media_type: {"schema": {"type": "string", "format": "binary"}}
    for media_type in {*AUDIO_MEDIA_TYPES.values(), "application/octet-stream"}
}


class AudioFileResponse(FileResponse):
    """Keep audio security headers on Starlette's fresh range-error responses."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        range_error = False

        async def send_audio(message: Message) -> None:
            nonlocal range_error
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Content-Security-Policy"] = "sandbox"
                headers["X-Content-Type-Options"] = "nosniff"
                if message["status"] in {400, 416}:
                    range_error = True
                    response = api_error_response(
                        ApiError(
                            code=CODE_VALIDATION_FAILED,
                            message=(
                                "Malformed audio byte range"
                                if message["status"] == 400
                                else "Audio byte range is not satisfiable"
                            ),
                            status=message["status"],
                        )
                    )
                    for name in (
                        "Content-Security-Policy",
                        "X-Content-Type-Options",
                        "Content-Range",
                    ):
                        if name in headers:
                            response.headers[name] = headers[name]
                    await response(scope, receive, send)
                    return
            if not range_error:
                await send(message)

        await super().__call__(scope, receive, send_audio)


def require_audio_suffix(filename: str | Path) -> None:
    """Allow exactly the audio formats the analysis decoder supports."""
    suffix = Path(filename).suffix.lower()
    if suffix not in AUDIO_MEDIA_TYPES:
        raise RaisedApiError(
            ApiError(
                code=CODE_VALIDATION_FAILED,
                message=f"Unsupported audio format. Supported: {', '.join(AUDIO_MEDIA_TYPES)}",
                status=422,
            )
        )
    if suffix in FFMPEG_EXTENSIONS and not ffmpeg_available():
        raise RaisedApiError(
            ApiError(code=CODE_VALIDATION_FAILED, message=FFMPEG_MISSING_MESSAGE, status=422)
        )


def audio_response(job: Job, audio_path: Path) -> FileResponse:
    """Only decoded results and finalized PCM takes qualify for inline playback.

    Pending or failed uploads remain downloads, even with an audio suffix.
    Legacy artifacts with other suffixes never get an active content type.
    The persisted sidecar suffix, not the user-facing label, sets the type.
    """
    media_type = AUDIO_MEDIA_TYPES.get(audio_path.suffix.lower())
    inline = media_type is not None and job.status in {"done", "held"}
    return AudioFileResponse(
        audio_path,
        media_type=media_type if inline else "application/octet-stream",
        filename=job.filename or audio_path.name,
        content_disposition_type="inline" if inline else "attachment",
    )
