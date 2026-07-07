import asyncio
import calendar
from datetime import datetime, timedelta, timezone

from bot_poster import BotPoster, ALERT_EMOJI
from image_brand import brand_image_bytes
from config_saas import SaasSettings
from content_sources import ContentItem, fetch_category_items, fetch_news_image
from custom_scrapers import fetch_fragment_sales, fetch_scammer_gg_reports
from logger import logger
from payments import (
    fetch_ltc_address_transactions,
    find_matching_ltc_payment,
    fetch_ton_address_transactions,
    find_matching_ton_payment,
    fetch_usdt_trc20_transactions,
    find_matching_usdt_trc20_payment,
)
from plans import get_plan
from rewriter import GroqRewriter, enforce_just_in_prefix, clean_gaps
from supabase_client import SupabaseRestClient


async def payment_loop(settings: SaasSettings, db: SupabaseRestClient) -> None:
    while True:
        try:
            await check_pending_crypto_invoices(settings, db)
        except Exception:
            logger.exception("Payment loop failed")
        await asyncio.sleep(settings.payment_poll_seconds)


_REMINDER_TRACK: dict[int, float] = {}  # telegram_user_id -> last reminded timestamp


async def reminder_loop(settings: SaasSettings, db: SupabaseRestClient) -> None:
    """Periodically remind users who haven't set up their channel."""
    while True:
        try:
            configs = await db.select("automation_configs", {"enabled": True})
            now = datetime.now(timezone.utc).timestamp()
            users_to_remind = {}

            for cfg in configs:
                channel = (cfg.get("target_channel") or "").strip()
                uid = cfg["telegram_user_id"]
                if channel:
                    continue
                last = _REMINDER_TRACK.get(uid, 0)
                if now - last < settings.reminder_interval_seconds:
                    continue
                users_to_remind[uid] = cfg

            if users_to_remind:
                promo_line = ""
                try:
                    promos = await db.select("promo_codes")
                    now_dt = datetime.now(timezone.utc)
                    active = None
                    for p in promos:
                        if p.get("uses_count", 0) >= p.get("max_uses", 0):
                            continue
                        if p.get("expires_at"):
                            exp = datetime.fromisoformat(p["expires_at"].replace("Z", "+00:00"))
                            if exp < now_dt:
                                continue
                        active = p
                        break
                    if active:
                        promo_line = (
                            f"\n\n🎟️ Use promo code <b>{active['code']}</b> to get "
                            f"{active['days_grant']} days of {active['plan_code'].upper()} plan!"
                        )
                except Exception:
                    logger.exception("Failed fetching promo codes for reminder")

                from telegram import Bot
                bot = Bot(settings.platform_bot_token)
                for uid, cfg in users_to_remind.items():
                    try:
                        msg = (
                            "👋 <b>Your automation is active but you haven't set a target channel yet!</b>\n\n"
                            "To start posting news automatically:\n"
                            "1. Add this bot as admin to your Telegram channel\n"
                            "2. Reply with <code>/setchannel @yourchannel</code> in our chat\n\n"
                            "Your config is ready to go — just pick a channel and we'll handle the rest!"
                        )
                        if promo_line:
                            msg += promo_line
                        await bot.send_message(chat_id=uid, text=msg, parse_mode="HTML")
                        _REMINDER_TRACK[uid] = now
                        logger.info("Sent channel reminder to user %s", uid)
                    except Exception:
                        logger.exception("Failed sending reminder to user %s", uid)

        except Exception:
            logger.exception("Reminder loop failed")
        await asyncio.sleep(settings.reminder_interval_seconds)


from image_intel import ImageIntel, ImageAnalysis
from rewriter import MultiAIRewriter, enforce_just_in_prefix, clean_gaps

