import httpx
import pytest

from content_sources import fetch_category_items, parse_rss


def test_parse_rss_extracts_content_item() -> None:
    xml = """
    <rss><channel><item>
      <title>Litecoin breaks higher</title>
      <link>https://example.com/ltc</link>
      <description><![CDATA[<p>Market summary</p>]]></description>
      <enclosure url="https://example.com/image.jpg" type="image/jpeg" />
    </item></channel></rss>
    """

    items = parse_rss("crypto", xml)

    assert len(items) == 1
    assert items[0].title == "Litecoin breaks higher"
    assert items[0].summary == "Market summary"
    assert items[0].image_url == "https://example.com/image.jpg"


def test_parse_atom_extracts_content_item() -> None:
    xml = """
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <title>Solana app ships crypto wallet update</title>
        <link href="https://example.com/crypto-wallet" />
        <summary>Phantom adds new Solana wallet security tools.</summary>
      </entry>
    </feed>
    """

    items = parse_rss("crypto", xml)

    assert len(items) == 1
    assert items[0].title == "Solana app ships crypto wallet update"
    assert items[0].summary == "Phantom adds new Solana wallet security tools."
    assert items[0].url == "https://example.com/crypto-wallet"


@pytest.mark.asyncio
async def test_fetch_category_items_filters_to_requested_niche(monkeypatch) -> None:
    xml = """
    <rss><channel>
      <item>
        <title>Bitcoin ETF sees new inflows</title>
        <link>https://example.com/btc</link>
        <description>Bitcoin funds attracted capital.</description>
      </item>
      <item>
        <title>Fragment sale puts rare Telegram username back in focus</title>
        <link>https://example.com/fragment</link>
        <description>A Telegram username auction settled in TON.</description>
      </item>
    </channel></rss>
    """

    class FakeResponse:
        status_code = 200
        text = xml

    class FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb) -> None:
            return None

        async def get(self, url: str) -> FakeResponse:
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)

    items = await fetch_category_items("fragment", ["https://example.com/feed"], limit=10)

    assert [item.url for item in items] == ["https://example.com/fragment"]
