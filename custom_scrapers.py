"""
Custom scrapers for Fragment.com and scammer.gg (Avoid).

Fragment.com:
  - Uses a session-based AJAX API that returns {"v": N, "h": "<HTML>"}
  - We parse the HTML to extract sold usernames, anonymous numbers, and gifts
  - We filter for high-value items (configurable TON threshold)

Scammer.gg (Avoid):
  - Next.js SPA with no public API or RSS
  - Data is loaded client-side from internal endpoints
  - We scrape the rendered HTML directly and filter by reported amount > $10,000
  - Alternatively falls back to monitoring the Telegram @avoid channel mention pattern
"""

import hashlib
import html as html_module
import re
from dataclasses import dataclass

import httpx

from content_sources import ContentItem
from logger import logger

# ── TON/USD exchange rate cache ─────────────────────────────────
_TON_USD_CACHE: float | None = None


async def get_ton_usd_rate() -> float:
    """Fetch the current TON/USD exchange rate from CoinGecko (free, no auth)."""
    global _TON_USD_CACHE
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(
                "https://api.coingecko.com/api/v3/simple/price?ids=the-open-network&vs_currencies=usd"
            )
            if resp.status_code == 200:
                data = resp.json()
                rate = data.get("the-open-network", {}).get("usd", 0)
                if rate > 0:
                    _TON_USD_CACHE = float(rate)
                    return _TON_USD_CACHE
    except Exception:
        pass
    return _TON_USD_CACHE or 5.0  # fallback $5 per TON


# ── Fragment.com scraper ─────────────────────────────────────────

FRAGMENT_BASE = "https://fragment.com"

FRAGMENT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "X-Requested-With": "XMLHttpRequest",
    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    "Referer": "https://fragment.com/",
    "Origin": "https://fragment.com",
}

# Item types to monitor on Fragment
FRAGMENT_ITEM_TYPES = [
    {"type": "usernames", "label": "Username"},
    {"type": "numbers",   "label": "Anonymous Number"},
    {"type": "gifts",     "label": "Gift"},
]


def _parse_fragment_html(category: str, html_text: str, item_type: str, min_ton: float = 500.0) -> list[ContentItem]:
    """
    Parse the HTML returned by Fragment's AJAX API.
    Extract sold items above the minimum TON threshold.
    """
    items: list[ContentItem] = []

    # Fragment lists items as table rows or card divs. Find all sold entries.
    # Pattern: look for price in TON and item names in the HTML
    # Sold rows typically have class "tm-table-row" or "tm-row-sold"

    # Extract all table rows
    rows = re.findall(
        r'<tr[^>]*class="[^"]*tm-table-row[^"]*"[^>]*>(.*?)</tr>',
        html_text, re.DOTALL | re.IGNORECASE
    )

    if not rows:
        # Try card-based layout
        rows = re.findall(
            r'<div[^>]*class="[^"]*tm-card[^"]*"[^>]*>(.*?)</div>\s*</div>',
            html_text, re.DOTALL | re.IGNORECASE
        )

    for row in rows:
        # Extract item name/username
        name_match = re.search(
            r'<span[^>]*class="[^"]*tm-value[^"]*"[^>]*>(@?\w[\w\d_]+)</span>',
            row, re.IGNORECASE
        ) or re.search(
            r'href="/(?:username|number|gift)/([^"]+)"',
            row, re.IGNORECASE
        )
        if not name_match:
            continue
        name = html_module.unescape(name_match.group(1).strip())

        # Extract price in TON
        price_match = re.search(
            r'([\d,]+(?:\.\d+)?)\s*(?:TON|<[^>]*ton[^>]*>)',
            row, re.IGNORECASE
        )
        if not price_match:
            continue
        try:
            price_ton = float(price_match.group(1).replace(",", ""))
        except ValueError:
            continue

        if price_ton < min_ton:
            continue

        # Build item
        url_type = item_type.rstrip("s")  # usernames -> username, numbers -> number
        url = f"{FRAGMENT_BASE}/{url_type}/{name.lstrip('@')}"
        title = f"@{name.lstrip('@')}" if item_type == "usernames" else name
        label = {"usernames": "Username", "numbers": "Anonymous Number", "gifts": "Gift"}.get(item_type, item_type)

        summary = (
            f"A Telegram {label.lower()} sold on Fragment.com for {price_ton:,.0f} TON. "
            f"This represents a high-value transaction in the Telegram digital assets marketplace."
        )

        fingerprint = hashlib.sha256(f"fragment:{item_type}:{name}:{price_ton}".encode()).hexdigest()

        items.append(ContentItem(
            category=category,
            title=f"{label} {title} Sold for {price_ton:,.0f} TON on Fragment",
            summary=summary,
            url=url,
            image_url=None,
            fingerprint=fingerprint,
        ))

    return items


