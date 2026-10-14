"""HTTP adapter for measurement and target synthesis sketches."""

import asyncio
import base64

from fastapi import APIRouter

from vocal_analyzer.synthesis import SketchUnavailable, SynthesisUnavailable
from vocal_analyzer.synthesis import service
from vocal_analyzer.web import analysis_runtime
from vocal_analyzer.web.dto.synthesis import SketchParamsView, SketchRequest, SketchView
from vocal_analyzer.web.errors import (
    CODE_SKETCH_UNAVAILABLE,
    CODE_SYNTHESIS_UNAVAILABLE,
    ApiError,
    RaisedApiError,
)
from vocal_analyzer.web.results_view import _current_effective_profile

synthesis_router = APIRouter()


@synthesis_router.post("/synthesis/sketch", response_model=SketchView)
async def synthesize_sketch(request: SketchRequest) -> SketchView:
    return await asyncio.to_thread(_synthesize_sketch_sync, request)


def _synthesize_sketch_sync(request: SketchRequest) -> SketchView:
    try:
        report = (
            analysis_runtime._load_saved_session(request.session_id).result
            if request.session_id is not None
            else None
        )
        params, wav = service.synthesize_sketch(
            request.kind,
            report=report,
            profile=_current_effective_profile(),
            vowel=request.vowel,
            duration_s=request.duration_s,
        )
        return SketchView(
            params=SketchParamsView.model_validate(params, from_attributes=True),
            wav_base64=base64.b64encode(wav).decode(),
        )
    except SynthesisUnavailable as exc:
        raise RaisedApiError(
            ApiError(code=CODE_SYNTHESIS_UNAVAILABLE, message=str(exc), status=503)
        ) from exc
    except SketchUnavailable as exc:
        raise RaisedApiError(
            ApiError(code=CODE_SKETCH_UNAVAILABLE, message=str(exc), status=422)
        ) from exc
