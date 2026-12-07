"""Environment-backed configuration for the one-direction demo."""

from dataclasses import dataclass
import os

from dotenv import load_dotenv

load_dotenv()


def _positive_int(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError as exc:
        raise ValueError(f"{name} must be a positive integer") from exc
    if value < 1:
        raise ValueError(f"{name} must be a positive integer")
    return value


@dataclass(frozen=True)
class Settings:
    groq_api_key: str
    source_language: str
    target_language: str
    stt_model: str
    translation_model: str
    tts_model: str
    tts_voice: str
    max_audio_seconds: int
    max_audio_bytes: int
    groq_timeout_seconds: int


def get_settings() -> Settings:
    return Settings(
        groq_api_key=os.getenv("GROQ_API_KEY", "").strip(),
        source_language=os.getenv("SOURCE_LANGUAGE", "Hinglish").strip(),
        target_language=os.getenv("TARGET_LANGUAGE", "English").strip(),
        stt_model=os.getenv("STT_MODEL", "whisper-large-v3-turbo").strip(),
        translation_model=os.getenv(
            "TRANSLATION_MODEL", "openai/gpt-oss-20b"
        ).strip(),
        tts_model=os.getenv(
            "TTS_MODEL", "canopylabs/orpheus-v1-english"
        ).strip(),
        tts_voice=os.getenv("TTS_VOICE", "troy").strip(),
        max_audio_seconds=_positive_int("MAX_AUDIO_SECONDS", 15),
        max_audio_bytes=_positive_int("MAX_AUDIO_BYTES", 25_000_000),
        groq_timeout_seconds=_positive_int("GROQ_TIMEOUT_SECONDS", 35),
    )
