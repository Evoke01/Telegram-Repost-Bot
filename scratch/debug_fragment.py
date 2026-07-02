"""Debug: Print raw Fragment AJAX response to see actual HTML structure."""
import asyncio
import sys
sys.path.insert(0, ".")
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

import httpx

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "X-Requested-With": "XMLHttpRequest",
    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    "Referer": "https://fragment.com/",
    "Origin": "https://fragment.com",
}

async def main():
    async with httpx.AsyncClient(timeout=20.0, headers=HEADERS, follow_redirects=True) as client:
        await client.get("https://fragment.com")

        # Try different endpoints and payloads
        tests = [
            ("/?auctions", "type=usernames&filter=sold&sort=price"),
            ("/?auctions", "type=usernames&filter=sold&sort=price&offset=0"),
            ("/", "type=usernames&filter=sold&sort=price"),
            ("/?search", "query=&filter=sold&type=usernames&sort=price"),
        ]

        for url_path, payload in tests:
            url = f"https://fragment.com{url_path}"
            resp = await client.post(url, content=payload)
            data = resp.json()
            keys = list(data.keys())
            print(f"\nPOST {url_path} [{payload[:50]}]")
            print(f"  Keys: {keys}")
            print(f"  tonRate: {data.get('s', {}).get('tonRate', 'N/A') if isinstance(data.get('s'), dict) else 'N/A'}")
            
            # Print all string values > 200 chars
            for k, v in data.items():
                if isinstance(v, str) and len(v) > 200 and k != 'h':
                    print(f"  Key '{k}' ({len(v)} chars, first 500):")
                    print(f"    {v[:500]}")
                elif isinstance(v, str) and k != 'h':
                    print(f"  Key '{k}': {v[:200]}")

asyncio.run(main())