def format_post_text(text: str) -> str:
    if not text:
        return ""
        
    allowed_prefixes = ("JUST IN:", "BREAKING:", "UPDATE:", "ALERT:", "MARKET ALERT:")
    lines = text.splitlines()
    
    if len(lines) > 1:
        first_line = lines[0]
        upper_first = first_line.upper()
        for prefix in allowed_prefixes:
            if upper_first.startswith(prefix):
                # Bold the entire first line (headline)
                lines[0] = f"{ALERT_EMOJI} <b>{first_line}</b>"
                return "\n".join(lines)
                
    # Fallback/Single line formatting
    upper_text = text.upper()
    for prefix in allowed_prefixes:
        if upper_text.startswith(prefix):
            prefix_len = len(prefix)
            rest = text[prefix_len:].strip()
            # E.g. "⚡ <b>JUST IN:</b> rest of text"
            return f"{ALERT_EMOJI} <b>{prefix}</b> {rest}"
            
    return text

async def post_loop(settings: SaasSettings, db: SupabaseRestClient) -> None:
    poster = BotPoster(settings.platform_bot_token)
    rewriter = MultiAIRewriter(
        groq_api_key=settings.groq_api_key,
        groq_model=settings.groq_model,
        mistral_api_key=settings.mistral_api_key,
        mistral_model=settings.mistral_model,
        nvidia_api_key=settings.nvidia_api_key,
        nvidia_model=settings.nvidia_model,
        gemini_api_key=settings.google_ai_api_key,
        gemini_model=settings.gemini_model,
    )
    image_intel = ImageIntel(
        api_key=settings.google_ai_api_key or "",
        model=settings.gemini_model,
    ) if settings.google_ai_api_key and settings.enable_image_intel else None

    while True:
        try:
            await run_due_category_posts(settings, db, poster, rewriter, image_intel)
        except Exception:
            logger.exception("Post worker loop failed")
        await asyncio.sleep(settings.post_worker_seconds)


async def check_pending_crypto_invoices(settings: SaasSettings, db: SupabaseRestClient) -> None:
    invoices = await db.select("invoices", {"status": "pending"})
    if not invoices:
        return

    paid_invoices = await db.select("invoices", {"status": "paid"})
    used_tx_hashes = {
        str(invoice.get("tx_hash"))
        for invoice in paid_invoices
        if invoice.get("tx_hash")
    }
        
    ltc_txs = None
    ton_txs = None
    trx_txs = None

    for invoice in invoices:
        expires_at = datetime.fromisoformat(invoice["expires_at"].replace("Z", "+00:00"))
        if expires_at < datetime.now(timezone.utc):
            await db.update("invoices", {"id": invoice["id"]}, {"status": "expired"})
            continue
            
        asset = invoice.get("crypto_asset", "LTC").upper()
        payment = None
        
        if asset == "LTC":
            if not settings.ltc_wallet_address:
                continue
            if ltc_txs is None:
                try:
                    ltc_txs = await fetch_ltc_address_transactions(settings.ltc_wallet_address)
                except Exception:
                    logger.exception("Failed fetching LTC txs")
                    ltc_txs = []
            payment = find_matching_ltc_payment(
                ltc_txs,
                settings.ltc_wallet_address,
                invoice["crypto_amount"],
                settings.ltc_confirmations_required,
            )
        elif asset == "TON":
            if not settings.ton_wallet_address:
                continue
            if ton_txs is None:
                try:
                    ton_txs = await fetch_ton_address_transactions(settings.ton_wallet_address)
                except Exception:
                    logger.exception("Failed fetching TON txs")
                    ton_txs = []
            payment = find_matching_ton_payment(
                ton_txs,
                settings.ton_wallet_address,
                invoice["crypto_amount"],
            )
        elif asset == "USDT":
            if not settings.usdt_trc20_wallet_address:
                continue
            if trx_txs is None:
                try:
                    trx_txs = await fetch_usdt_trc20_transactions(settings.usdt_trc20_wallet_address)
                except Exception:
                    logger.exception("Failed fetching USDT txs")
                    trx_txs = []
            payment = find_matching_usdt_trc20_payment(
                trx_txs,
                settings.usdt_trc20_wallet_address,
                invoice["crypto_amount"],
            )

        if not payment:
            continue

        tx_hash = payment.get("tx_hash")
        if tx_hash and str(tx_hash) in used_tx_hashes:
            logger.warning("Ignoring already-used payment transaction %s", tx_hash)
            continue
            
        await db.update(
            "invoices",
            {"id": invoice["id"]},
            {
                "status": "paid",
                "tx_hash": tx_hash,
                "paid_at": datetime.now(timezone.utc).isoformat(),
            },
        )
        if tx_hash:
            used_tx_hashes.add(str(tx_hash))
        await activate_subscription(db, invoice)


