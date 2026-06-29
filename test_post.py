import asyncio
import sys
from config_saas import load_saas_settings
from supabase_client import SupabaseRestClient
from rewriter import GroqRewriter
from saas_worker import fetch_category_items, build_post_text

ALERT_EMOJI = '<tg-emoji emoji-id="5447644880824181073">⚡</tg-emoji>'

async def main():
    print("Loading settings...")
    settings = load_saas_settings()
    db = SupabaseRestClient(settings.supabase_url, settings.supabase_service_role_key)
    
    print("Checking database for automation configs...")
    configs = await db.select("automation_configs")
    if not configs:
        print("❌ No automation configs found. Make sure you set up a channel in the bot first!")
        return
        
    target_config = None
    for config in configs:
        if config.get("target_channel") and config.get("category"):
            target_config = config
            break
            
    if not target_config:
        print("❌ No config has both a channel and a category set. Please configure this in the bot first.")
        return
        
    user_id = target_config["telegram_user_id"]
    channel = target_config["target_channel"]
    category = target_config["category"]
    branding = target_config.get("branding_text") or settings.default_branding_text
    
    print(f"Found active configuration:")
    print(f"  · User ID:        {user_id}")
    print(f"  · Target Channel: {channel}")
    print(f"  · Category:       {category}")
    print(f"  · Branding:       {branding or 'None'}")
    
    print("\nFetching latest feed item...")
    feeds = settings.category_feeds.get(category, [])
    if not feeds:
        print(f"❌ No feeds configured for category: {category}")
        return
        
    items = await fetch_category_items(category, feeds, limit=3)
    if not items:
        print("❌ Failed to fetch any items from feeds.")
        return
        
    item = items[0]
    print(f"Fetched post: '{item.title}'")
    print(f"Source URL: {item.url}")
    print(f"Image URL: {item.image_url or 'None'}")
    
    print("\nGenerating AI post content via Groq...")
    try:
        text = await build_post_text(GroqRewriter(settings.groq_api_key, settings.groq_model), item, branding)
    except Exception as exc:
        print(f"❌ AI Rewriter failed: {exc}")
        return

    # ── Apply premium emoji + bold prefix (same as saas_worker) ──
    if text.startswith("JUST IN:"):
        text = f"{ALERT_EMOJI} <b>JUST IN:</b> " + text[8:].strip()
    elif text.startswith("BREAKING:"):
        text = f"{ALERT_EMOJI} <b>BREAKING:</b> " + text[9:].strip()

    # ── Apply branding (same as saas_worker) ──
    if branding and branding.lower() not in text.lower():
        if "<" in branding and ">" in branding:
            text = f"{text}\n\n{branding}"
        else:
            text = f"{text}\n\n<i>{branding}</i>"

    print("AI Rewriting complete. Caption preview:")
    print("="*60)
    print(text)
    print("="*60)
        
    print("\nPosting to Telegram via direct HTTP API...")
    try:
        import httpx
        import json

        # ── Build inline source button (same as bot_poster) ──
        reply_markup = json.dumps({
            "inline_keyboard": [[
                {"text": "📰 Read Full Article", "url": item.url}
            ]]
        })

        base_url = f"https://api.telegram.org/bot{settings.platform_bot_token}"
        if item.image_url:
            url = f"{base_url}/sendPhoto"
            payload = {
                "chat_id": channel,
                "photo": item.image_url,
                "caption": text,
                "parse_mode": "HTML",
                "reply_markup": reply_markup,
            }
        else:
            url = f"{base_url}/sendMessage"
            payload = {
                "chat_id": channel,
                "text": text,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
                "reply_markup": reply_markup,
            }
            
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(url, json=payload)
            if resp.status_code == 200:
                print("✅ Success! Post delivered to your channel.")
            else:
                print(f"❌ Telegram API returned error: {resp.status_code} - {resp.text}")
    except Exception as exc:
        print(f"❌ Telegram posting failed: {exc}")

if __name__ == "__main__":
    # Force UTF-8 output
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    asyncio.run(main())
