import json
import os
from dataclasses import dataclass, field

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    def load_dotenv() -> None:
        return None


DEFAULT_CATEGORY_FEEDS = {
    "crypto": [
        "https://www.coindesk.com/arc/outboundfeeds/rss/",
        "https://cointelegraph.com/rss",
        "https://www.theblock.co/rss.xml",
        "https://decrypt.co/feed",
        "https://bitcoinmagazine.com/feed",
        "https://cryptopotato.com/feed/",
        "https://cryptoslate.com/feed/",
        "https://dailyhodl.com/feed/",
        "https://ambcrypto.com/feed/",
        "https://u.today/rss",
        "https://bitcoinist.com/feed/",
        "https://www.newsbtc.com/feed/",
        "https://blockworks.co/feed",
        "https://cryptonews.com/news/feed",
        "https://zycrypto.com/feed/",
    ],
    "tech": [
        "https://techcrunch.com/feed/",
        "https://www.theverge.com/rss/index.xml",
        "https://www.wired.com/feed/rss",
        "https://feeds.arstechnica.com/arstechnica/index",
        "https://www.engadget.com/rss.xml",
        "https://www.zdnet.com/news/rss.xml",
        "https://www.cnet.com/rss/news/",
        "https://gizmodo.com/rss",
        "https://mashable.com/feeds/rss/all",
        "https://www.techradar.com/rss",
        "https://www.theinquirer.net/rss",
        "https://thenextweb.com/feed",
        "https://venturebeat.com/feed/",
        "https://readwrite.com/feed/",
        "https://www.digitaltrends.com/feed/",
    ],
    "ai": [
        "https://venturebeat.com/category/ai/feed/",
        "https://www.technologyreview.com/feed/",
        "https://www.artificialintelligence-news.com/feed/",
        "https://spectrum.ieee.org/rss/artificial-intelligence.xml",
        "https://marktechpost.com/feed/",
        "https://towardsdatascience.com/feed",
        "https://blog.google/technology/ai/rss/",
        "https://blogs.microsoft.com/ai/feed/",
        "https://openai.com/blog/rss.xml",
    ],
    "finance": [
        "https://www.theblock.co/rss.xml",
        "https://decrypt.co/feed",
        "https://www.coindesk.com/arc/outboundfeeds/rss/",
        "https://www.marketwatch.com/rss/topstories",
        "https://search.cnbc.com/rs/search/combinedcms/view.xml?id=10000664",
        "https://feeds.bloomberg.com/markets/news.rss",
        "https://www.ft.com/?format=rss",
        "https://www.wsj.com/xml/rss/3_7014.xml",
        "https://finance.yahoo.com/news/rss",
        "https://www.investopedia.com/feed",
        "https://www.forbes.com/markets/feed/",
        "https://seekingalpha.com/market_currents.xml",
    ],
    "hacking": [
        "https://feeds.feedburner.com/TheHackersNews",
        "https://www.bleepingcomputer.com/feed/",
        "https://krebsonsecurity.com/feed/",
        "https://www.databreaches.net/feed/",
        "https://www.darkreading.com/rss.xml",
        "https://www.securityweek.com/feed/",
        "https://www.csoonline.com/feed/",
        "https://www.infosecurity-magazine.com/rss/news/",
        "https://cybernews.com/news/rss/",
        "https://www.welivesecurity.com/feed/",
    ],
    "fragment": [
        # TON ecosystem / Telegram digital assets — AI filters for Fragment-specific content
        "https://cointelegraph.com/rss",
        "https://www.coindesk.com/arc/outboundfeeds/rss/",
        "https://www.theblock.co/rss.xml",
        "https://decrypt.co/feed",
    ],
    "ogusers": [
        # Cybercrime / social media account trading — AI filters for OGUsers-relevant content
        "https://www.bleepingcomputer.com/feed/",
        "https://krebsonsecurity.com/feed/",
        "https://www.databreaches.net/feed/",
        "https://feeds.feedburner.com/TheHackersNews",
        "https://www.darkreading.com/rss.xml",
        "https://www.securityweek.com/feed/",
    ],
    "gaming": [
        "https://feeds.ign.com/ign/all",
        "https://kotaku.com/rss",
        "https://www.pcgamer.com/rss/",
        "https://www.gamespot.com/feeds/news/",
        "https://www.polygon.com/rss/index.xml",
        "https://www.eurogamer.net/feed/news",
        "https://www.gameinformer.com/news.xml",
        "https://www.destructoid.com/feed/",
        "https://www.rockpapershotgun.com/feed",
        "https://venturebeat.com/category/games/feed/",
    ],
}


