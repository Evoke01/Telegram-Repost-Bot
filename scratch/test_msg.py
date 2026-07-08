import asyncio, sys
sys.path.insert(0, ".")
from config_saas import load_saas_settings
from telegram import Bot
from datetime import datetime, timezone
from supabase_client import SupabaseRestClient

async def main():
    settings = load_saas_settings()
    db = SupabaseRestClient(settings.supabase_url, settings.supabase_service_role_key)
    bot = Bot(settings.platform_bot_token)

    # Check for active promo code
    promo_line = ""
    try:
        promos = await db.select("promo_codes")
        now_dt = datetime.now(timezone.utc)
        for p in promos:
            if p.get("uses_count", 0) >= p.get("max_uses", 0):
                continue
            if p.get("expires_at"):
                exp = datetime.fromisoformat(p["expires_at"].replace("Z", "+00:00"))
                if exp < now_dt:
                    continue
            promo_line = (
                f"\n\n🎟️ Use promo code <b>{p['code']}</b> to get "
                f"{p['days_grant']} days of {p['plan_code'].upper()} plan!"
            )
            break
    except Exception as e:
        print(f"Promo check error: {e}")

    uid = 1618396653
    msg = (
        "👋 <b>Your automation is active but you haven't set a target channel yet!</b>\n\n"
        "To start posting news automatically:\n"
        "1. Add this bot as admin to your Telegram channel\n"
        "2. Reply with <code>/setchannel @yourchannel</code> in our chat\n\n"
        "Your config is ready to go — just pick a channel and we'll handle the rest!"
    )
    if promo_line:
        msg += promo_line

    await bot.send_message(chat_id=uid, text=msg, parse_mode="HTML")
    print("Reminder sent!")
    if not promo_line:
        print("(No active promo codes available)")

asyncio.run(main())
