import asyncio

from config_saas import load_saas_settings
from logger import logger
from management_bot import ManagementBot
from saas_worker import payment_loop, post_loop, reminder_loop
from supabase_client import SupabaseRestClient


async def main() -> None:
    settings = load_saas_settings()
    db = SupabaseRestClient(settings.supabase_url, settings.supabase_service_role_key)
    management_bot = ManagementBot(settings, db).build_application()

    logger.info("Starting SaaS management bot and background workers")
    await management_bot.initialize()
    await management_bot.start()
    await management_bot.updater.start_polling()

    worker_tasks = [
        asyncio.create_task(payment_loop(settings, db)),
        asyncio.create_task(post_loop(settings, db)),
        asyncio.create_task(reminder_loop(settings, db)),
    ]
    try:
        await asyncio.Event().wait()
    finally:
        for task in worker_tasks:
            task.cancel()
        await management_bot.updater.stop()
        await management_bot.stop()
        await management_bot.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
