import io
import re
from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup, InputFile


MAX_MESSAGE = 4096
MAX_CAPTION = 1024

# Shared premium emoji used as the JUST IN / BREAKING alert prefix.
# Must be rendered with parse_mode="HTML".
ALERT_EMOJI = '<tg-emoji emoji-id="5472267631979405211">⚡</tg-emoji>'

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
    """Truncate *text* to *limit* characters without splitting an HTML tag,
    and ensuring any opened HTML tags are properly closed.
    """
    import re
    body = text or ""
    if len(body) <= limit:
        return body

    suffix = "\n..."
    max_body = limit - len(suffix)
    if max_body <= 0:
        return suffix.lstrip()

    truncated = body[:max_body]

    # Walk backwards to avoid cutting inside an HTML tag definition.
    for cut in range(len(truncated), 0, -1):
        candidate = truncated[:cut]
        # Count unmatched '<' — if zero we are outside any tag definition.
        open_count = candidate.count("<") - candidate.count(">")
        if open_count <= 0:
            # We are not cutting inside `<...`
            # Now find all tags and close the unclosed ones.
            tags = re.findall(r"<(/?[a-zA-Z0-9-]+)[^>]*>", candidate)
            open_tags = []
            for tag in tags:
                if tag.startswith("/"):
                    if open_tags and open_tags[-1] == tag[1:]:
                        open_tags.pop()
                else:
                    open_tags.append(tag)
            
            closing_tags = "".join(f"</{tag}>" for tag in reversed(open_tags))
            return candidate.rstrip() + suffix + closing_tags

    # Fallback: return the suffix alone if we can't find a safe cut
    return suffix.lstrip()

