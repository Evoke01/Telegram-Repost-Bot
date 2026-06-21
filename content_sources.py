import hashlib
import html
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


async def fetch_category_items(category: str, feed_urls: list[str], limit: int = 10) -> list[ContentItem]:
    items: list[ContentItem] = []
    async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
        for feed_url in feed_urls:
            try:
                response = await client.get(feed_url)
                if response.status_code >= 400:
                    continue
                body = response.text
            except Exception:
                continue
            items.extend(parse_rss(category, body))
            if len(items) >= limit:
                break
    return items[:limit]


def parse_rss(category: str, xml_text: str) -> list[ContentItem]:
    root = ET.fromstring(xml_text)
    parsed: list[ContentItem] = []
    for item in root.findall(".//item"):
        title = _node_text(item, "title")
        url = _node_text(item, "link") or _node_text(item, "guid")
        summary = _clean_summary(_node_text(item, "description"))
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


def _node_text(item: ET.Element, tag_name: str) -> str:
    node = item.find(tag_name)
    return (node.text or "").strip() if node is not None else ""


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
        tag = child.tag.lower()
        if tag.endswith("thumbnail") or tag.endswith("content"):
            url = child.attrib.get("url")
            if url:
                return url
        if child.tag == "enclosure":
            mime_type = child.attrib.get("type", "")
            if mime_type.startswith("image/"):
                return child.attrib.get("url")
    return None
