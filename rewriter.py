"""
Multi-AI rewriter with cascading failover.

Groq (primary) → Mistral (fallback #1) → Gemini (fallback #2)
Includes provider health tracking and automatic recovery.
"""

import asyncio
import re
from typing import Any

from ai_providers import AIProvider, GroqProvider, MistralProvider, GeminiProvider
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
        "hacking": "cybersecurity, data breaches, ransomware, malware, hacking incidents, vulnerability disclosures, or cyber threat intelligence",
        "fragment": "Telegram username auctions, anonymous Telegram numbers, TON blockchain asset sales, Fragment.com listings, or Telegram gift/collectible trading. STRICT: if the article is not directly about Fragment.com, Telegram usernames/numbers, TON-based asset auctions, or Telegram digital gifts, respond with exactly: SKIP",
        "ogusers": "OGUsers forum activity, social media account trading or theft, gamer tag/username marketplace news, cybercrime account-related arrests or law enforcement actions. STRICT: if the article is not directly about OGUsers, account trading marketplaces, or stolen social media/gaming accounts, respond with exactly: SKIP",
        "gaming": "video games, gaming industry news, esports, game releases, gaming hardware, or major gaming company announcements",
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


class MultiAIRewriter:
    """
    Multi-provider AI rewriter with cascading failover.

    Tries providers in order: Groq → Mistral → Gemini.
    Skips unhealthy providers automatically.
    Falls back to cleaned original text if all providers fail.
    """

    def __init__(
        self,
        groq_api_key: str,
        groq_model: str = "llama-3.1-8b-instant",
        mistral_api_key: str | None = None,
        mistral_model: str = "mistral-small-latest",
        gemini_api_key: str | None = None,
        gemini_model: str = "gemini-2.0-flash",
        retries_per_provider: int = 2,
        retry_delay_seconds: float = 1.5,
    ) -> None:
        self.retries_per_provider = max(1, retries_per_provider)
        self.retry_delay_seconds = retry_delay_seconds

        # Build provider chain in priority order
        self.providers: list[AIProvider] = [
            GroqProvider(groq_api_key, groq_model),
        ]
        if mistral_api_key:
            self.providers.append(MistralProvider(mistral_api_key, mistral_model))
        if gemini_api_key:
            self.providers.append(GeminiProvider(gemini_api_key, gemini_model))

        provider_names = [p.name for p in self.providers]
        logger.info("MultiAIRewriter initialized with providers: %s", " → ".join(provider_names))

    async def rewrite_text(self, original_text: str, category: str | None = None) -> str | None:
        """Rewrite text using the first available healthy provider."""
        text = (original_text or "").strip()
        if not text:
            return None

        system_prompt = get_system_prompt(category)

        for provider in self.providers:
            if not provider.health.is_healthy:
                logger.info("Skipping unhealthy provider: %s", provider.name)
                continue

            for attempt in range(1, self.retries_per_provider + 1):
                logger.info(
                    "Rewrite attempt %d via %s",
                    attempt,
                    provider.name,
                )
                result = await provider.rewrite(text, system_prompt)

                if result is not None:
                    rewritten = normalize_ai_output(result)
                    logger.info("Rewrite succeeded via %s", provider.name)

                    if rewritten.upper() == "SKIP":
                        return None
                    return enforce_just_in_prefix(rewritten) or enforce_just_in_prefix(text)

                if attempt < self.retries_per_provider:
                    await asyncio.sleep(self.retry_delay_seconds)

            logger.warning("Provider %s exhausted retries, trying next", provider.name)

        logger.warning("All AI providers failed; using cleaned original text as fallback")
        return enforce_just_in_prefix(text)


# ─── Keep backward compatibility ──────────────────────────────
# Legacy alias so existing imports don't break
GroqRewriter = MultiAIRewriter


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
