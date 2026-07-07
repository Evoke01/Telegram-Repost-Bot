import hashlib
import html
import re
import unicodedata
import urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import dataclass

import httpx


@dataclass(frozen=True)
class ContentItem:
    category: str
    title: str
    summary: str
    url: str
    image_url: str | None
    fingerprint: str


_CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "crypto": (
        "bitcoin", "btc", "ethereum", "eth", "solana", "sol", "toncoin", "ton",
        "xrp", "bnb", "litecoin", "ltc", "dogecoin", "crypto", "cryptocurrency",
        "blockchain", "web3", "token", "stablecoin", "defi", "dex", "nft",
        "wallet", "exchange", "etf", "pump.fun", "pump fun", "pumpswap",
        "jupiter", "raydium", "phantom", "jito", "firedancer", "bonk",
        "wif", "memecoin", "meme coin", "pepe", "shib", "the open network",
        "telegram mini app", "tonkeeper", "jetton", "tvl", "liquidity",
        "uniswap", "aave", "curve", "lido", "ethena", "eigenlayer",
        "exchange", "cex", "coinbase", "binance", "kraken", "okx", "bybit",
        "bitget", "kucoin", "hyperliquid", "robinhood crypto", "listing",
        "delisting", "proof of reserves", "trading volume", "market maker",
    ),
    "tech": (
        "software", "hardware", "startup", "app", "internet", "platform",
        "cloud", "semiconductor", "chip", "privacy", "security", "device",
        "apple", "google", "microsoft", "meta", "amazon", "open source",
    ),
    "ai": (
        "artificial intelligence", " ai ", "machine learning", "llm",
        "large language model", "openai", "anthropic", "google deepmind",
        "nvidia", "model", "neural", "agent", "inference", "training",
    ),
    "finance": (
        "stocks", "stock market", "fed", "federal reserve", "inflation",
        "interest rates", "earnings", "bank", "bonds", "treasury", "nasdaq",
        "s&p", "dow", "oil", "gold", "forex", "economy", "macro",
    ),
    "hacking": (
        "hack", "hacker", "breach", "ransomware", "malware", "phishing",
        "vulnerability", "exploit", "zero-day", "cyberattack", "botnet",
        "data leak", "credential", "threat actor", "cve",
    ),
    "fragment": (
        "fragment", "telegram username", "telegram usernames", "anonymous number",
        "telegram number", "telegram gift", "telegram collectible", "ton auction",
        "toncoin", " ton ",
    ),
    "ogusers": (
        "ogusers", "ogu", "og user", "username marketplace", "account trading",
        "stolen account", "account theft", "sim swap", "gamer tag", "gamertag",
        "telegram scam", "scammer.gg", "impersonation scam",
    ),
    "gaming": (
        "game", "gaming", "xbox", "playstation", "nintendo", "steam",
        "esports", "twitch", "fps", "rpg", "release date", "dlc",
        "patch", "studio", "publisher",
    ),
}


_CATEGORY_MIN_SCORES: dict[str, int] = {
    "fragment": 2,
    "ogusers": 2,
}


async def fetch_category_items(category: str, feed_urls: list[str], limit: int = 10) -> list[ContentItem]:
    items: list[ContentItem] = []
    has_relevance_filter = (category or "").lower() in _CATEGORY_KEYWORDS
    async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
        for feed_url in feed_urls:
            try:
                response = await client.get(feed_url)
                if response.status_code >= 400:
                    continue
                body = response.text
                parsed = parse_rss(category, body)
            except Exception:
                continue
            items.extend(parsed)
            if len(items) >= limit and not has_relevance_filter:
                break
    return _rank_and_filter_items(category, items, limit)


