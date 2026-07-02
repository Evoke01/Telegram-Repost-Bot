"""
Live test of custom_scrapers.py - tests Fragment.com and scammer.gg scrapers.
"""
import asyncio
import sys
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

sys.path.insert(0, ".")

from custom_scrapers import fetch_fragment_sales, fetch_scammer_gg_reports

async def main():
    print("=" * 60)
    print("Testing: Fragment.com scraper")
    print("=" * 60)
    items = await fetch_fragment_sales(category="fragment", min_ton=100.0, limit=5)
    if items:
        for i, item in enumerate(items):
            print(f"\n[{i+1}] {item.title}")
            print(f"     URL: {item.url}")
            print(f"     Summary: {item.summary[:120]}...")
    else:
        print("No items found (site may require session / the HTML structure may differ).")

    print("\n" + "=" * 60)
    print("Testing: scammer.gg scraper")
    print("=" * 60)
    items = await fetch_scammer_gg_reports(category="ogusers", min_usd=1_000.0, limit=5)
    if items:
        for i, item in enumerate(items):
            print(f"\n[{i+1}] {item.title}")
            print(f"     URL: {item.url}")
            print(f"     Summary: {item.summary[:120]}...")
    else:
        print("No items found (site renders client-side — scam data is loaded via JS).")


if __name__ == "__main__":
    asyncio.run(main())
