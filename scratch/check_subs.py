import asyncio, sys
sys.path.insert(0, ".")
from config_saas import load_saas_settings
from supabase_client import SupabaseRestClient

async def check():
    settings = load_saas_settings()
    db = SupabaseRestClient(settings.supabase_url, settings.supabase_service_role_key)
    configs = await db.select("automation_configs", {"enabled": True})
    print("Active subscriber configs:", len(configs))
    for c in configs:
        print("  - User {}: channel={}, category={}".format(
            c.get("telegram_user_id"), c.get("target_channel"), c.get("category")
        ))

asyncio.run(check())
