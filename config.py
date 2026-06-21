import os
from dataclasses import dataclass

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - production installs python-dotenv
    def load_dotenv() -> None:
        return None


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ValueError(f"Missing required environment variable: {name}")
    return value


def _int_env(name: str, default: int | None = None) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        if default is None:
            raise ValueError(f"Missing required environment variable: {name}")
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc


def _float_env(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a number") from exc


def _split_channels(value: str) -> list[str]:
    channels = [channel.strip() for channel in value.split(",") if channel.strip()]
    if not channels:
        raise ValueError("SOURCE_CHANNELS must contain at least one channel")
    return channels


@dataclass(frozen=True)
class Settings:
    api_id: int
    api_hash: str
    groq_api_key: str
    telethon_string_session: str
    source_channels: list[str]
    target_channel: str
    groq_model: str
    post_delay_seconds: float
    flood_wait_fallback_seconds: float
    groq_retries: int
    groq_retry_delay_seconds: float
    branding_text: str
    dedupe_db_path: str


def load_settings() -> Settings:
    load_dotenv()
    return Settings(
        api_id=_int_env("API_ID"),
        api_hash=_required("API_HASH"),
        groq_api_key=_required("GROQ_API_KEY"),
        telethon_string_session=_required("TELETHON_STRING_SESSION"),
        source_channels=_split_channels(_required("SOURCE_CHANNELS")),
        target_channel=_required("TARGET_CHANNEL"),
        groq_model=os.getenv("GROQ_MODEL", "llama-3.1-8b-instant").strip()
        or "llama-3.1-8b-instant",
        post_delay_seconds=_float_env("POST_DELAY_SECONDS", 1.0),
        flood_wait_fallback_seconds=_float_env("FLOOD_WAIT_FALLBACK_SECONDS", 30.0),
        groq_retries=_int_env("GROQ_RETRIES", 3),
        groq_retry_delay_seconds=_float_env("GROQ_RETRY_DELAY_SECONDS", 2.0),
        branding_text=os.getenv(
            "BRANDING_TEXT",
            "Follow @FineClaim to stay updated.",
        ).strip(),
        dedupe_db_path=os.getenv("DEDUPE_DB_PATH", "posted_messages.sqlite3").strip()
        or "posted_messages.sqlite3",
    )