DEFAULT_CATEGORY_FEEDS.update({
    "crypto": [
        "https://news.google.com/rss/search?q=crypto%20OR%20bitcoin%20OR%20ethereum%20OR%20solana%20OR%20toncoin%20OR%20pump.fun%20OR%20memecoin%20OR%20DeFi%20when:7d&hl=en-US&gl=US&ceid=US:en",
        "https://news.google.com/rss/search?q=Coinbase%20OR%20Binance%20OR%20Kraken%20OR%20OKX%20OR%20Bybit%20OR%20Hyperliquid%20crypto%20when:7d&hl=en-US&gl=US&ceid=US:en",
        "https://www.coindesk.com/arc/outboundfeeds/rss/",
        "https://cointelegraph.com/rss",
        "https://www.theblock.co/rss.xml",
        "https://decrypt.co/feed",
        "https://cryptoslate.com/feed/",
        "https://cryptopotato.com/feed/",
        "https://dailyhodl.com/feed/",
        "https://ambcrypto.com/feed/",
        "https://u.today/rss",
        "https://blockworks.co/feed",
        "https://cryptonews.com/news/feed",
        "https://bitcoinist.com/feed/",
        "https://www.newsbtc.com/feed/",
        "https://zycrypto.com/feed/",
    ],
    "tech": [
        "https://news.google.com/rss/search?q=technology%20OR%20software%20OR%20semiconductor%20OR%20startup%20when:7d&hl=en-US&gl=US&ceid=US:en",
        "https://techcrunch.com/feed/",
        "https://www.theverge.com/rss/index.xml",
        "https://www.wired.com/feed/rss",
        "https://feeds.arstechnica.com/arstechnica/index",
        "https://www.engadget.com/rss.xml",
        "https://www.zdnet.com/news/rss.xml",
        "https://www.cnet.com/rss/news/",
        "https://gizmodo.com/rss",
        "https://mashable.com/feeds/rss/all",
        "https://www.techradar.com/rss",
        "https://www.theinquirer.net/rss",
        "https://thenextweb.com/feed",
        "https://venturebeat.com/feed/",
        "https://readwrite.com/feed/",
        "https://www.digitaltrends.com/feed/",
    ],
    "ai": [
        "https://news.google.com/rss/search?q=AI%20OR%20%22artificial%20intelligence%22%20OR%20LLM%20OR%20OpenAI%20OR%20Anthropic%20when:7d&hl=en-US&gl=US&ceid=US:en",
        "https://venturebeat.com/category/ai/feed/",
        "https://www.technologyreview.com/feed/",
        "https://www.artificialintelligence-news.com/feed/",
        "https://spectrum.ieee.org/rss/artificial-intelligence.xml",
        "https://marktechpost.com/feed/",
        "https://towardsdatascience.com/feed",
        "https://blog.google/technology/ai/rss/",
        "https://blogs.microsoft.com/ai/feed/",
        "https://openai.com/blog/rss.xml",
    ],
    "finance": [
        "https://news.google.com/rss/search?q=markets%20OR%20stocks%20OR%20Federal%20Reserve%20OR%20inflation%20OR%20earnings%20when:7d&hl=en-US&gl=US&ceid=US:en",
        "https://www.marketwatch.com/rss/topstories",
        "https://search.cnbc.com/rs/search/combinedcms/view.xml?id=10000664",
        "https://feeds.bloomberg.com/markets/news.rss",
        "https://www.ft.com/?format=rss",
        "https://www.wsj.com/xml/rss/3_7014.xml",
        "https://finance.yahoo.com/news/rss",
        "https://www.investopedia.com/feed",
        "https://www.forbes.com/markets/feed/",
        "https://seekingalpha.com/market_currents.xml",
    ],
    "hacking": [
        "https://news.google.com/rss/search?q=cybersecurity%20OR%20ransomware%20OR%20data%20breach%20OR%20malware%20when:7d&hl=en-US&gl=US&ceid=US:en",
        "https://feeds.feedburner.com/TheHackersNews",
        "https://www.bleepingcomputer.com/feed/",
        "https://krebsonsecurity.com/feed/",
        "https://www.databreaches.net/feed/",
        "https://www.darkreading.com/rss.xml",
        "https://www.securityweek.com/feed/",
        "https://www.csoonline.com/feed/",
        "https://www.infosecurity-magazine.com/rss/news/",
        "https://cybernews.com/news/rss/",
        "https://www.welivesecurity.com/feed/",
    ],
    "fragment": [
        "https://news.google.com/rss/search?q=Fragment.com%20OR%20%22Telegram%20username%22%20OR%20%22Telegram%20usernames%22%20OR%20%22Telegram%20gifts%22%20TON%20when:14d&hl=en-US&gl=US&ceid=US:en",
        "https://cointelegraph.com/rss",
        "https://www.coindesk.com/arc/outboundfeeds/rss/",
        "https://www.theblock.co/rss.xml",
        "https://decrypt.co/feed",
    ],
    "ogusers": [
        "https://news.google.com/rss/search?q=OGUsers%20OR%20%22account%20trading%22%20OR%20%22stolen%20account%22%20OR%20%22username%20marketplace%22%20when:14d&hl=en-US&gl=US&ceid=US:en",
        "https://www.bleepingcomputer.com/feed/",
        "https://krebsonsecurity.com/feed/",
        "https://www.databreaches.net/feed/",
        "https://feeds.feedburner.com/TheHackersNews",
        "https://www.darkreading.com/rss.xml",
        "https://www.securityweek.com/feed/",
    ],
    "gaming": [
        "https://news.google.com/rss/search?q=gaming%20OR%20esports%20OR%20PlayStation%20OR%20Xbox%20OR%20Nintendo%20when:7d&hl=en-US&gl=US&ceid=US:en",
        "https://feeds.ign.com/ign/all",
        "https://kotaku.com/rss",
        "https://www.pcgamer.com/rss/",
        "https://www.gamespot.com/feeds/news/",
        "https://www.polygon.com/rss/index.xml",
        "https://www.eurogamer.net/feed/news",
        "https://www.gameinformer.com/news.xml",
        "https://www.destructoid.com/feed/",
        "https://www.rockpapershotgun.com/feed",
        "https://venturebeat.com/category/games/feed/",
    ],
})


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ValueError(f"Missing required environment variable: {name}")
    return value


