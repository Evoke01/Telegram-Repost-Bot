"""
Test multiple free news APIs for OGUsers, Fragment/TON, and X/Twitter coverage.
APIs tested:
 - Hacker News Algolia search (free, no auth needed)
 - CryptoCompare News API (free, no auth needed)
 - RSS2JSON (converts any RSS to JSON)
"""
import asyncio
import sys
import httpx

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

HEADERS = {"User-Agent": "TelegramRepostBot/1.0"}


async def test_hackernews(query: str):
    """Hacker News Algolia search - completely free, no key needed."""
    url = f"https://hn.algolia.com/api/v1/search?query={query}&tags=story&hitsPerPage=5"
    print(f"\n--- HN Search: {query} ---")
    async with httpx.AsyncClient(timeout=10.0, headers=HEADERS) as client:
        resp = await client.get(url)
        if resp.status_code != 200:
            print(f"FAILED {resp.status_code}")
            return
        hits = resp.json().get("hits", [])
        print(f"Found {len(hits)} results")
        for i, hit in enumerate(hits[:3]):
            print(f"  [{i+1}] {hit.get('title')}")
            print(f"       URL: {hit.get('url')}")
            print(f"       Comments: {hit.get('num_comments', 0)}")


async def test_cryptocompare_news(category: str):
    """CryptoCompare news - completely free, no key needed."""
    url = f"https://min-api.cryptocompare.com/data/v2/news/?lang=EN&categories={category}"
    print(f"\n--- CryptoCompare News: {category} ---")
    async with httpx.AsyncClient(timeout=10.0, headers=HEADERS) as client:
        resp = await client.get(url)
        if resp.status_code != 200:
            print(f"FAILED {resp.status_code}")
            return
        articles = resp.json().get("Data", [])
        print(f"Found {len(articles)} articles")
        for i, art in enumerate(articles[:3]):
            print(f"  [{i+1}] {art.get('title')}")
            print(f"       Source: {art.get('source')}")
            print(f"       URL: {art.get('url')}")
            print(f"       Body snippet: {art.get('body', '')[:120]}...")
            print(f"       Image: {art.get('imageurl', 'None')}")


async def test_rss_feed(name: str, rss_url: str):
    """Test RSS2JSON free tier to convert RSS to JSON (250 reqs/day free)."""
    url = f"https://api.rss2json.com/v1/api.json?rss_url={rss_url}&count=5"
    print(f"\n--- RSS2JSON: {name} ---")
    async with httpx.AsyncClient(timeout=15.0, headers=HEADERS) as client:
        resp = await client.get(url)
        if resp.status_code != 200:
            print(f"FAILED {resp.status_code}")
            return
        data = resp.json()
        status = data.get("status")
        if status != "ok":
            print(f"API error: {status} - {data.get('message', '')}")
            return
        items = data.get("items", [])
        print(f"Found {len(items)} items")
        for i, item in enumerate(items[:3]):
            print(f"  [{i+1}] {item.get('title')}")
            print(f"       URL: {item.get('link')}")
            desc = (item.get("description") or "")[:120]
            print(f"       Desc: {desc}...")
            print(f"       Image: {item.get('enclosure', {}).get('link', 'None')}")


async def main():
    print("=" * 60)
    print("Testing: Hacker News Algolia Search API")
    print("=" * 60)
    await test_hackernews("OGUsers hacked account stolen")
    await test_hackernews("Fragment.com Telegram TON auction")
    await test_hackernews("Twitter X Elon Musk")

    print("\n" + "=" * 60)
    print("Testing: CryptoCompare News API (Crypto/TON)")
    print("=" * 60)
    await test_cryptocompare_news("TON")
    await test_cryptocompare_news("Telegram")
    await test_cryptocompare_news("Blockchain")

    print("\n" + "=" * 60)
    print("Testing: RSS2JSON with known cybersecurity / hacking feeds")
    print("=" * 60)
    await test_rss_feed("Hacker News (Top)",
                        "https://news.ycombinator.com/rss")
    await test_rss_feed("BleepingComputer",
                        "https://www.bleepingcomputer.com/feed/")
    await test_rss_feed("Krebs on Security",
                        "https://krebsonsecurity.com/feed/")
    await test_rss_feed("CoinTelegraph",
                        "https://cointelegraph.com/rss")


if __name__ == "__main__":
    asyncio.run(main())
