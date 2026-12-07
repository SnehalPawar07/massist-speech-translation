"""Synchronous Groq pipeline; FastAPI runs it in a worker thread."""

from dataclasses import dataclass
import logging
import time
from typing import Any

import httpx

from .config import Settings

logger = logging.getLogger("massist.pipeline")
GROQ_API_ROOT = "https://api.groq.com/openai/v1"
ALLOWED_AUDIO_TYPES = {
    "audio/webm",
    "audio/wav",
    "audio/x-wav",
    "audio/mpeg",
    "audio/mp4",
    "audio/ogg",
    "audio/flac",
    "audio/x-m4a",
}


@dataclass
class PipelineFailure(Exception):
    status_code: int
    stage: str
    message: str
    transcript: str = ""
    translation: str = ""


@dataclass
class PipelineResult:
    transcript: str
    translation: str
    audio: bytes
    stt_ms: int
    translation_ms: int
    tts_ms: int
    server_total_ms: int


class GroqPipeline:
    """Keeps one HTTP connection pool alive across requests."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client: httpx.Client | None = None

    def _get_client(self) -> httpx.Client:
        if not self.settings.groq_api_key:
            raise PipelineFailure(
                503,
                "configuration",
                "Add GROQ_API_KEY to your local .env file, then restart the app.",
            )
        if self._client is None:
            self._client = httpx.Client(
                base_url=GROQ_API_ROOT,
                headers={
                    "Authorization": f"Bearer {self.settings.groq_api_key}",
                },
                timeout=self.settings.groq_timeout_seconds,
                follow_redirects=False,
            )
        return self._client

    @staticmethod
    def _error_for_response(
        response: httpx.Response,
        stage: str,
        transcript: str = "",
        translation: str = "",
    ) -> PipelineFailure:
        if response.status_code == 429:
            return PipelineFailure(
                429,
                stage,
                f"Groq rate limit reached during {stage}. Wait a moment and try again.",
                transcript,
                translation,
            )
        if response.status_code in (401, 403):
            return PipelineFailure(
                502,
                stage,
                "Groq rejected the API key or model access. Check your key and model settings.",
                transcript,
                translation,
            )
        return PipelineFailure(
            502,
            stage,
            f"Groq returned an error during {stage} (HTTP {response.status_code}). Try again shortly.",
            transcript,
            translation,
        )

    def _post(
        self,
        path: str,
        stage: str,
        *,
        transcript: str = "",
        translation: str = "",
        **kwargs: Any,
    ) -> httpx.Response:
        client = self._get_client()
        try:
            response = client.post(path, **kwargs)
        except httpx.TimeoutException as exc:
            raise PipelineFailure(
                504,
                stage,
                f"The {stage} request timed out. Check your connection and try again.",
                transcript,
                translation,
            ) from exc
        except httpx.RequestError as exc:
            raise PipelineFailure(
                502,
                stage,
                f"Could not reach Groq during {stage}. Check your connection and try again.",
                transcript,
                translation,
            ) from exc
        if response.is_error:
            raise self._error_for_response(
                response, stage, transcript=transcript, translation=translation
            )
        return response

    def translate_audio(
        self,
        *,
        audio: bytes,
        filename: str,
        content_type: str,
        request_id: str,
        case_id: str,
    ) -> PipelineResult:
        overall_start = time.perf_counter()
        if not self.settings.groq_api_key:
            self._get_client()

        prompt = (
            "Conversational Hinglish: Hindi mixed with English. Preserve names, "
            "numbers, places, and English words. Prefer Latin-script Hindi where clear."
        )

        stt_start = time.perf_counter()
        stt_response = self._post(
            "/audio/transcriptions",
            "speech-to-text",
            files={"file": (filename, audio, content_type)},
            data={
                "model": self.settings.stt_model,
                "prompt": prompt,
                "response_format": "json",
            },
        )
        stt_ms = round((time.perf_counter() - stt_start) * 1000)
        transcript = str(stt_response.json().get("text", "")).strip()
        if not transcript:
            raise PipelineFailure(
                422,
                "speech-to-text",
                "No speech was detected. Check your microphone and try a clear, short sentence.",
            )

        translation_start = time.perf_counter()
        translation_response = self._post(
            "/chat/completions",
            "translation",
            transcript=transcript,
            json={
                "model": self.settings.translation_model,
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            f"Translate conversational {self.settings.source_language} "
                            f"into natural {self.settings.target_language}. Output only "
                            "the translation, with no quotes or explanation. Preserve "
                            "people's names, places, dates, amounts, and intent. Keep "
                            "code-switched English terms where natural. Spell numbers "
                            "in a way that sounds clear when spoken."
                        ),
                    },
                    {"role": "user", "content": transcript},
                ],
                "temperature": 0,
                "max_completion_tokens": 256,
            },
        )
        translation_ms = round((time.perf_counter() - translation_start) * 1000)
        try:
            translation = str(
                translation_response.json()["choices"][0]["message"]["content"]
            ).strip()
        except (KeyError, IndexError, TypeError) as exc:
            raise PipelineFailure(
                502,
                "translation",
                "The translation service returned an empty or invalid response. Try again.",
                transcript,
            ) from exc
        if not translation:
            raise PipelineFailure(
                502,
                "translation",
                "The translation service returned no text. Try again.",
                transcript,
            )

        tts_start = time.perf_counter()
        speech_response = self._post(
            "/audio/speech",
            "text-to-speech",
            transcript=transcript,
            translation=translation,
            json={
                "model": self.settings.tts_model,
                "voice": self.settings.tts_voice,
                "input": translation,
                "response_format": "wav",
            },
        )
        tts_ms = round((time.perf_counter() - tts_start) * 1000)
        if not speech_response.content:
            raise PipelineFailure(
                502,
                "text-to-speech",
                "The speech service returned empty audio. Try again.",
                transcript,
                translation,
            )

        server_total_ms = round((time.perf_counter() - overall_start) * 1000)
        logger.info(
            "translation_complete request_id=%s case_id=%s stt_ms=%d translation_ms=%d tts_ms=%d server_total_ms=%d input_bytes=%d",
            request_id,
            case_id or "live-demo",
            stt_ms,
            translation_ms,
            tts_ms,
            server_total_ms,
            len(audio),
        )
        return PipelineResult(
            transcript=transcript,
            translation=translation,
            audio=speech_response.content,
            stt_ms=stt_ms,
            translation_ms=translation_ms,
            tts_ms=tts_ms,
            server_total_ms=server_total_ms,
        )
