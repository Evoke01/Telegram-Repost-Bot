from content_sources import parse_rss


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