async def activate_subscription(db: SupabaseRestClient, invoice: dict) -> None:
    now = datetime.now(timezone.utc)
    existing = await db.select(
        "subscriptions",
        {"telegram_user_id": invoice["telegram_user_id"], "status": "active"},
        order="expires_at.desc",
        limit=1,
    )
    if existing and _not_expired(existing[0]["expires_at"]):
        current_expiry = _parse_dt(existing[0]["expires_at"])
        await db.update(
            "subscriptions",
            {"id": existing[0]["id"]},
            {
                "plan_code": invoice["plan_code"],
                "expires_at": _add_month_iso(current_expiry),
                "source_invoice_id": invoice["id"],
            },
        )
    else:
        await db.insert(
            "subscriptions",
            {
                "telegram_user_id": invoice["telegram_user_id"],
                "plan_code": invoice["plan_code"],
                "status": "active",
                "starts_at": now.isoformat(),
                "expires_at": _add_month_iso(now),
                "source_invoice_id": invoice["id"],
            },
        )
    await apply_referral_credit(db, invoice)


async def apply_referral_credit(db: SupabaseRestClient, invoice: dict) -> None:
    users = await db.select(
        "users",
        {"telegram_user_id": invoice["telegram_user_id"]},
        limit=1,
    )
    if not users:
        return
    referrer_id = users[0].get("referrer_telegram_user_id")
    if not referrer_id:
        return

    existing = await db.select(
        "referral_ledger",
        {"source_invoice_id": invoice["id"]},
        limit=1,
    )
    if existing:
        return

    plan = get_plan(invoice["plan_code"])
    credit_usd = round(float(invoice["usd_amount"]) * plan.referral_commission_pct / 100, 2)
    await db.insert(
        "referral_ledger",
        {
            "referrer_telegram_user_id": referrer_id,
            "referred_telegram_user_id": invoice["telegram_user_id"],
            "source_invoice_id": invoice["id"],
            "credit_usd": credit_usd,
            "status": "credited",
        },
    )
    referrers = await db.select("users", {"telegram_user_id": referrer_id}, limit=1)
    if referrers:
        current_credit = float(referrers[0].get("credit_usd") or 0)
        await db.update(
            "users",
            {"telegram_user_id": referrer_id},
            {"credit_usd": round(current_credit + credit_usd, 2)},
        )


import httpx

