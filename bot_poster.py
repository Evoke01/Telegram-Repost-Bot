from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup


MAX_MESSAGE = 4096
MAX_CAPTION = 1024


class BotPoster:
    def __init__(self, token: str) -> None:
        self.bot = Bot(token)

    async def post(
        self,
        target_channel: str,
        text: str,
        image_url: str | None = None,
        source_url: str | None = None,
    ) -> None:
        reply_markup = None
        if source_url:
            keyboard = [[InlineKeyboardButton("📰 Read Full Article", url=source_url)]]
            reply_markup = InlineKeyboardMarkup(keyboard)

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
    if len(text or "") <= limit:
        return text or ""
    return (text or "")[: limit - 4].rstrip() + "\n..."