def _float_env(name: str, default: float) -> float:
    raw = os.getenv(name)
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a number") from exc


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc


def _json_env(name: str, default: dict) -> dict:
    raw = os.getenv(name)
    if not raw:
        return default
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{name} must be valid JSON") from exc
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be a JSON object")
    return value


@dataclass(frozen=True)
class SaasSettings:
    platform_bot_token: str
    supabase_url: str
    supabase_service_role_key: str
    groq_api_key: str
    mistral_api_key: str | None = None
    google_ai_api_key: str | None = None
    groq_model: str = "llama-3.1-8b-instant"
    mistral_model: str = "mistral-small-latest"
    nvidia_api_key: str | None = None
    nvidia_model: str = "meta/llama-3.1-8b-instruct"
    gemini_model: str = "gemini-1.5-flash"
    ai_quality_threshold: int = 5
    enable_image_intel: bool = True
    reminder_interval_seconds: int = 21600  # 6 hours
    ltc_wallet_address: str = ""
    ton_wallet_address: str = "UQCQhaI-WT_spBl8CqoLLM6G2umUwqIEl4rnU1E6Bkn78BsB"
    usdt_trc20_wallet_address: str = "TBRqfT4w9c9YhNuyZkGecx9em9FcMtqqG6"
    invoice_expiry_minutes: int = 60
    ltc_confirmations_required: int = 2
    payment_poll_seconds: int = 300
    post_worker_seconds: int = 300
    default_branding_text: str = ""
    default_posts_per_day: int = 3
    admin_usernames: list[str] = field(default_factory=lambda: ["vevoke"])
    category_feeds: dict[str, list[str]] = field(default_factory=lambda: DEFAULT_CATEGORY_FEEDS)