async def run_due_category_posts(
    settings: SaasSettings,
    db: SupabaseRestClient,
    poster: BotPoster,
    rewriter: MultiAIRewriter,
    image_intel: ImageIntel | None = None,
) -> None:
    # Fetch active subscriptions to determine plan levels
    subscriptions = await db.select("subscriptions", {"status": "active"})
    user_subs = {}
    for sub in subscriptions:
        if _not_expired(sub["expires_at"]):
            user_subs[sub["telegram_user_id"]] = sub

    configs = await db.select("automation_configs", {"enabled": True})
    user_configs_count = {}
    
    for config in configs:
        user_id = config["telegram_user_id"]
        sub = user_subs.get(user_id)
        plan_code = sub["plan_code"] if sub else "free"
        plan = get_plan(plan_code)

        count = user_configs_count.get(user_id, 0)
        if count >= plan.max_channels:
            continue
        user_configs_count[user_id] = count + 1

        if not config.get("target_channel") or not config.get("category"):
            continue

        # Cap posts_per_day by plan limits
        effective_posts_per_day = min(max(1, int(config.get("posts_per_day") or 3)), plan.posts_per_day)

        if not _post_due(config, effective_posts_per_day):
            continue
        feeds = settings.category_feeds.get(config["category"], [])
        items = await _fetch_items_for_category(config["category"], feeds, limit=15)
        
        posted_item = None
        for item in items:
            existing = await db.select(
                "posted_items",
                {
                    "telegram_user_id": config["telegram_user_id"],
                    "fingerprint": item.fingerprint,
                },
                limit=1,
            )
            if existing:
                continue
                
            base_text = f"{item.title}\n\n{item.summary}".strip()
            rewritten = await rewriter.rewrite_text(base_text, category=item.category)
            
            if rewritten is None:
                # Mark skipped item as processed so we don't try it again
                await db.insert(
                    "posted_items",
                    {
                        "telegram_user_id": config["telegram_user_id"],
                        "category": item.category,
                        "fingerprint": item.fingerprint,
                        "source_url": item.url,
                        "posted_at": datetime.now(timezone.utc).isoformat(),
                    },
                )
                continue

            text = enforce_just_in_prefix(rewritten)

            image_url_to_post = item.image_url

            if not image_url_to_post:
                try:
                    found = await fetch_news_image(item.title, item.url)
                    if found:
                        logger.info("Found topic image via Wikipedia for %s", item.title)
                        image_url_to_post = found
                except Exception:
                    pass

            if image_intel and image_url_to_post:
                try:
                    async with httpx.AsyncClient() as client:
                        resp = await client.get(image_url_to_post, timeout=10)
                        if resp.status_code < 400:
                            analysis = await image_intel.analyze(resp.content, text, item.category)
                            if analysis.recommendation == "skip":
                                logger.warning("Skipping post due to NSFW or extreme spam image content")
                                await db.insert(
                                    "posted_items",
                                    {
                                        "telegram_user_id": config["telegram_user_id"],
                                        "category": item.category,
                                        "fingerprint": item.fingerprint,
                                        "source_url": item.url,
                                        "posted_at": datetime.now(timezone.utc).isoformat(),
                                    },
                                )
                                continue
                            elif analysis.recommendation == "post_text_only":
                                image_url_to_post = None

                            if analysis.visual_caption and analysis.relevance_score >= 5:
                                text += f"\n\n📊 <i>{analysis.visual_caption}</i>"
                            if analysis.extracted_text and analysis.relevance_score >= 5:
                                text += f"\n\n📌 <b>Key Data:</b>\n<i>{analysis.extracted_text}</i>"
                except Exception:
                    logger.exception("Failed to download or analyze image, falling back")

            text = format_post_text(text)

            if plan_code == "free":
                branding = "Powered by @Axoraopsbot"
            else:
                branding_config = (config.get("branding_text") or "").strip()
                if branding_config.lower() in ("none", "empty"):
                    branding = ""
                else:
                    branding = branding_config or settings.default_branding_text

            if branding and branding.lower() not in text.lower():
                # If branding already contains HTML (premium emojis, bold, italic) render it raw;
                # otherwise wrap in <i> for the default italic style.
                if "<" in branding and ">" in branding:
                    text = f"{text}\n\n{branding}"
                else:
                    text = f"{text}\n\n<i>{branding}</i>"

            # Normalize all spacing gaps
            text = clean_gaps(text)
                
            show_source = config.get("show_source", True)
            source_url_for_post = item.url if show_source else None

            channels = [c.strip() for c in config["target_channel"].split(",") if c.strip()]
            # Limit target channels to plan limits
            channels = channels[:plan.max_channels]

            # ── Image branding: download raw image once if Pro ──
            raw_image_bytes = None
            branding_config = (config.get("branding_text") or "").strip()
            wants_watermark = plan_code != "free" and branding_config.lower() not in ("none", "empty")
            
            if image_url_to_post and wants_watermark:
                try:
                    async with httpx.AsyncClient(timeout=15) as dl_client:
                        img_resp = await dl_client.get(image_url_to_post, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"})
                        if img_resp.status_code < 400:
                            raw_image_bytes = img_resp.content
                except Exception:
                    logger.warning("Image download for branding failed")
                    raw_image_bytes = None

            posted_any_channel = False
            for channel in channels:
                branded_bytes = None
                if raw_image_bytes:
                    try:
                        import re
                        # Clean channel name for watermark (e.g. '@fineclaimed')
                        clean_channel = re.sub(r"<[^>]*>", "", channel).strip()
                        if clean_channel:
                            branded_bytes = brand_image_bytes(raw_image_bytes, clean_channel)
                    except Exception:
                        logger.warning(f"Image branding failed for channel {channel}")
                        branded_bytes = None

                try:
                    if branded_bytes:
                        await poster.post(channel, text, image_bytes=branded_bytes, source_url=source_url_for_post)
                    else:
                        await poster.post(channel, text, image_url=image_url_to_post, source_url=source_url_for_post)
                    posted_any_channel = True
                except Exception:
                    logger.exception(f"Failed to post to channel {channel}")
                    
            if posted_any_channel:
                posted_item = item
                await db.insert(
                    "posted_items",
                    {
                        "telegram_user_id": config["telegram_user_id"],
                        "category": item.category,
                        "fingerprint": item.fingerprint,
                        "source_url": item.url,
                        "posted_at": datetime.now(timezone.utc).isoformat(),
                    },
                )
                break
                
        if posted_item:
            await db.update(
                "automation_configs",
                {"id": config["id"]},
                {"last_posted_at": datetime.now(timezone.utc).isoformat()},
            )


async def _fetch_items_for_category(
    category: str,
    feed_urls: list[str],
    limit: int = 15,
) -> list[ContentItem]:
    """
    Fetch content for a category from RSS feeds PLUS any custom scrapers
    registered for that category (Fragment.com, scammer.gg).
    """
    items = await fetch_category_items(category, feed_urls, limit=limit)

    if category == "fragment":
        try:
            scraped = await fetch_fragment_sales(
                category=category,
                min_ton=500.0,   # ≈ $2,500+ at current TON prices
                limit=5,
            )
            # Prepend scraped items so they get priority (most newsworthy)
            items = scraped + items
        except Exception:
            logger.exception("Fragment custom scraper error — falling back to RSS only")

    elif category == "ogusers":
        try:
            scraped = await fetch_scammer_gg_reports(
                category=category,
                min_usd=10_000.0,  # Only post when scam exceeds $10k
                limit=5,
            )
            items = scraped + items
        except Exception:
            logger.exception("scammer.gg custom scraper error — falling back to RSS only")

    return items[:limit]


async def first_unposted_item(
    db: SupabaseRestClient,
    telegram_user_id: int,
    items: list[ContentItem],
) -> ContentItem | None:
    for item in items:
        existing = await db.select(
            "posted_items",
            {
                "telegram_user_id": telegram_user_id,
                "fingerprint": item.fingerprint,
            },
            limit=1,
        )
        if not existing:
            return item
    return None


async def build_post_text(rewriter: GroqRewriter, item: ContentItem, branding_text: str) -> str:
    base = f"{item.title}\n\n{item.summary}".strip()
    rewritten = await rewriter.rewrite_text(base, category=item.category)
    body = enforce_just_in_prefix(rewritten or base)
    return body


def _not_expired(value: str) -> bool:
    expires_at = _parse_dt(value)
    return expires_at > datetime.now(timezone.utc)


def _post_due(config: dict, posts_per_day: int | None = None) -> bool:
    if posts_per_day is None:
        posts_per_day = max(1, int(config.get("posts_per_day") or 1))
    last_posted_at = config.get("last_posted_at")
    if not last_posted_at:
        return True
    interval = timedelta(hours=24 / posts_per_day)
    return datetime.now(timezone.utc) - _parse_dt(last_posted_at) >= interval


def _parse_dt(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed


def _add_month_iso(start: datetime) -> str:
    year = start.year + (1 if start.month == 12 else 0)
    month = 1 if start.month == 12 else start.month + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return start.replace(year=year, month=month, day=day).isoformat()
