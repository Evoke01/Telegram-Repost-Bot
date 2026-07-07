import asyncio
import sys
from config_saas import load_saas_settings
from supabase_client import SupabaseRestClient
from rewriter import GroqRewriter
from saas_worker import fetch_category_items, build_post_text, format_post_text, clean_gaps
from content_sources import fetch_news_image
from bot_poster import ALERT_EMOJI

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
        if config.get("target_channel") == "@fineclaimed":
            target_config = config
            break
    if not target_config:
        for config in configs:
            if "@fineclaimed" in (config.get("target_channel") or ""):
                target_config = config
                break
    if not target_config:
        for config in configs:
            if config.get("category"):
                target_config = config.copy()
                target_config["target_channel"] = "@fineclaimed"
                break

    if not target_config:
        print("❌ No config has a category set. Please configure this in the bot first.")
        return
        
    user_id = target_config["telegram_user_id"]
    channel = "@fineclaimed" # Force target channel to @fineclaimed as requested by user
    category = target_config["category"]
    branding_config = (target_config.get("branding_text") or "").strip()
    if branding_config.lower() in ("none", "empty"):
        branding = ""
    else:
        branding = branding_config or settings.default_branding_text
    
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

    # Try to find image from the news topic
    if not item.image_url:
        print("\nSearching for topic image...")
        found_image = await fetch_news_image(item.title, item.url)
        if found_image:
            print(f"Found image: {found_image}")
            # Inject image_url into item for later use - but item is frozen, so use a mutable approach
            # We'll store it as a regular variable
        else:
            print("No image found from article page either.")
            found_image = None
    else:
        found_image = item.image_url
    
    print("\nGenerating AI post content via Groq...")
    try:
        text = await build_post_text(GroqRewriter(settings.groq_api_key, settings.groq_model), item, branding)
    except Exception as exc:
        print(f"❌ AI Rewriter failed: {exc}")
        return

    text = format_post_text(text)

    # ── Apply branding (same as saas_worker) ──
    if branding and branding.lower() not in text.lower():
        if "<" in branding and ">" in branding:
            text = f"{text}\n\n{branding}"
        else:
            text = f"{text}\n\n<i>{branding}</i>"

    # Normalize spacing gaps
    text = clean_gaps(text)

    print("AI Rewriting complete. Caption preview:")
    print("="*60)
    print(text)
    print("="*60)
        
    print("\nPosting to Telegram via direct HTTP API (with image branding)...")
    try:
        import httpx
        import json
        from image_brand import brand_image_bytes

        # ── Build inline source button (same as bot_poster) ──
        reply_markup = json.dumps({
            "inline_keyboard": [[
                {"text": "📰 Read Full Article", "url": item.url}
            ]]
        })

        base_url = f"https://api.telegram.org/bot{settings.platform_bot_token}"

        wants_watermark = branding.lower() not in ("none", "empty")
        if found_image and wants_watermark:
            # Download image and apply watermark
            print(f"  Downloading image for branding...")
            async with httpx.AsyncClient(timeout=15) as client:
                img_resp = await client.get(found_image, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"})
            if img_resp.status_code < 400:
                import re
                clean_channel = re.sub(r"<[^>]*>", "", channel).strip()
                print(f"  Applying watermark: '{clean_channel}'...")
                if clean_channel:
                    branded = brand_image_bytes(img_resp.content, clean_channel)
                else:
                    branded = img_resp.content
                print(f"  Branded image size: {len(branded):,} bytes")

                url = f"{base_url}/sendPhoto"
                files = {"photo": ("news.jpg", branded, "image/jpeg")}
                data = {
                    "chat_id": channel,
                    "caption": text,
                    "parse_mode": "HTML",
                    "reply_markup": reply_markup,
                }
                async with httpx.AsyncClient(timeout=30.0) as client:
                    resp = await client.post(url, data=data, files=files)
            else:
                print(f"  ⚠ Image download failed ({img_resp.status_code}), falling back to URL")
                url = f"{base_url}/sendPhoto"
                payload = {
                    "chat_id": channel,
                    "photo": found_image,
                    "caption": text,
                    "parse_mode": "HTML",
                    "reply_markup": reply_markup,
                }
                async with httpx.AsyncClient(timeout=30.0) as client:
                    resp = await client.post(url, json=payload)
        elif found_image:
            url = f"{base_url}/sendPhoto"
            payload = {
                "chat_id": channel,
                "photo": found_image,
                "caption": text,
                "parse_mode": "HTML",
                "reply_markup": reply_markup,
            }
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(url, json=payload)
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
            print("✅ Success! Branded post delivered to your channel.")
        else:
            print(f"❌ Telegram API returned error: {resp.status_code} - {resp.text}")
    except Exception as exc:
        import traceback
        print("❌ Telegram posting failed:")
        traceback.print_exc()

if __name__ == "__main__":
    # Force UTF-8 output
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    asyncio.run(main())
