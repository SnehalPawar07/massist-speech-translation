"""FastAPI routes for the speech translation demo."""

from pathlib import Path
import json
import logging
from time import perf_counter
from typing import Annotated
from urllib.parse import quote
from uuid import uuid4

from fastapi import FastAPI, File, Form, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import get_settings
from .pipeline import ALLOWED_AUDIO_TYPES, GroqPipeline, PipelineFailure

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("massist.api")
ROOT = Path(__file__).resolve().parent.parent
STATIC = Path(__file__).resolve().parent / "static"
settings = get_settings()
pipeline = GroqPipeline(settings)

app = FastAPI(
    title="MASSIST Speech Translation",
    description="Hinglish-to-English speech translation demo",
    version="1.0.0",
)


class PlaybackMetric(BaseModel):
    request_id: str = Field(min_length=1, max_length=64)
    case_id: str = Field(default="", max_length=32)
    client_total_ms: int = Field(ge=0, le=120_000)


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/api/config")
def public_config() -> dict:
    cases_path = ROOT / "test_set" / "sentences.json"
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    return {
        "source_language": settings.source_language,
        "target_language": settings.target_language,
        "max_audio_seconds": settings.max_audio_seconds,
        "api_key_configured": bool(settings.groq_api_key),
        "test_cases": cases,
    }


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "api_key_configured": bool(settings.groq_api_key),
        "max_audio_seconds": settings.max_audio_seconds,
    }


@app.post("/api/translate")
async def translate(
    file: Annotated[UploadFile, File(...)],
    case_id: Annotated[str, Form()] = "",
) -> Response:
    request_id = uuid4().hex[:16]
    started = perf_counter()
    content_type = (file.content_type or "audio/webm").split(";")[0].lower()
    if content_type not in ALLOWED_AUDIO_TYPES:
        return JSONResponse(
            status_code=415,
            content={
                "detail": "Use a supported audio recording (WebM, WAV, MP3, MP4, OGG or FLAC).",
                "stage": "upload",
            },
        )
    audio = await file.read(settings.max_audio_bytes + 1)
    if not audio:
        return JSONResponse(
            status_code=422,
            content={"detail": "The recording is empty. Record a short sentence and try again."},
        )
    if len(audio) > settings.max_audio_bytes:
        return JSONResponse(
            status_code=413,
            content={
                "detail": "The audio file is too large. Record a shorter sentence and try again.",
                "stage": "upload",
            },
        )

    try:
        result = await run_in_threadpool(
            pipeline.translate_audio,
            audio=audio,
            filename=file.filename or "recording.webm",
            content_type=content_type,
            request_id=request_id,
            case_id=case_id.strip(),
        )
    except PipelineFailure as exc:
        logger.warning(
            "translation_failed request_id=%s case_id=%s stage=%s elapsed_ms=%d status=%d",
            request_id,
            case_id.strip() or "live-demo",
            exc.stage,
            round((perf_counter() - started) * 1000),
            exc.status_code,
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "detail": exc.message,
                "stage": exc.stage,
                "transcript": exc.transcript,
                "translation": exc.translation,
            },
        )
    except Exception:
        logger.exception(
            "translation_failed request_id=%s case_id=%s stage=internal",
            request_id,
            case_id.strip() or "live-demo",
        )
        return JSONResponse(
            status_code=500,
            content={"detail": "Something went wrong. Please try again.", "stage": "internal"},
        )

    return Response(
        content=result.audio,
        media_type="audio/wav",
        headers={
            "Content-Disposition": 'inline; filename="translation.wav"',
            "Cache-Control": "no-store",
            "X-Request-ID": request_id,
            "X-Transcript": quote(result.transcript, safe=""),
            "X-Translation": quote(result.translation, safe=""),
            "X-STT-Ms": str(result.stt_ms),
            "X-Translation-Ms": str(result.translation_ms),
            "X-TTS-Ms": str(result.tts_ms),
            "X-Server-Total-Ms": str(result.server_total_ms),
        },
    )


@app.post("/api/metrics", status_code=204)
def playback_started(metric: PlaybackMetric) -> Response:
    logger.info(
        "playback_started request_id=%s case_id=%s client_e2e_ms=%d",
        metric.request_id,
        metric.case_id.strip() or "live-demo",
        metric.client_total_ms,
    )
    return Response(status_code=204)


app.mount("/static", StaticFiles(directory=STATIC), name="static")
