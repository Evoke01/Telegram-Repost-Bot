import asyncio
import httpx
import json
import sys

# Force UTF-8 output on Windows
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

async def test_reddit_search(query: str):
    url = f"https://www.reddit.com/search.json?q={query}&sort=new&limit=5"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) TelegramRepostBot/1.0"
    }
    
    print(f"Fetching Reddit search for: {query}")
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(url, headers=headers)
        if resp.status_code != 200:
            print(f"FAILED: {resp.status_code} - {resp.text[:300]}")
            return
            
        data = resp.json()
        children = data.get("data", {}).get("children", [])
        print(f"Found {len(children)} items.")
        for idx, child in enumerate(children):
            post = child.get("data", {})
            title = post.get("title")
            selftext = post.get("selftext", "")
            post_url = post.get("url")
            permalink = post.get("permalink")
            reddit_url = f"https://www.reddit.com{permalink}"
            
            print(f"\n[{idx+1}] Title: {title}")
            print(f"    URL: {post_url}")
            print(f"    Reddit URL: {reddit_url}")
            print(f"    Summary Snippet: {selftext[:150]}...")

async def test_subreddit(subreddit: str):
    url = f"https://www.reddit.com/r/{subreddit}/new.json?limit=5"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) TelegramRepostBot/1.0"
    }
    
    print(f"Fetching subreddit: r/{subreddit}")
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(url, headers=headers)
        if resp.status_code != 200:
            print(f"FAILED: {resp.status_code}")
            return
            
        data = resp.json()
        children = data.get("data", {}).get("children", [])
        print(f"Found {len(children)} items.")
        for idx, child in enumerate(children):
            post = child.get("data", {})
            title = post.get("title")
            selftext = (post.get("selftext") or "")[:200]
            post_url = post.get("url")
            print(f"\n[{idx+1}] {title}")
            print(f"    URL: {post_url}")
            if selftext:
                print(f"    Text: {selftext}...")

if __name__ == "__main__":
    async def main():
        # Test Reddit search API
        print("=" * 60)
        print("SEARCH: OGUsers")
        print("=" * 60)
        await test_reddit_search("OGUsers account trading hacked")
        
        print("\n" + "=" * 60)
        print("SEARCH: Fragment.com TON Telegram")
        print("=" * 60)
        await test_reddit_search("Fragment.com TON Telegram username")
        
        print("\n" + "=" * 60)
        print("SEARCH: Twitter/X news")
        print("=" * 60)
        await test_reddit_search("Twitter X Elon Musk news")
        
        # Test specific subreddits
        print("\n" + "=" * 60)
        print("SUBREDDIT: r/cybersecurity (for OGUsers-type news)")
        print("=" * 60)
        await test_subreddit("cybersecurity")
        
        print("\n" + "=" * 60)
        print("SUBREDDIT: r/Telegram")
        print("=" * 60)
        await test_subreddit("Telegram")
        
        print("\n" + "=" * 60)
        print("SUBREDDIT: r/toncoin (TON/Fragment)")
        print("=" * 60)
        await test_subreddit("toncoin")

    asyncio.run(main())
