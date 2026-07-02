"""
Live multi-category test - fetches and posts real news from ogusers + fragment feeds to @fineclaimed.
"""
import asyncio
import sys
import httpx
import json

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

from config_saas import load_saas_settings
from supabase_client import SupabaseRestClient
from content_sources import fetch_category_items
from rewriter import MultiAIRewriter, enforce_just_in_prefix
from saas_worker import format_post_text, clean_gaps
from bot_poster import ALERT_EMOJI

TARGET_CHANNEL = "@fineclaimed"


async def fetch_and_post(settings, category: str, feeds: list[str]):
    print(f"\n{'='*60}")
    print(f"Category: {category.upper()}")
    print(f"{'='*60}")

    items = await fetch_category_items(category, feeds, limit=15)
    print(f"Fetched {len(items)} items from feeds.")

    if not items:
        print("No items found.")
        return

    rewriter = MultiAIRewriter(
        groq_api_key=settings.groq_api_key,
        groq_model=settings.groq_model,
        mistral_api_key=settings.mistral_api_key,
        gemini_api_key=settings.google_ai_api_key,
    )

    # Try each item until we find one the AI doesn't SKIP
    for item in items:
        print(f"\nTrying: '{item.title}'")
        base_text = f"{item.title}\n\n{item.summary}".strip()
        rewritten = await rewriter.rewrite_text(base_text, category=category)

        if rewritten is None:
            print("  -> AI SKIPPED this item.")
            continue

        text = enforce_just_in_prefix(rewritten)
        text = format_post_text(text)

        branding = "Follow @FineClaim to stay updated."
        if branding.lower() not in text.lower():
            text = f"{text}\n\n<i>{branding}</i>"
        text = clean_gaps(text)

        print(f"\n  Caption preview:")
        print("  " + "-" * 56)
        for line in text.splitlines():
            print(f"  {line}")
        print("  " + "-" * 56)
        print(f"  Source: {item.url}")
        print(f"  Image:  {item.image_url or 'None'}")

        print(f"\nPosting to {TARGET_CHANNEL}...")
        base_url = f"https://api.telegram.org/bot{settings.platform_bot_token}"
        reply_markup = json.dumps({
            "inline_keyboard": [[{"text": "📰 Read Full Article", "url": item.url}]]
        })

        async with httpx.AsyncClient(timeout=30.0) as client:
            if item.image_url:
                payload = {
                    "chat_id": TARGET_CHANNEL,
                    "photo": item.image_url,
                    "caption": text,
                    "parse_mode": "HTML",
                    "reply_markup": reply_markup,
                }
                resp = await client.post(f"{base_url}/sendPhoto", json=payload)
            else:
                payload = {
                    "chat_id": TARGET_CHANNEL,
                    "text": text,
                    "parse_mode": "HTML",
                    "disable_web_page_preview": True,
                    "reply_markup": reply_markup,
                }
                resp = await client.post(f"{base_url}/sendMessage", json=payload)

            if resp.status_code == 200:
                print(f"  SUCCESS! Post delivered to {TARGET_CHANNEL}.")
                return
            else:
                err = resp.json()
                print(f"  FAILED {resp.status_code}: {err.get('description', resp.text[:200])}")
                return


async def main():
    print("Loading settings...")
    settings = load_saas_settings()

    from config_saas import DEFAULT_CATEGORY_FEEDS

    # Test 1: ogusers category
    await fetch_and_post(
        settings,
        category="ogusers",
        feeds=DEFAULT_CATEGORY_FEEDS["ogusers"]
    )

    await asyncio.sleep(3)

    # Test 2: fragment category
    await fetch_and_post(
        settings,
        category="fragment",
        feeds=DEFAULT_CATEGORY_FEEDS["fragment"]
    )


if __name__ == "__main__":
    asyncio.run(main())
