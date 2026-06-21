import re
from collections import Counter


PROMO_KEYWORDS = [
    "join our", "join us", "subscribe", "follow us", "follow our",
    "click the link", "link in bio", "use code", "promo code",
    "discount", "coupon", "affiliate", "sponsored", "advertisement",
    "ad:", "#ad", "partnership", "collab", "giveaway", "win a",
    "dm us", "dm for", "contact us", "buy now", "shop now",
    "limited offer", "exclusive deal", "t.me/+", "telegram.me",
    "referral", "sign up", "register now", "free trial",
    "check out our", "visit our", "our website", "our channel",
]

GIVEAWAY_KEYWORDS = [
    "giveaway", "airdrop", "free giveaway", "win a", "win free",
    "prize pool", "lucky winner", "claim reward", "claim your reward",
    "reward pool", "free tokens", "free crypto",
]

LINK_RE = re.compile(
    r"(?:https?://\S+|www\.\S+|t\.me/\S+|telegram\.me/\S+)",
    re.IGNORECASE,
)
MENTION_RE = re.compile(r"(?<![\w.])@\w+")
HASHTAG_RE = re.compile(r"(?<![\w.])#\w+")
WORD_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9'$%.,-]*")

STOPWORDS = {
    "about", "after", "again", "against", "also", "because", "before",
    "being", "between", "channel", "could", "first", "from", "have",
    "into", "just", "more", "news", "only", "over", "said", "than",
    "that", "their", "there", "this", "through", "under", "updates",
    "were", "will", "with", "would", "your",
}


def _normalized(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().lower()


def _word_count(text: str) -> int:
    return len(WORD_RE.findall(text or ""))


def _contains_link(text: str) -> bool:
    return bool(LINK_RE.search(text or ""))


def is_promo_post(text: str) -> bool:
    normalized = _normalized(text)
    if not normalized:
        return False

    if any(keyword in normalized for keyword in GIVEAWAY_KEYWORDS):
        return True

    keyword_hits = sum(1 for keyword in PROMO_KEYWORDS if keyword in normalized)
    if keyword_hits >= 2:
        return True

    if _word_count(normalized) < 20 and _contains_link(normalized):
        return True

    return False


def _looks_like_spam_line(line: str) -> bool:
    normalized = _normalized(line)
    if not normalized:
        return True

    has_promo_keyword = any(keyword in normalized for keyword in PROMO_KEYWORDS)
    words = _word_count(line)
    non_text_chars = sum(
        1 for char in line if not char.isalnum() and not char.isspace()
    )
    visible_chars = max(len(line.strip()), 1)
    symbol_ratio = non_text_chars / visible_chars

    if has_promo_keyword and words <= 12:
        return True
    if symbol_ratio > 0.55 and words <= 4:
        return True
    return False


def clean_text(text: str) -> str:
    if not text:
        return ""

    cleaned_lines: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if _looks_like_spam_line(line):
            continue

        line = LINK_RE.sub("", line)
        line = MENTION_RE.sub("", line)
        line = HASHTAG_RE.sub("", line)
        line = re.sub(r"\s{2,}", " ", line).strip(" -|")
        if line and not _looks_like_spam_line(line):
            cleaned_lines.append(line)

    return "\n".join(cleaned_lines).strip()


def extract_keywords(text: str) -> list[str]:
    cleaned = clean_text(text)
    words = [
        word.strip("'$%.,-").lower()
        for word in WORD_RE.findall(cleaned)
        if len(word.strip("'$%.,-")) > 3
    ]
    useful_words = [word for word in words if word not in STOPWORDS]
    counts = Counter(useful_words)
    return [word for word, _ in counts.most_common(5)]