def parse_rss(category: str, xml_text: str) -> list[ContentItem]:
    root = ET.fromstring(xml_text)
    parsed: list[ContentItem] = []
    nodes = _find_nodes(root, "item") + _find_nodes(root, "entry")
    for item in nodes:
        title = _node_text(item, "title")
        url = _node_link(item)
        summary = _clean_summary(
            _node_text(item, "description")
            or _node_text(item, "summary")
            or _node_text(item, "content")
        )
        image_url = _find_image_url(item)
        if not title or not url:
            continue
        fingerprint = hashlib.sha256(f"{category}\n{title}\n{url}".encode("utf-8")).hexdigest()
        parsed.append(
            ContentItem(
                category=category,
                title=html.unescape(title).strip(),
                summary=summary,
                url=url.strip(),
                image_url=image_url,
                fingerprint=fingerprint,
            )
        )
    return parsed


def _rank_and_filter_items(category: str, items: list[ContentItem], limit: int) -> list[ContentItem]:
    normalized_category = (category or "").lower()
    keywords = _CATEGORY_KEYWORDS.get(normalized_category)
    min_score = _CATEGORY_MIN_SCORES.get(normalized_category, 1)
    seen: set[str] = set()
    scored: list[tuple[int, int, ContentItem]] = []
    unscored: list[ContentItem] = []

    for index, item in enumerate(items):
        dedupe_key = item.url or item.fingerprint
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)

        if not keywords:
            unscored.append(item)
            continue

        score = _keyword_score(item, keywords)
        if score >= min_score:
            scored.append((score, -index, item))

    if not keywords:
        return unscored[:limit]

    scored.sort(reverse=True)
    return [item for _, _, item in scored[:limit]]


def _keyword_score(item: ContentItem, keywords: tuple[str, ...]) -> int:
    text = f" {item.title} {item.summary} {item.url} ".lower()
    score = 0
    for keyword in keywords:
        normalized = keyword.lower()
        if normalized in text:
            score += 3 if " " in normalized or "." in normalized else 1
    return score


def _find_nodes(root: ET.Element, local_name: str) -> list[ET.Element]:
    return [node for node in root.iter() if _local_name(node.tag) == local_name]


def _node_text(item: ET.Element, tag_name: str) -> str:
    for node in item:
        if _local_name(node.tag) == tag_name:
            return "".join(node.itertext()).strip()
    return ""


def _node_link(item: ET.Element) -> str:
    for node in item:
        if _local_name(node.tag) != "link":
            continue
        href = node.attrib.get("href", "").strip()
        if href:
            return href
        if node.text:
            return node.text.strip()
    return _node_text(item, "guid") or _node_text(item, "id")


def _clean_summary(value: str) -> str:
    text = html.unescape(value or "")
    cleaned = []
    inside_tag = False
    for char in text:
        if char == "<":
            inside_tag = True
            continue
        if char == ">":
            inside_tag = False
            continue
        if not inside_tag:
            cleaned.append(char)
    return " ".join("".join(cleaned).split())


def _find_image_url(item: ET.Element) -> str | None:
    for child in item:
        tag = _local_name(child.tag).lower()
        if tag.endswith("thumbnail") or tag.endswith("content"):
            url = child.attrib.get("url")
            if url:
                return url
        if tag == "enclosure":
            mime_type = child.attrib.get("type", "")
            if mime_type.startswith("image/"):
                return child.attrib.get("url")
    return None


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


_OG_IMAGE_RE = re.compile(r'<meta\s+[^>]*property\s*=\s*["\']og:image["\'][^>]*content\s*=\s*["\']([^"\']+)["\']', re.IGNORECASE)
_OG_IMAGE_RE2 = re.compile(r'<meta\s+[^>]*content\s*=\s*["\']([^"\']+)["\'][^>]*property\s*=\s*["\']og:image["\']', re.IGNORECASE)
_IMG_TAG_RE = re.compile(r'<img[^>]+src\s*=\s*["\']([^"\']+)["\']', re.IGNORECASE)
_WIKI_URL_RE = re.compile(r'https?://[a-z]+\.wikipedia\.org/wiki/[^\s"\'<>]+')


_WIKI_SUMMARY_API = "https://en.wikipedia.org/api/rest_v1/page/summary/{title}"
_WIKI_SEARCH_API = "https://en.wikipedia.org/w/api.php"


