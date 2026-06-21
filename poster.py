import asyncio
import io
from collections.abc import Awaitable, Callable
from typing import Any

from logger import logger


MAX_TEXT_LENGTH = 4096
MAX_CAPTION_LENGTH = 1024


class Poster:
    def __init__(
        self,
        client: Any,
        target_channel: str,
        post_delay_seconds: float = 1.0,
        flood_wait_fallback_seconds: float = 30.0,
        branding_text: str = "Follow @FineClaim to stay updated.",
        sleep_func: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.client = client
        self.target_channel = target_channel
        self.post_delay_seconds = post_delay_seconds
        self.flood_wait_fallback_seconds = flood_wait_fallback_seconds
        self.branding_text = branding_text.strip()
        self.sleep = sleep_func

    async def post_text(self, text: str) -> None:
        message = _with_branding(text, self.branding_text, MAX_TEXT_LENGTH)
        await self._post_with_retry(
            "text",
            lambda: self.client.send_message(
                entity=self.target_channel,
                message=message,
                link_preview=False,
            ),
        )

    async def post_photo(self, photo_file: bytes, caption: str) -> None:
        await self._post_file("photo", photo_file, caption, "photo.jpg")

    async def post_video(self, video_file: bytes, caption: str) -> None:
        await self._post_file("video", video_file, caption, "video.mp4")

    async def post_document(
        self, doc_file: bytes, caption: str, filename: str = "document"
    ) -> None:
        await self._post_file("document", doc_file, caption, filename or "document")

    async def post_animation(self, gif_file: bytes, caption: str) -> None:
        await self._post_file("animation", gif_file, caption, "animation.gif")

    async def post_media_group(self, media_list: list[dict[str, Any]], caption: str) -> None:
        if not media_list:
            return

        files: list[io.BytesIO] = []
        for item in media_list:
            filename = item.get("filename") or _default_filename(item["type"])
            buffer = io.BytesIO(item["data"])
            buffer.name = filename
            files.append(buffer)

        await self._post_with_retry(
            "media group",
            lambda: self.client.send_file(
                entity=self.target_channel,
                file=files,
                caption=_with_branding(caption, self.branding_text, MAX_CAPTION_LENGTH)
                or None,
                force_document=False,
            ),
        )

    async def _post_file(
        self,
        label: str,
        data: bytes,
        caption: str,
        filename: str,
    ) -> None:
        async def send() -> Any:
            buffer = io.BytesIO(data)
            buffer.name = filename
            return await self.client.send_file(
                entity=self.target_channel,
                file=buffer,
                caption=_with_branding(caption, self.branding_text, MAX_CAPTION_LENGTH)
                or None,
                force_document=label == "document",
            )

        await self._post_with_retry(label, send)

    async def _post_with_retry(
        self, label: str, send_operation: Callable[[], Awaitable[Any]]
    ) -> None:
        for attempt in (1, 2):
            try:
                await send_operation()
                logger.info("Posted %s to %s using Telethon user session", label, self.target_channel)
                await self.sleep(self.post_delay_seconds)
                return
            except Exception as exc:
                wait_seconds = self._retry_wait_seconds(exc)
                logger.exception(
                    "Failed posting %s on attempt %s; waiting %.1fs",
                    label,
                    attempt,
                    wait_seconds,
                )
                if attempt == 2:
                    logger.error("Skipping %s after second posting failure", label)
                    return
                await self.sleep(wait_seconds)

    def _retry_wait_seconds(self, exc: Exception) -> float:
        seconds = getattr(exc, "seconds", None)
        if seconds is not None:
            try:
                return max(float(seconds), self.flood_wait_fallback_seconds)
            except (TypeError, ValueError):
                return self.flood_wait_fallback_seconds

        message = str(exc).lower()
        if "flood" in message or "retry after" in message or "too many requests" in message:
            return self.flood_wait_fallback_seconds
        return 5.0


def _limit_text(text: str, limit: int) -> str:
    if len(text or "") <= limit:
        return text or ""
    suffix = "\n..."
    return (text or "")[: limit - len(suffix)].rstrip() + suffix


def _with_branding(text: str, branding_text: str, limit: int) -> str:
    body = (text or "").strip()
    branding = (branding_text or "").strip()
    if not branding:
        return _limit_text(body, limit)
    if branding.lower() in body.lower():
        return _limit_text(body, limit)

    separator = "\n\n" if body else ""
    full_text = f"{body}{separator}{branding}"
    if len(full_text) <= limit:
        return full_text

    available = limit - len(separator) - len(branding)
    if available <= 0:
        return _limit_text(branding, limit)
    return f"{_limit_text(body, available).rstrip()}{separator}{branding}"


def _default_filename(media_type: str) -> str:
    return {
        "photo": "photo.jpg",
        "video": "video.mp4",
        "document": "document",
        "animation": "animation.gif",
    }.get(media_type, "media")