async def fetch_fragment_sales(
    category: str = "fragment",
    min_ton: float = 500.0,
    limit: int = 10,
) -> list[ContentItem]:
    """
    Fetch recently sold high-value items from Fragment.com.

    Args:
        category: ContentItem category label
        min_ton: Minimum price in TON to include (default 500 TON ≈ ~$2,500)
        limit: Max items to return
    """
    items: list[ContentItem] = []

    async with httpx.AsyncClient(
        timeout=20.0,
        headers=FRAGMENT_HEADERS,
        follow_redirects=True,
    ) as client:
        # First visit to get session cookie
        try:
            await client.get(FRAGMENT_BASE)
        except Exception:
            logger.warning("Fragment: failed to establish session")
            return []

        for entry in FRAGMENT_ITEM_TYPES:
            if len(items) >= limit:
                break

            item_type = entry["type"]
            try:
                # POST to Fragment's AJAX endpoint
                resp = await client.post(
                    f"{FRAGMENT_BASE}/?auctions",
                    content=f"type={item_type}&filter=sold&sort=price",
                    headers={**FRAGMENT_HEADERS, "Content-Type": "application/x-www-form-urlencoded"},
                )
                if resp.status_code >= 400:
                    logger.warning(f"Fragment: {item_type} returned {resp.status_code}")
                    continue

                data = resp.json()
                page_html = data.get("html") or data.get("h") or ""
                if not page_html:
                    continue

                parsed = _parse_fragment_html(category, page_html, item_type, min_ton)
                items.extend(parsed)
                logger.info(f"Fragment: {item_type} -> {len(parsed)} items above {min_ton} TON")

            except Exception:
                logger.exception(f"Fragment scraper failed for {item_type}")

    return items[:limit]


# ── Scammer.gg / Avoid scraper ───────────────────────────────────

SCAMMER_GG_URL = "https://scammer.gg"
SCAMMER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


def _parse_scammer_gg_html(category: str, html_text: str, min_usd: float = 10_000.0) -> list[ContentItem]:
    """
    Parse scammer.gg rendered HTML to find scam reports above a USD threshold.
    The site renders: scammer @username, amount lost, type (Scam/Impersonation).
    """
    items: list[ContentItem] = []

    # Look for report cards. The site uses Tailwind with a consistent structure.
    # Typical pattern: @username + $X,XXX lost
    report_blocks = re.findall(
        r'(@[\w\d_]+).*?\$([\d,]+(?:\.\d+)?)',
        html_text, re.DOTALL | re.IGNORECASE
    )

    seen = set()
    for username, amount_str in report_blocks:
        try:
            amount = float(amount_str.replace(",", ""))
        except ValueError:
            continue

        if amount < min_usd:
            continue

        key = f"{username}:{amount_str}"
        if key in seen:
            continue
        seen.add(key)

        url = f"{SCAMMER_GG_URL}"
        title = f"Scam Alert: {username} Reported for ${amount:,.0f} Fraud"
        summary = (
            f"{username} has been reported on Scammer.gg for a scam involving "
            f"${amount:,.0f}. This has been flagged as a high-value fraud case "
            f"in the OGUsers community."
        )
        fingerprint = hashlib.sha256(f"scammer_gg:{username}:{amount_str}".encode()).hexdigest()

        items.append(ContentItem(
            category=category,
            title=title,
            summary=summary,
            url=url,
            image_url=None,
            fingerprint=fingerprint,
        ))

    return items


async def fetch_scammer_gg_reports(
    category: str = "ogusers",
    min_usd: float = 10_000.0,
    limit: int = 10,
) -> list[ContentItem]:
    """
    Fetch high-value scam reports from scammer.gg.

    Args:
        category: ContentItem category label
        min_usd: Minimum reported scam amount in USD (default $10,000)
        limit: Max items to return
    """
    try:
        async with httpx.AsyncClient(
            timeout=20.0,
            headers=SCAMMER_HEADERS,
            follow_redirects=True,
        ) as client:
            resp = await client.get(SCAMMER_GG_URL)
            if resp.status_code >= 400:
                logger.warning(f"scammer.gg returned {resp.status_code}")
                return []

            items = _parse_scammer_gg_html(category, resp.text, min_usd)
            logger.info(f"scammer.gg: found {len(items)} reports above ${min_usd:,.0f}")
            return items[:limit]

    except Exception:
        logger.exception("scammer.gg scraper failed")
        return []