_WIKI_USER_AGENT = "AxoraTelegramBot/1.0 (image finder)"
_STOP_WORDS = frozenset({
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "do", "does", "did", "will", "would", "could",
    "should", "may", "might", "shall", "can", "to", "of", "in", "for",
    "on", "with", "at", "by", "from", "as", "into", "through", "during",
    "before", "after", "above", "below", "between", "and", "but", "or",
    "nor", "not", "so", "yet", "both", "either", "neither", "its", "his",
    "her", "their", "our", "your", "my", "me", "we", "us", "it", "this",
    "that", "these", "those", "up", "down", "out", "about", "than",
    "then", "now", "just", "also", "very", "too", "new", "after",
})


def _extract_search_terms(headline: str) -> list[str]:
    """Extract search queries from a headline, shorter to longer."""
    clean = unicodedata.normalize("NFKD", headline)
    # Replace smart quotes and other punctuation with spaces
    for ch in "\u2018\u2019\u201c\u201d\u2013\u2014":
        clean = clean.replace(ch, " ")
    words = clean.split()
    significant = [w.strip("'\".,;:!?()-") for w in words if len(w.strip("'\".,;:!?()-")) > 2 and w.lower() not in _STOP_WORDS]

    capped = [w for w in significant if w[0].isupper()]
    rest = [w for w in significant if w[0].islower()]

    queries = []
    # Try just the first 1-2 capped words (likely the main subject)
    if capped:
        queries.append(" ".join(capped[:2]))
        if len(capped) > 2:
            queries.append(" ".join(capped[:3]))
    # Try first 3 capped + 2 rest
    all_terms = (capped + rest)[:5]
    if all_terms:
        q = " ".join(all_terms)
        if q not in queries:
            queries.append(q)
    return queries if queries else [headline[:80]]


async def fetch_news_image(headline: str, article_url: str) -> str | None:
    """Find a relevant image for a news article.

    1. Wikipedia search for the main subject → get page image.
    2. Fall back to article page og:image.
    3. Fall back to first img tag in article.
    Returns the first image URL found, or None.
    """
    async with httpx.AsyncClient(timeout=10, follow_redirects=True) as client:
        # Step 1: Try Wikipedia with extracted search terms
        queries = _extract_search_terms(headline)
        for terms in queries:
            try:
                params = {
                    "action": "query",
                    "list": "search",
                    "srsearch": terms,
                    "format": "json",
                    "srlimit": 3,
                    "srprop": "",
                }
                resp = await client.get(
                    _WIKI_SEARCH_API,
                    params=params,
                    headers={"User-Agent": _WIKI_USER_AGENT},
                )
                if resp.status_code >= 400:
                    continue
                data = resp.json()
                hits = data.get("query", {}).get("search", [])
                for hit in hits:
                    title = hit.get("title", "")
                    if not title or title.lower().startswith("list of"):
                        continue
                    summary = await client.get(
                        _WIKI_SUMMARY_API.format(title=urllib.parse.quote(title, safe="")),
                        headers={"User-Agent": _WIKI_USER_AGENT},
                    )
                    if summary.status_code < 400:
                        sd = summary.json()
                        thumb = sd.get("thumbnail") or sd.get("originalimage")
                        if thumb:
                            img_url = thumb.get("source") or thumb.get("url", "")
                            if img_url.startswith("http"):
                                return img_url
            except Exception:
                continue

        # Step 2: Try article og:image / first img tag
        try:
            resp = await client.get(article_url, headers={"User-Agent": "Mozilla/5.0"})
            if resp.status_code < 400:
                html_text = resp.text
                match = _OG_IMAGE_RE.search(html_text) or _OG_IMAGE_RE2.search(html_text)
                if match:
                    img_url = match.group(1).strip()
                    if img_url.startswith("//"):
                        img_url = "https:" + img_url
                    if img_url.startswith("http"):
                        return img_url
                for match in _IMG_TAG_RE.finditer(html_text):
                    img_url = match.group(1).strip()
                    if img_url.startswith("//"):
                        img_url = "https:" + img_url
                    if img_url.startswith("http") and "logo" not in img_url.lower():
                        return img_url
        except Exception:
            pass

    return None
