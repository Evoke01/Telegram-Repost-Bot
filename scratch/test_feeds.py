"""
Test 2: Direct RSS feeds + HN Algolia API
Tests what actually works for OGUsers, Fragment/TON, and X/Twitter content.
"""
import asyncio
import sys
import xml.etree.ElementTree as ET
import hashlib
import html
import httpx

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

HEADERS = {"User-Agent": "TelegramRepostBot/1.0"}


# ── Direct RSS Test ─────────────────────────────────────────────

async def test_rss(name: str, url: str):
    print(f"\n  [{name}] => {url}")
    async with httpx.AsyncClient(timeout=15.0, headers=HEADERS, follow_redirects=True) as client:
        resp = await client.get(url)
        if resp.status_code >= 400:
            print(f"    FAILED {resp.status_code}")
            return
        try:
            root = ET.fromstring(resp.text)
            items = root.findall(".//item")[:3]
            print(f"    OK - {len(items)} items")
            for item in items:
                title_el = item.find("title")
                link_el = item.find("link")
                desc_el = item.find("description")
                title = (title_el.text or "").strip() if title_el is not None else ""
                link = (link_el.text or "").strip() if link_el is not None else ""
                desc = (desc_el.text or "")[:100] if desc_el is not None else ""
                print(f"      - {title[:70]}")
                print(f"        {link}")
        except ET.ParseError as e:
            print(f"    XML Parse Error: {e}")


# ── Hacker News Algolia API ──────────────────────────────────────

async def test_hn_algolia(query: str, label: str):
    url = f"https://hn.algolia.com/api/v1/search_by_date?query={query}&tags=story&hitsPerPage=5"
    print(f"\n  [HN: {label}]")
    async with httpx.AsyncClient(timeout=10.0, headers=HEADERS) as client:
        resp = await client.get(url)
        if resp.status_code != 200:
            print(f"    FAILED {resp.status_code}")
            return
        hits = resp.json().get("hits", [])
        print(f"    OK - {len(hits)} hits")
        for i, hit in enumerate(hits[:3]):
            print(f"    [{i+1}] {(hit.get('title') or '')[:70]}")
            print(f"         {hit.get('url') or 'https://news.ycombinator.com/item?id=' + str(hit.get('objectID',''))}")


# ── GNews API (Free, 100 req/day, no card) ─────────────────────

async def test_gnews(query: str, label: str, api_key: str | None = None):
    """GNews free tier: 100 req/day, no payment card required."""
    if not api_key:
        print(f"\n  [GNews: {label}] - skipped (no key)")
        return
    url = f"https://gnews.io/api/v4/search?q={query}&lang=en&max=5&token={api_key}"
    print(f"\n  [GNews: {label}]")
    async with httpx.AsyncClient(timeout=10.0, headers=HEADERS) as client:
        resp = await client.get(url)
        if resp.status_code != 200:
            print(f"    FAILED {resp.status_code}")
            return
        articles = resp.json().get("articles", [])
        print(f"    OK - {len(articles)} articles")
        for a in articles[:3]:
            print(f"      - {a.get('title', '')[:70]}")


async def main():
    print("=" * 60)
    print("TEST: Direct RSS Feeds (what content_sources.py already uses)")
    print("=" * 60)

    print("\n--- Cybersecurity / OGUsers-relevant ---")
    await test_rss("BleepingComputer", "https://www.bleepingcomputer.com/feed/")
    await test_rss("Krebs on Security", "https://krebsonsecurity.com/feed/")
    await test_rss("DataBreaches.net", "https://www.databreaches.net/feed/")
    await test_rss("The Hacker News", "https://feeds.feedburner.com/TheHackersNews")
    await test_rss("DarkReading", "https://www.darkreading.com/rss/all.xml")

    print("\n--- TON / Fragment / Telegram ---")
    await test_rss("CoinDesk", "https://www.coindesk.com/arc/outboundfeeds/rss/")
    await test_rss("CoinTelegraph All", "https://cointelegraph.com/rss")
    await test_rss("The Block", "https://www.theblock.co/rss.xml")
    await test_rss("Decrypt", "https://decrypt.co/feed")

    print("\n--- Twitter/X News ---")
    await test_rss("TechCrunch", "https://techcrunch.com/feed/")
    await test_rss("The Verge", "https://www.theverge.com/rss/index.xml")
    await test_rss("Wired", "https://www.wired.com/feed/rss")

    print("\n")
    print("=" * 60)
    print("TEST: Hacker News Algolia (Free, no auth)")
    print("=" * 60)
    await test_hn_algolia("OGUsers account stolen hacked", "OGUsers")
    await test_hn_algolia("Fragment.com TON Telegram username", "Fragment/TON")
    await test_hn_algolia("Twitter X site:news.ycombinator.com", "Twitter/X")
    await test_hn_algolia("cybercrime social media account", "Cybercrime accounts")


if __name__ == "__main__":
    asyncio.run(main())
