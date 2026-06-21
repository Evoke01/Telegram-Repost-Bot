from filters import clean_text, extract_keywords, is_promo_post


def test_is_promo_post_skips_multiple_keywords() -> None:
    text = "Join our channel for updates. Use code NEWS10 for a discount."

    assert is_promo_post(text) is True


def test_is_promo_post_skips_giveaways_even_with_one_keyword() -> None:
    text = "Bitcoin giveaway starts today for community members."

    assert is_promo_post(text) is True


def test_is_promo_post_skips_short_link_post() -> None:
    text = "Big update here https://example.com"

    assert is_promo_post(text) is True


def test_clean_text_removes_links_mentions_and_hashtags() -> None:
    text = """
Bitcoin crossed $100K today according to market data.
Follow us @spam for more!!!
Read more https://example.com #crypto
"""

    cleaned = clean_text(text)

    assert "Bitcoin crossed $100K" in cleaned
    assert "@spam" not in cleaned
    assert "https://example.com" not in cleaned
    assert "#crypto" not in cleaned


def test_extract_keywords_returns_useful_terms() -> None:
    keywords = extract_keywords("Ethereum upgrade reduces gas fees by 30 percent.")

    assert "ethereum" in keywords
    assert "upgrade" in keywords
