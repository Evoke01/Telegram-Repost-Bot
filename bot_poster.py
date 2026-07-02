import io
import re
from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup, InputFile


MAX_MESSAGE = 4096
MAX_CAPTION = 1024

# Shared premium emoji used as the JUST IN / BREAKING alert prefix.
# Must be rendered with parse_mode="HTML".
ALERT_EMOJI = '<tg-emoji emoji-id="5447644880824181073">⚡</tg-emoji>'

# Regex that matches any HTML tag (open, close, or self-closing)
_HTML_TAG_RE = re.compile(r"<[^>]*>")


class BotPoster:
    def __init__(self, token: str) -> None:
        self.bot = Bot(token)

    async def post(
        self,
        target_channel: str,
        text: str,
        image_url: str | None = None,
        image_bytes: bytes | None = None,
        source_url: str | None = None,
    ) -> None:
        reply_markup = None
        if source_url:
            keyboard = [[InlineKeyboardButton("📰 Read Full Article", url=source_url)]]
            reply_markup = InlineKeyboardMarkup(keyboard)

        if image_bytes:
            # Post branded image from raw bytes
            photo = InputFile(io.BytesIO(image_bytes), filename="news.jpg")
            await self.bot.send_photo(
                chat_id=target_channel,
                photo=photo,
                caption=_limit(text, MAX_CAPTION),
                parse_mode="HTML",
                reply_markup=reply_markup,
            )
            return

        if image_url:
            await self.bot.send_photo(
                chat_id=target_channel,
                photo=image_url,
                caption=_limit(text, MAX_CAPTION),
                parse_mode="HTML",
                reply_markup=reply_markup,
            )
            return

        await self.bot.send_message(
            chat_id=target_channel,
            text=_limit(text, MAX_MESSAGE),
            disable_web_page_preview=True,
            parse_mode="HTML",
            reply_markup=reply_markup,
        )



def _limit(text: str, limit: int) -> str:
    """Truncate *text* to *limit* characters without splitting an HTML tag.

    Naive slicing can cut inside a ``<tg-emoji …>`` or ``<b>`` tag which
    causes Telegram to reject the entire message.  We walk backwards from
    the candidate cut-point until we reach a position that is not inside
    any open tag.
    """
    body = text or ""
    if len(body) <= limit:
        return body

    suffix = "\n..."
    max_body = limit - len(suffix)
    if max_body <= 0:
        return suffix.lstrip()

    truncated = body[:max_body]

    # Walk backwards to avoid cutting inside an HTML tag.
    # A position is "inside a tag" when the last '<' after the cut point
    # has no matching '>' yet.
    for cut in range(len(truncated), 0, -1):
        candidate = truncated[:cut]
        # Count unmatched '<' — if zero we are outside any tag.
        open_count = candidate.count("<") - candidate.count(">")
        if open_count <= 0:
            return candidate.rstrip() + suffix

    # Fallback: return the suffix alone if we can't find a safe cut
    return suffix.lstrip()
