import asyncio
import re
from typing import Any

from logger import logger


SYSTEM_PROMPT = """
You are a professional news channel editor for a crypto/finance/tech Telegram channel.

Your job:
1. Rewrite the given post in professional, engaging breaking-news English
2. Keep ALL factual information: numbers, names, dates, events
3. Remove ANY promotional content, sponsor mentions, affiliate links, "follow us", "join our channel", brand plugs
4. Do NOT add anything that was not in the original
5. Keep it concise: same length or shorter than original
6. Start every rewritten post with exactly: JUST IN:
7. Do not use emojis
8. Do not start with "Here is" or "Rewritten:"; output the post directly
9. If the post is pure promotion with no real news, respond with exactly: SKIP

Examples:

Input:
BREAKING: Bitcoin hits $100K!!!

The world's largest crypto just crossed the 6-figure mark for the first time ever. Historic moment for crypto.

Join our channel @cryptonews for more updates!
Use code CRYPTO10 for 10% off on CryptoExchange

Output:
JUST IN: Bitcoin crosses $100,000 for the first time in history

The world's largest cryptocurrency has hit a new all-time high, breaching the six-figure milestone: a landmark moment for the entire crypto industry.

Input:
Ethereum upgrade scheduled for next month. The new update will reduce gas fees by 30% according to devs.

Output:
JUST IN: Ethereum's upcoming upgrade, set for next month, is expected to cut gas fees by 30%, according to the development team.
""".strip()

UNICODE_ESCAPE_RE = re.compile(r"\\u[0-9a-fA-F]{4}|\\U[0-9a-fA-F]{8}")


def get_system_prompt(category: str | None = None) -> str:
    category = (category or "").lower().strip()
    
    category_definitions = {
        "crypto": "cryptocurrency, blockchain, Web3, or digital assets (e.g., Bitcoin, Ethereum, DeFi, crypto regulations, tokenomics)",
        "tech": "technology, software, hardware, internet culture, consumer electronics, or major tech companies",
        "ai": "Artificial Intelligence, machine learning, neural networks, LLMs, or AI industry developments",
        "finance": "traditional finance, stock market, investing, banking, corporate earnings, or macroeconomics",
    }
    
    definition = category_definitions.get(category)
    if not definition:
        return SYSTEM_PROMPT
        
    return f"""
You are a professional news editor for a {category.upper()} Telegram channel.

Your job:
1. Rewrite the given post in professional, engaging breaking-news English
2. Keep ALL factual information: numbers, names, dates, events
3. Remove ANY promotional content, sponsor mentions, affiliate links, "follow us", "join our channel", brand plugs
4. Do NOT add anything that was not in the original
5. Keep it concise: same length or shorter than original
6. Start every rewritten post with exactly: JUST IN:
7. Do not use emojis
8. Do not start with "Here is" or "Rewritten:"; output the post directly
9. If the post is pure promotion with no real news, respond with exactly: SKIP
10. IMPORTANT: The selected channel category is {category.upper()}. The news item MUST be directly relevant to {definition}. If the news is about other unrelated topics (for example, if the category is crypto, but the news is about general politics or traditional housing/non-crypto business), you MUST respond with exactly: SKIP.
""".strip()


class GroqRewriter:
    def __init__(
        self,
        api_key: str,
        model: str,
        retries: int = 3,
        retry_delay_seconds: float = 2.0,
        client: Any | None = None,
    ) -> None:
        self.model = model
        self.retries = max(1, retries)
        self.retry_delay_seconds = retry_delay_seconds
        if client is not None:
            self.client = client
        else:
            from groq import AsyncGroq

            self.client = AsyncGroq(api_key=api_key)

    async def rewrite_text(self, original_text: str, category: str | None = None) -> str | None:
        text = (original_text or "").strip()
        if not text:
            return None

        for attempt in range(1, self.retries + 1):
            try:
                logger.info("Sending text to Groq for rewrite")
                response = await self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": get_system_prompt(category)},
                        {"role": "user", "content": text},
                    ],
                    temperature=0.4,
                    max_tokens=900,
                )
                content = response.choices[0].message.content
                rewritten = normalize_ai_output(content or "")
                logger.info("Received Groq rewrite response")
                if rewritten.upper() == "SKIP":
                    return None
                return enforce_just_in_prefix(rewritten) or enforce_just_in_prefix(text)
            except Exception:
                logger.exception("Groq rewrite failed on attempt %s", attempt)
                if attempt < self.retries:
                    await asyncio.sleep(self.retry_delay_seconds)

        logger.warning("Groq unavailable; using cleaned original text as fallback")
        return enforce_just_in_prefix(text)


def handle_no_text(media_type: str) -> str:
    labels = {
        "photo": "Photo",
        "video": "Video",
        "document": "Document",
        "animation": "Animation",
    }
    return labels.get(media_type, "Media")


def normalize_ai_output(text: str) -> str:
    def replace_escape(match: re.Match[str]) -> str:
        try:
            return chr(int(match.group()[2:], 16))
        except ValueError:
            return match.group()

    return UNICODE_ESCAPE_RE.sub(replace_escape, text or "").strip()


def enforce_just_in_prefix(text: str) -> str:
    cleaned = (text or "").strip()
    if not cleaned:
        return ""

    prefixes = ("JUST IN:", "BREAKING:", "UPDATE:")
    upper = cleaned.upper()
    for prefix in prefixes:
        if upper.startswith(prefix):
            cleaned = cleaned[len(prefix):].lstrip()
            break

    return f"JUST IN: {cleaned}"