def load_saas_settings() -> SaasSettings:
    load_dotenv()
    return SaasSettings(
        platform_bot_token=_required("PLATFORM_BOT_TOKEN"),
        supabase_url=_required("SUPABASE_URL").rstrip("/"),
        supabase_service_role_key=_required("SUPABASE_SERVICE_ROLE_KEY"),
        groq_api_key=_required("GROQ_API_KEY"),
        mistral_api_key=os.getenv("MISTRAL_API_KEY", "").strip() or None,
        google_ai_api_key=os.getenv("GOOGLE_AI_API_KEY", "").strip() or None,
        groq_model=os.getenv("GROQ_MODEL", "llama-3.1-8b-instant").strip() or "llama-3.1-8b-instant",
        mistral_model=os.getenv("MISTRAL_MODEL", "mistral-small-latest").strip() or "mistral-small-latest",
        nvidia_api_key=os.getenv("NVIDIA_API_KEY", "").strip() or None,
        nvidia_model=os.getenv("NVIDIA_MODEL", "meta/llama-3.1-8b-instruct").strip() or "meta/llama-3.1-8b-instruct",
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-1.5-flash").strip() or "gemini-1.5-flash",
        ai_quality_threshold=_int_env("AI_QUALITY_THRESHOLD", 5),
        enable_image_intel=os.getenv("ENABLE_IMAGE_INTEL", "true").strip().lower() in ("true", "1", "yes"),
        reminder_interval_seconds=_int_env("REMINDER_INTERVAL_SECONDS", 21600),
        ltc_wallet_address=os.getenv("LTC_WALLET_ADDRESS", "").strip(),
        ton_wallet_address=os.getenv("TON_WALLET_ADDRESS", "UQCQhaI-WT_spBl8CqoLLM6G2umUwqIEl4rnU1E6Bkn78BsB").strip(),
        usdt_trc20_wallet_address=os.getenv("USDT_TRC20_WALLET_ADDRESS", os.getenv("TRX_WALLET_ADDRESS", "TBRqfT4w9c9YhNuyZkGecx9em9FcMtqqG6")).strip(),
        invoice_expiry_minutes=_int_env("INVOICE_EXPIRY_MINUTES", 60),
        ltc_confirmations_required=_int_env("LTC_CONFIRMATIONS_REQUIRED", 2),
        payment_poll_seconds=_int_env("PAYMENT_POLL_SECONDS", 300),
        post_worker_seconds=_int_env("POST_WORKER_SECONDS", 300),
        default_branding_text=os.getenv("DEFAULT_BRANDING_TEXT", "").strip(),
        default_posts_per_day=_int_env("DEFAULT_POSTS_PER_DAY", 3),
        admin_usernames=[
            u.strip().lower().lstrip("@")
            for u in os.getenv("ADMIN_USERNAMES", "vevoke").split(",")
            if u.strip()
        ],
        category_feeds=_json_env("CATEGORY_FEEDS_JSON", DEFAULT_CATEGORY_FEEDS),
    )
