"""
One-off migration script to convert old comma-separated target_channel entries
into individual config rows per channel in Supabase.
"""

import asyncio
import sys
from datetime import datetime, timezone

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

sys.path.insert(0, ".")

from config_saas import load_saas_settings
from supabase_client import SupabaseRestClient


async def migrate_configs():
    settings = load_saas_settings()
    db = SupabaseRestClient(settings.supabase_url, settings.supabase_service_role_key)

    print("Fetching all automation configs...")
    configs = await db.select("automation_configs")

    print(f"Found {len(configs)} configs to check.")
    
    for config in configs:
        target_channel = config.get("target_channel")
        if not target_channel:
            continue
            
        channels = [c.strip() for c in target_channel.split(",") if c.strip()]
        
        # If there are multiple channels in one row, we need to split it
        if len(channels) > 1:
            print(f"Migrating user {config['telegram_user_id']} with channels {channels}")
            
            # Keep the first channel in the existing row
            first_channel = channels[0]
            await db.update(
                "automation_configs",
                {"id": config["id"]},
                {"target_channel": first_channel}
            )
            
            # Create new rows for the remaining channels
            for ch in channels[1:]:
                payload = {
                    "telegram_user_id": config["telegram_user_id"],
                    "target_channel": ch,
                    "category": config.get("category"),
                    "posts_per_day": config.get("posts_per_day", 3),
                    "branding_text": config.get("branding_text", ""),
                    "enabled": config.get("enabled", True),
                    "show_source": config.get("show_source", True),
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                }
                
                # We use insert because we know these channels don't have separate rows yet
                try:
                    await db.insert("automation_configs", payload)
                    print(f"  Inserted new config row for {ch}")
                except Exception as e:
                    print(f"  Error inserting config for {ch}: {e}")
                    
    print("Migration complete!")

if __name__ == "__main__":
    asyncio.run(migrate_configs())
