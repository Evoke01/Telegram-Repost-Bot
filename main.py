import asyncio
from typing import Any

from config import load_settings
from dedupe import DuplicateStore, message_fingerprint
from filters import clean_text, extract_keywords, is_promo_post
from logger import logger
from poster import Poster
from rewriter import GroqRewriter


def _media_kind(message: Any) -> str | None:
    from telethon.tl.types import (
        DocumentAttributeAnimated,
        DocumentAttributeSticker,
        MessageMediaPoll,
    )

    if isinstance(getattr(message, "media", None), MessageMediaPoll):
        return "poll"

    if getattr(message, "sticker", None):
        return "sticker"

    document = getattr(message, "document", None)
    attributes = getattr(document, "attributes", []) if document else []
    if any(isinstance(attribute, DocumentAttributeSticker) for attribute in attributes):
        return "sticker"

    if getattr(message, "photo", None):
        return "photo"

    if getattr(message, "gif", None) or any(
        isinstance(attribute, DocumentAttributeAnimated) for attribute in attributes
    ):
        return "animation"

    if getattr(message, "video", None):
        return "video"

    if document:
        return "document"

    return None


def _document_filename(message: Any) -> str:
    from telethon.tl.types import DocumentAttributeFilename

    document = getattr(message, "document", None)
    attributes = getattr(document, "attributes", []) if document else []
    for attribute in attributes:
        if isinstance(attribute, DocumentAttributeFilename):
            return attribute.file_name
    return "document"


async def _download_media(message: Any) -> bytes | None:
    try:
        data = await message.download_media(file=bytes)
        if isinstance(data, bytes):
            return data
        logger.warning("Media download returned unsupported value: %s", type(data))
    except Exception:
        logger.exception("Media download failed")
    return None


def _message_text(message: Any) -> str:
    return (getattr(message, "message", None) or getattr(message, "raw_text", None) or "").strip()


def _forwarded_origin_key(message: Any) -> str | None:
    fwd_from = getattr(message, "fwd_from", None)
    if not fwd_from:
        return None

    from_id = getattr(fwd_from, "from_id", None)
    channel_post = getattr(fwd_from, "channel_post", None)
    if from_id:
        channel_id = getattr(from_id, "channel_id", None)
        if channel_id:
            return f"channel:{channel_id}:{channel_post or ''}"
        user_id = getattr(from_id, "user_id", None)
        if user_id:
            return f"user:{user_id}:{channel_post or ''}"

    from_name = getattr(fwd_from, "from_name", None)
    if from_name:
        return f"hidden:{from_name}:{channel_post or ''}"
    return "unknown-forward"


async def _can_access_forward_origin(client: Any, message: Any) -> bool:
    fwd_from = getattr(message, "fwd_from", None)
    if not fwd_from:
        return True

    from_id = getattr(fwd_from, "from_id", None)
    if not from_id:
        logger.info("Skipping forwarded post because original source is hidden")
        return False

    try:
        from telethon.functions.channels import GetParticipantRequest
        from telethon.tl.types import PeerChannel

        if not isinstance(from_id, PeerChannel):
            logger.info("Skipping forwarded post because original source is not a channel")
            return False

        entity = await client.get_entity(from_id)
        await client(GetParticipantRequest(entity, "me"))
        return True
    except Exception:
        logger.info("Skipping forwarded post because user is not in original channel")
        return False


async def _rewrite_or_skip(
    raw_text: str,
    source_label: str,
    rewriter: GroqRewriter,
) -> str | None:
    if is_promo_post(raw_text):
        logger.info("Skipping promo post from %s", source_label)
        return None

    cleaned_text = clean_text(raw_text)
    if not cleaned_text:
        logger.info("Skipping post from %s because no useful text remains", source_label)
        return None

    keywords = extract_keywords(cleaned_text)
    if keywords:
        logger.info("Post keywords from %s: %s", source_label, ", ".join(keywords))

    rewritten = await rewriter.rewrite_text(cleaned_text)
    if rewritten is None:
        logger.info("Skipping post from %s because AI returned SKIP", source_label)
    return rewritten


