import asyncio
import os

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    def load_dotenv() -> None:
        return None


async def main() -> None:
    from telethon import TelegramClient
    from telethon.sessions import StringSession

    load_dotenv()
    api_id = int(os.environ["API_ID"])
    api_hash = os.environ["API_HASH"]

    client = TelegramClient(StringSession(), api_id, api_hash)
    async with client:
        print("\nTELETHON_STRING_SESSION:")
        print(client.session.save())
        print("\nAdd this value to your .env and Render environment variables.")


if __name__ == "__main__":
    asyncio.run(main())
