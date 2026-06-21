from telegram import Bot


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
    ) -> None:
        if image_url:
            await self.bot.send_photo(
                chat_id=target_channel,
                photo=image_url,
                caption=_limit(text, MAX_CAPTION),
            )
            return

        await self.bot.send_message(
            chat_id=target_channel,
            text=_limit(text, MAX_MESSAGE),
            disable_web_page_preview=True,
        )


def _limit(text: str, limit: int) -> str:
    if len(text or "") <= limit:
        return text or ""
    return (text or "")[: limit - 4].rstrip() + "\n..."