async def _post_single_message(
    message: Any,
    source_label: str,
    client: Any,
    poster: Poster,
    rewriter: GroqRewriter,
    duplicate_store: DuplicateStore,
) -> None:
    media_kind = _media_kind(message)
    raw_text = _message_text(message)
    forwarded_origin = _forwarded_origin_key(message)
    logger.info(
        "New message detected from %s; message_id=%s media_type=%s",
        source_label,
        getattr(message, "id", "unknown"),
        media_kind or "text",
    )

    if media_kind in {"poll", "sticker"}:
        logger.info("Skipping unsupported media type: %s", media_kind)
        return

    if forwarded_origin and not await _can_access_forward_origin(client, message):
        return

    if media_kind and not raw_text:
        logger.info("Skipping no-caption media from %s", source_label)
        return

    fingerprint = message_fingerprint(raw_text, media_kind, forwarded_origin)
    if duplicate_store.seen(fingerprint):
        logger.info("Skipping duplicate post from %s", source_label)
        return

    rewritten = await _rewrite_or_skip(raw_text, source_label, rewriter)
    if not rewritten:
        return

    duplicate_store.mark_seen(fingerprint)

    if not media_kind:
        await poster.post_text(rewritten)
        return

    media_bytes = await _download_media(message)
    if media_bytes is None:
        logger.warning("Posting text only because media download failed")
        await poster.post_text(rewritten)
        return

    if media_kind == "photo":
        await poster.post_photo(media_bytes, rewritten)
    elif media_kind == "video":
        await poster.post_video(media_bytes, rewritten)
    elif media_kind == "document":
        await poster.post_document(media_bytes, rewritten, _document_filename(message))
    elif media_kind == "animation":
        await poster.post_animation(media_bytes, rewritten)
    else:
        logger.info("Unsupported media type after filtering: %s", media_kind)
        await poster.post_text(rewritten)


async def _post_album(
    messages: list[Any],
    source_label: str,
    client: Any,
    poster: Poster,
    rewriter: GroqRewriter,
    duplicate_store: DuplicateStore,
) -> None:
    first_message = messages[0]
    raw_text = next((_message_text(message) for message in messages if _message_text(message)), "")
    grouped_id = getattr(first_message, "grouped_id", "unknown")
    forwarded_origin = _forwarded_origin_key(first_message)
    logger.info(
        "Album detected from %s; grouped_id=%s item_count=%s",
        source_label,
        grouped_id,
        len(messages),
    )

    if not raw_text:
        logger.info("Skipping no-caption album from %s", source_label)
        return

    if forwarded_origin and not await _can_access_forward_origin(client, first_message):
        return

    fingerprint = message_fingerprint(
        raw_text,
        "album",
        forwarded_origin,
        [len(messages)],
    )
    if duplicate_store.seen(fingerprint):
        logger.info("Skipping duplicate album from %s", source_label)
        return

    rewritten = await _rewrite_or_skip(raw_text, source_label, rewriter)
    if not rewritten:
        return

    duplicate_store.mark_seen(fingerprint)

    media_list: list[dict[str, Any]] = []
    for message in messages:
        media_kind = _media_kind(message)
        if media_kind in {"poll", "sticker", "animation", None}:
            logger.info("Skipping unsupported album item media type: %s", media_kind)
            continue

        media_bytes = await _download_media(message)
        if media_bytes is None:
            continue

        media_list.append(
            {
                "type": media_kind,
                "data": media_bytes,
                "filename": _document_filename(message)
                if media_kind == "document"
                else None,
            }
        )

    if media_list:
        await poster.post_media_group(media_list, rewritten)
    else:
        logger.warning("Posting album text only because no album media downloaded")
        await poster.post_text(rewritten)


async def main() -> None:
    from telethon import TelegramClient, events
    from telethon.sessions import StringSession

    settings = load_settings()
    rewriter = GroqRewriter(
        api_key=settings.groq_api_key,
        model=settings.groq_model,
        retries=settings.groq_retries,
        retry_delay_seconds=settings.groq_retry_delay_seconds,
    )
    client = TelegramClient(
        StringSession(settings.telethon_string_session),
        settings.api_id,
        settings.api_hash,
    )
    poster = Poster(
        client,
        settings.target_channel,
        post_delay_seconds=settings.post_delay_seconds,
        flood_wait_fallback_seconds=settings.flood_wait_fallback_seconds,
        branding_text=settings.branding_text,
    )
    duplicate_store = DuplicateStore(settings.dedupe_db_path)

    logger.info(
        "Bot starting; monitoring %s; target=%s",
        ", ".join(settings.source_channels),
        settings.target_channel,
    )

    async with client:
        @client.on(events.Album(chats=settings.source_channels))
        async def album_handler(event: Any) -> None:
            source_label = str(getattr(event, "chat_id", "unknown"))
            try:
                await _post_album(
                    list(event.messages),
                    source_label,
                    client,
                    poster,
                    rewriter,
                    duplicate_store,
                )
            except Exception:
                logger.exception("Unhandled album processing error")

        @client.on(events.NewMessage(chats=settings.source_channels))
        async def message_handler(event: Any) -> None:
            message = event.message
            if getattr(message, "grouped_id", None):
                return
            source_label = str(getattr(event, "chat_id", "unknown"))
            try:
                await _post_single_message(
                    message,
                    source_label,
                    client,
                    poster,
                    rewriter,
                    duplicate_store,
                )
            except Exception:
                logger.exception("Unhandled message processing error")

        logger.info("Bot started and waiting for new Telegram posts")
        await client.run_until_disconnected()


if __name__ == "__main__":
    asyncio.run(main())
