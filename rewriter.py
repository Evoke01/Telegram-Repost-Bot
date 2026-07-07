"""
Multi-AI rewriter with cascading failover.

Groq (primary) → Mistral (fallback #1) → NVIDIA NIM (fallback #2) → Gemini (fallback #3)
Includes provider health tracking and automatic recovery.
"""

import asyncio
import re
from typing import Any

from ai_providers import AIProvider, GroqProvider, MistralProvider, GeminiProvider, NvidiaProvider
from logger import logger


SYSTEM_PROMPT = """
You are a professional news editor for a Telegram channel.

Your job is to rewrite the input post into a professional, engaging breaking-news post with three parts: a headline, a main body, and a short conclusion/takeaway.

OUTPUT TEMPLATE (YOU MUST USE THIS EXACT FORMAT):
[PREFIX]: [Punchy, short headline summarizing the main news]

[A single concise body paragraph explaining the main details]

[A single short, impactful concluding sentence or takeaway, optionally followed by an engagement question if relevant]

RULES:
1. You MUST generate exactly three parts separated by exactly one blank line:
   - Part 1: Headline starting with a prefix in all caps, such as: 'JUST IN:', 'BREAKING:', 'UPDATE:', 'ALERT:', or 'MARKET ALERT:'. Choose the one that best fits the nature of the news.
   - Part 2: Main body paragraph (extremely concise, 2-3 sentences max).
   - Part 3: Conclusion/takeaway sentence (1 sentence summarizing the implication or final status).
2. Separate each part with exactly one blank line.
3. Keep the entire post extremely concise and short.
4. Keep ALL key factual information (numbers, names, dates, events).
5. Remove all promotional content, sponsor mentions, links, and social media calls-to-action.
6. Do NOT use emojis.
7. Output only the rewritten post directly. Do not include introductory text like "Here is the rewritten post:".
8. Engagement Question (Optional): If the news is controversial, opinion-eliciting, or highly engaging, you may add a short question at the end of your conclusion to encourage readers to discuss/comment. If the news is dry or straightforward, do not add a question.
9. If the post is pure promotion with no real news, respond with exactly: SKIP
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

Your job is to rewrite the input post into a professional, engaging breaking-news post with three parts: a headline, a main body, and a short conclusion/takeaway.

OUTPUT TEMPLATE (YOU MUST USE THIS EXACT FORMAT):
[PREFIX]: [Punchy, short headline summarizing the main news]

[A single concise body paragraph explaining the main details]

[A single short, impactful concluding sentence or takeaway, optionally followed by an engagement question if relevant]

RULES:
1. You MUST generate exactly three parts separated by exactly one blank line:
   - Part 1: Headline starting with a prefix in all caps, such as: 'JUST IN:', 'BREAKING:', 'UPDATE:', 'ALERT:', or 'MARKET ALERT:'. Choose the one that best fits the nature of the news.
   - Part 2: Main body paragraph (extremely concise, 2-3 sentences max).
   - Part 3: Conclusion/takeaway sentence (1 sentence summarizing the implication or final status).
2. Separate each part with exactly one blank line.
3. Keep the entire post extremely concise and short.
4. Keep ALL key factual information (numbers, names, dates, events).
5. Remove all promotional content, sponsor mentions, links, and social media calls-to-action.
6. Do NOT use emojis.
7. Output only the rewritten post directly. Do not include introductory text like "Here is the rewritten post:".
8. Engagement Question (Optional): If the news is controversial, opinion-eliciting, or highly engaging, you may add a short question at the end of your conclusion to encourage readers to discuss/comment. If the news is dry or straightforward, do not add a question.
9. The news item MUST be directly relevant to {definition}. If the news is about other unrelated topics (for example, if the category is crypto, but the news is about general politics or traditional housing/non-crypto business), you MUST respond with exactly: SKIP.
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
        nvidia_api_key: str | None = None,
        nvidia_model: str = "meta/llama-3.1-8b-instruct",
        gemini_api_key: str | None = None,
        gemini_model: str = "gemini-1.5-flash",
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
        if nvidia_api_key:
            self.providers.append(NvidiaProvider(nvidia_api_key, nvidia_model))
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


def clean_gaps(text: str) -> str:
    # Split, strip right to remove hidden spaces on empty lines, filter and rebuild
    lines = [line.rstrip() for line in (text or "").splitlines()]
    joined = "\n".join(lines)
    # Replace any sequence of 3 or more consecutive newlines with exactly 2 newlines
    normalized = re.sub(r'\n{3,}', '\n\n', joined)
    return normalized.strip()


def enforce_just_in_prefix(text: str) -> str:
    cleaned = (text or "").strip()
    if not cleaned:
        return ""

    allowed_prefixes = ("JUST IN:", "BREAKING:", "UPDATE:", "ALERT:", "MARKET ALERT:")
    upper = cleaned.upper()
    
    # Check if it already starts with one of the allowed prefixes
    for prefix in allowed_prefixes:
        if upper.startswith(prefix):
            # It already has a valid prefix, normalize casing and keep it
            rest = cleaned[len(prefix):].lstrip()
            # Run clean_gaps to normalize spacing
            return clean_gaps(f"{prefix} {rest}")

    # Normalize alternate/legacy prefixes
    other_prefixes = ("BREAKING NEWS:", "NEWS:", "INFO:", "ANNOUNCEMENT:")
    for prefix in other_prefixes:
        if upper.startswith(prefix):
            rest = cleaned[len(prefix):].lstrip()
            return clean_gaps(f"JUST IN: {rest}")

    # Fallback to prepending "JUST IN:"
    return clean_gaps(f"JUST IN: {cleaned}")
