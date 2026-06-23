import sys
import os
sys.path.insert(0, r"c:\Users\EVOKE\Documents\GitHub\Telegram Repost Bot")

import asyncio
import traceback
from config_saas import load_saas_settings
from supabase_client import SupabaseRestClient
from admin_panel import AdminPanel

async def main():
    settings = load_saas_settings()
    db = SupabaseRestClient(settings.supabase_url, settings.supabase_service_role_key)
    
    panel = AdminPanel(settings, db)
    
    # User 13 (vEvoke, 1618396653) and User 7 (kaal_devv, 8739917094)
    for tg_id in [1618396653, 8739917094]:
        print(f"\nTesting _render_user_detail({tg_id})...")
        try:
            caption, kb = await panel._render_user_detail(tg_id)
            # Safely convert to ASCII with backslashreplace for safe printing on Windows CP1252
            safe_caption = caption.encode('ascii', 'backslashreplace').decode('ascii')
            print("SUCCESS! Output caption:")
            print(safe_caption)
            print("Keyboard markup (buttons):")
            for row in kb.inline_keyboard:
                row_strs = []
                for btn in row:
                    text = btn.text.encode('ascii', 'backslashreplace').decode('ascii')
                    cb_data = btn.callback_data.encode('ascii', 'backslashreplace').decode('ascii')
                    row_strs.append(f"Button(text={text}, callback_data={cb_data})")
                print("  [" + ", ".join(row_strs) + "]")
        except Exception as e:
            print("FAILED with exception:")
            traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(main())
