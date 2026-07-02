"""
Discover fragment.com's internal AJAX API endpoints.
The site is an SPA that makes POST requests with CSRF tokens — test those.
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

BASE = "https://fragment.com"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "X-Requested-With": "XMLHttpRequest",
    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    "Referer": "https://fragment.com/",
    "Origin": "https://fragment.com",
}


async def test_fragment_post(method: str, payload: dict):
    url = f"{BASE}/?{method}"
    print(f"\n  POST {url}")
    print(f"  Payload: {payload}")
    async with httpx.AsyncClient(timeout=10.0, headers=HEADERS, follow_redirects=True) as client:
        # First get the page to get cookies
        await client.get(BASE)
        
        form_data = "&".join(f"{k}={v}" for k, v in payload.items())
        resp = await client.post(url, content=form_data)
        print(f"  Status: {resp.status_code}")
        try:
            data = resp.json()
            print(f"  Response: {json.dumps(data, indent=2)[:500]}")
        except Exception:
            print(f"  Response (raw): {resp.text[:300]}")


async def main():
    print("Testing Fragment.com internal API endpoints...")

    # Test known fragment API methods
    test_cases = [
        ("auctions", {"type": "usernames", "filter": "sold", "sort": "price"}),
        ("auctions", {"type": "numbers", "filter": "sold", "sort": "price"}),
        ("auctions", {"type": "gifts", "filter": "sold", "sort": "price"}),
        ("search", {"query": "", "filter": "sold", "type": "usernames"}),
        ("getLastSales", {}),
    ]

    for method, payload in test_cases:
        await test_fragment_post(method, payload)
        await asyncio.sleep(1)


if __name__ == "__main__":
    asyncio.run(main())
