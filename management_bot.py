from datetime import datetime, timezone, timedelta
from decimal import Decimal
import asyncio
import re
from typing import Any

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes

from admin_panel import AdminPanel
from config_saas import SaasSettings
from logger import logger
from payments import build_invoice_quote, fetch_crypto_usd_price
from plans import PLANS, get_plan
from supabase_client import SupabaseRestClient


SPACESHIP_CUSTOM_EMOJI_ID = "5472401690793614752"
MDV2_SPECIAL_RE = re.compile(r"([_*\[\]()~`>#+\-=|{}.!\\])")


def _mdv2(text: Any) -> str:
    return MDV2_SPECIAL_RE.sub(r"\\\1", str(text))


def _custom_emoji(fallback: str, emoji_id: str) -> str:
    return f"![{_mdv2(fallback)}](tg://emoji?id={emoji_id})"


# ─── Emoji map ───
E = {
    "logo":       "🚀",
    "dash":       "🚀",
    "balance":    "💰",
    "plan":       "📊",
    "channel":    "📢",
    "category":   "📂",
    "wallet":     "💰",
    "ref":        "🔗",
    "settings":   "⚙️",
    "help":       "❓",
    "back":       "←",
    "add":        "➕",
    "remove":     "❌",
    "check":      "✅",
    "cross":      "❌",
    "star":       "⭐",
    "diamond":    "💎",
    "circle":     "🔵",
    "arrow":      "▸",
    "line":       "━",
    "pause":      "⏸️",
    "play":       "▶️",
    "lock":       "🔒",
    "crown":      "👑",
    "link":       "🔗",
    "users":      "👥",
    "earn":       "💵",
    "crypto":     "🪙",
    "finance":    "💹",
    "tech":       "💻",
    "ai":         "🤖",
    "active":     "✅",
    "inactive":   "⭕",
    "separator":  "━━━━━━━━━━━━━━━━━━━━━",
}


def _format_expiry(value: str) -> str:
    if not value:
        return ""
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.strftime("%d %b %Y")
    except Exception:
        return ""


_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _strip_html(text: str) -> str:
    """Remove HTML tags so text is safe to embed in a Markdown caption."""
    return _HTML_TAG_RE.sub("", text or "").strip()


# Human-readable display names for category codes
CAT_LABELS: dict[str, str] = {
    "crypto":   "Crypto",
    "finance":  "Finance",
    "tech":     "Tech",
    "ai":       "AI",
    "hacking":  "Hacking",
    "gaming":   "Gaming",
    "fragment": "Usernames",
    "ogusers":  "OGU",
}


def _cat_label(code: str | None) -> str:
    """Return the human-readable label for a category code."""
    if not code:
        return "None"
    return CAT_LABELS.get(code.lower(), code.capitalize())


class ManagementBot:
    def __init__(self, settings: SaasSettings, db: SupabaseRestClient) -> None:
        self.settings = settings
        self.db = db
        self.admin = AdminPanel(settings, db)

    def build_application(self) -> Application:
        app = Application.builder().token(self.settings.platform_bot_token).build()
        app.add_handler(CommandHandler("start", self.start))
        app.add_handler(CommandHandler("admin", self.admin.admin_command))
        app.add_handler(CallbackQueryHandler(self.handle_callback))
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_message))
        return app

    # ─── /start ────────────────────────────────────────────────
    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user = update.effective_user
        if user is None or update.message is None:
            return

        referrer_code = context.args[0] if context.args else None
        await self._upsert_user(user.id, user.username, referrer_code)

        # Clear state and cache
        context.user_data["state"] = None
        context.user_data["cache"] = None

        banner_path = "axora_banner.png"
        caption, reply_markup = await self._render_dashboard(user.id, context)

        try:
            with open(banner_path, "rb") as f:
                sent_msg = await update.message.reply_photo(
                    photo=f,
                    caption=caption,
                    reply_markup=reply_markup,
                    parse_mode="MarkdownV2"
                )
            context.user_data["menu_message_id"] = sent_msg.message_id
        except Exception:
            sent_msg = await update.message.reply_text(
                text=caption,
                reply_markup=reply_markup,
                parse_mode="MarkdownV2"
            )
            context.user_data["menu_message_id"] = sent_msg.message_id


    # ─── Callback router ──────────────────────────────────────
    async def handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        if query is None:
            return

        # Route admin callbacks first
        if query.data and query.data.startswith("adm_"):
            await self.admin.handle_callback(update, context)
            return

        user_id = update.effective_user.id
        data = query.data or ""

        # Check subscription purchase restrictions
        if data.startswith("buy_") or data.startswith("pay_"):
            parts = data.split("_")
            plan_code = parts[1]
            cache = await self._get_cached_data(user_id, context)
            has_sub = self._has_active_sub(cache)
            current_plan = cache["sub_data"].get("plan_code") if has_sub else None

            if current_plan == "pro":
                await query.answer(text="❌ You already have an active Pro subscription.", show_alert=True)
                return
            elif current_plan == "basic" and plan_code == "basic":
                await query.answer(text="❌ You already have an active Basic subscription.", show_alert=True)
                return

        await query.answer()

        # Clear input state on navigation
        context.user_data["state"] = None

        try:
            if data == "menu":
                caption, reply_markup = await self._render_dashboard(user_id, context)
                await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="MarkdownV2")

            elif data == "channels":
                caption, reply_markup = await self._render_channels(user_id, context)
                await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")

            elif data == "add_channel":
                context.user_data["state"] = "WAITING_CHANNEL_INPUT"
                caption = (
                    f"{E['add']} *Add Channel*\n\n"
                    "Send the channel username (e.g. `@mychannel`):\n\n"
                    f"{E['arrow']} Make sure this bot is added as *Admin* with posting permissions first."
                )
                keyboard = [
                    [InlineKeyboardButton(f"{E['back']} Channels", callback_data="channels")]
                ]
                await query.edit_message_caption(caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")

            elif data.startswith("remove_chan_"):
                target_chan = data.removeprefix("remove_chan_")
                await self.db.delete("automation_configs", {"telegram_user_id": user_id, "target_channel": target_chan})
                context.user_data["cache"] = None
                caption, reply_markup = await self._render_channels(user_id, context)
                await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")

            elif data.startswith("manage_chan_"):
                target_chan = data.removeprefix("manage_chan_")
                context.user_data["manage_channel"] = target_chan
                caption, reply_markup = await self._render_channel_settings(user_id, target_chan, context)
                await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")

            elif data == "categories":
                target_chan = context.user_data.get("manage_channel")
                if not target_chan:
                    return
                caption, reply_markup = await self._render_categories(user_id, target_chan, context)
                await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")

            elif data.startswith("cat_"):
                target_chan = context.user_data.get("manage_channel")
                if not target_chan:
                    return
                category = data.split("_", 1)[1]
                await self._upsert_config(user_id, target_chan, {"category": category})
                context.user_data["cache"] = None
                caption, reply_markup = await self._render_categories(user_id, target_chan, context)
                await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")

            elif data == "wallet":
                caption, reply_markup = await self._render_wallet(user_id, context)
                await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")

            elif data == "purchase_history":
                caption, reply_markup = await self._render_purchase_history(user_id, context)
                await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")

            elif data == "claim_promo":
                context.user_data["state"] = "WAITING_PROMO_INPUT"
                caption = (
                    "🎫 *Redeem Promo Code*\n\n"
                    "Please enter your promo code to activate or extend your subscription:"
                )
                keyboard = [
                    [InlineKeyboardButton(f"{E['back']} Wallet", callback_data="wallet")]
                ]
                await query.edit_message_caption(caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")

            elif data == "plans":
                caption, reply_markup = await self._render_plans(user_id, context)
                await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")

            elif data.startswith("buy_"):
                plan_code = data.split("_", 1)[1]
                caption, reply_markup = await self._render_currency_select(user_id, context, plan_code)
                await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")

            elif data.startswith("pay_balance_"):
                plan_code = data.removeprefix("pay_balance_")
                await self._handle_pay_balance(query, user_id, plan_code, context)

            elif data.startswith("pay_"):
                parts = data.split("_")
                plan_code = parts[1]
                asset = parts[2].upper()
                caption, reply_markup = await self._handle_buy(user_id, plan_code, asset, context)
                await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")

            elif data.startswith("check_invoice_"):
                invoice_id = data.removeprefix("check_invoice_")
                await self._handle_check_invoice(query, invoice_id, context)

            elif data == "referral":
                caption, reply_markup = await self._render_referral(user_id, context)
                await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")

            elif data == "settings":
                target_chan = context.user_data.get("manage_channel")
                if not target_chan:
                    return
                caption, reply_markup = await self._render_channel_settings(user_id, target_chan, context)
                await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")

            elif data == "change_branding":
                target_chan = context.user_data.get("manage_channel")
                if not target_chan:
                    return
                cache = await self._get_cached_data(user_id, context)
                if not self._has_active_sub(cache):
                    await self._show_sub_required(query, "change branding", "settings")
                    return
                context.user_data["state"] = "WAITING_BRANDING_INPUT"
                caption = (
                    f"◈ *Change Branding for {target_chan}*\n\n"
                    "Send your custom branding text. This appears at the bottom of all automated posts.\n\n"
                    f"{E['arrow']} Example: `Follow @MyChannel`\n"
                    f"{E['arrow']} Send `none` to disable branding."
                )
                keyboard = [
                    [InlineKeyboardButton(f"{E['back']} Channel Settings", callback_data="settings")]
                ]
                await query.edit_message_caption(caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")

            elif data == "change_posts":
                target_chan = context.user_data.get("manage_channel")
                if not target_chan:
                    return
                cache = await self._get_cached_data(user_id, context)
                has_sub = self._has_active_sub(cache)
                plan = get_plan(cache["sub_data"].get("plan_code", "free") if has_sub else "free")
                max_posts = plan.posts_per_day
                context.user_data["state"] = "WAITING_POSTS_INPUT"
                caption = (
                    f"◈ *Posts Per Day for {target_chan}*\n\n"
                    f"Your plan allows up to *{max_posts}* posts/day.\n"
                    f"Send a number between *1* and *{max_posts}*."
                )
                keyboard = [
                    [InlineKeyboardButton(f"{E['back']} Channel Settings", callback_data="settings")]
                ]
                await query.edit_message_caption(caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")

            elif data == "toggle_automation":
                target_chan = context.user_data.get("manage_channel")
                if not target_chan:
                    return
                cache = await self._get_cached_data(user_id, context)
                configs = cache["configs"]
                conf = next((c for c in configs if c.get("target_channel") == target_chan), {})
                current_enabled = conf.get("enabled", True)
                await self._upsert_config(user_id, target_chan, {"enabled": not current_enabled})
                context.user_data["cache"] = None
                caption, reply_markup = await self._render_channel_settings(user_id, target_chan, context)
                await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")

            elif data == "toggle_source":
                target_chan = context.user_data.get("manage_channel")
                if not target_chan:
                    return
                cache = await self._get_cached_data(user_id, context)
                configs = cache["configs"]
                conf = next((c for c in configs if c.get("target_channel") == target_chan), {})
                current_source = conf.get("show_source", True)
                await self._upsert_config(user_id, target_chan, {"show_source": not current_source})
                context.user_data["cache"] = None
                caption, reply_markup = await self._render_channel_settings(user_id, target_chan, context)
                await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")

            elif data == "help" or data.startswith("help_"):
                page_idx = 0
                if data.startswith("help_"):
                    try:
                        page_idx = int(data.split("_")[1])
                    except (IndexError, ValueError):
                        page_idx = 0
                caption, reply_markup = await self._render_help(user_id, context, page_idx)
                await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")

            elif data == "noop":
                pass

        except Exception:
            # If any render fails, fall back to dashboard
            try:
                caption, reply_markup = await self._render_dashboard(user_id, context)
                await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="MarkdownV2")
            except Exception:
                pass

    # ─── Text input handler ────────────────────────────────────
    async def handle_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user = update.effective_user
        if user is None or update.message is None or not update.message.text:
            return

        # Route admin text states first
        state = context.user_data.get("state")
        if state and state.startswith("ADMIN_"):
            await self.admin.handle_message(update, context)
            return

        if not state:
            return

        user_id = user.id
        text = update.message.text.strip()
        menu_msg_id = context.user_data.get("menu_message_id")

        try:
            await context.bot.delete_message(chat_id=update.effective_chat.id, message_id=update.message.message_id)
        except Exception:
            pass

        if state == "WAITING_CHANNEL_INPUT":
            cache = await self._get_cached_data(user_id, context)
            configs = cache["configs"]
            has_sub = self._has_active_sub(cache)
            plan_code = cache["sub_data"].get("plan_code", "free") if has_sub else "free"
            plan = get_plan(plan_code)
            max_ch = plan.max_channels

            channels = [c.get("target_channel") for c in configs]

            if len(channels) >= max_ch:
                await self._send_input_error(
                    update, context,
                    f"{E['cross']} Maximum channel limit reached ({max_ch}/{max_ch}) for your plan.",
                    "channels"
                )
                return

            if not text.startswith("@") and not text.startswith("-100"):
                if text.replace("_", "").isalnum():
                    text = f"@{text}"
                else:
                    await self._send_input_error(
                        update, context,
                        f"{E['cross']} Invalid format. Must start with @.",
                        "channels"
                    )
                    return

            if text in channels:
                await self._send_input_error(
                    update, context,
                    f"{E['cross']} Channel `{text}` is already connected.",
                    "channels"
                )
                return

            try:
                chat = await context.bot.get_chat(text)
                if chat.type != "channel":
                    await self._send_input_error(
                        update, context,
                        f"{E['cross']} Provided chat is not a channel.",
                        "channels"
                    )
                    return
                
                member = await context.bot.get_chat_member(chat.id, context.bot.id)
                if member.status not in ("administrator", "creator"):
                    await self._send_input_error(
                        update, context,
                        f"{E['cross']} Bot is not admin in that channel. Add the bot as admin and try again.",
                        "channels"
                    )
                    return
                
                if member.status == "administrator" and not getattr(member, "can_post_messages", True):
                    await self._send_input_error(
                        update, context,
                        f"{E['cross']} Bot lacks 'Post Messages' permission. Enable it and try again.",
                        "channels"
                    )
                    return
            except Exception:
                await self._send_input_error(
                    update, context,
                    f"{E['cross']} Cannot access `{text}`. Check the username and bot permissions.",
                    "channels"
                )
                return

            await self._upsert_config(user_id, text, {})
            context.user_data["cache"] = None

            if menu_msg_id:
                caption, reply_markup = await self._render_channels(user_id, context)
                caption = f"{E['check']} *Channel connected!*\n\n{caption}"
                try:
                    await context.bot.edit_message_caption(
                        chat_id=update.effective_chat.id,
                        message_id=menu_msg_id,
                        caption=caption,
                        reply_markup=reply_markup,
                        parse_mode="Markdown"
                    )
                    return
                except Exception:
                    pass
            await update.message.reply_text(f"Connected channel {text} successfully!")

        elif state == "WAITING_PROMO_INPUT":
            code = text.upper()
            rows = await self.db.select("promo_codes", {"code": code}, limit=1)
            if not rows:
                await self._send_input_error(
                    update, context,
                    f"{E['cross']} Invalid promo code. Check spelling and try again.",
                    "wallet"
                )
                return
            promo = rows[0]

            if promo.get("expires_at"):
                exp = datetime.fromisoformat(promo["expires_at"].replace("Z", "+00:00"))
                if exp < datetime.now(timezone.utc):
                    await self._send_input_error(
                        update, context,
                        f"{E['cross']} This promo code has expired.",
                        "wallet"
                    )
                    return

            if promo["uses_count"] >= promo["max_uses"]:
                await self._send_input_error(
                    update, context,
                    f"{E['cross']} This promo code has reached its usage limit.",
                    "wallet"
                )
                return

            claims = await self.db.select("promo_claims", {
                "promo_code_id": promo["id"],
                "telegram_user_id": user_id
            }, limit=1)
            if claims:
                await self._send_input_error(
                    update, context,
                    f"{E['cross']} You have already claimed this promo code.",
                    "wallet"
                )
                return

            await self.db.update("promo_codes", {"id": promo["id"]}, {
                "uses_count": promo["uses_count"] + 1
            })
            await self.db.insert("promo_claims", {
                "promo_code_id": promo["id"],
                "telegram_user_id": user_id
            })

            plan_code = promo["plan_code"]
            days = promo["days_grant"]
            now = datetime.now(timezone.utc)
            
            from saas_worker import _parse_dt, _not_expired
            existing = await self.db.select(
                "subscriptions",
                {"telegram_user_id": user_id, "status": "active"},
                order="expires_at.desc",
                limit=1,
            )

            if existing and _not_expired(existing[0]["expires_at"]):
                current_expiry = _parse_dt(existing[0]["expires_at"])
                new_expiry = current_expiry + timedelta(days=days)
                await self.db.update(
                    "subscriptions",
                    {"id": existing[0]["id"]},
                    {
                        "plan_code": plan_code,
                        "expires_at": new_expiry.isoformat(),
                    },
                )
            else:
                new_expiry = now + timedelta(days=days)
                await self.db.insert(
                    "subscriptions",
                    {
                        "telegram_user_id": user_id,
                        "plan_code": plan_code,
                        "status": "active",
                        "starts_at": now.isoformat(),
                        "expires_at": new_expiry.isoformat(),
                    },
                )

            context.user_data["cache"] = None

            if menu_msg_id:
                caption, reply_markup = await self._render_wallet(user_id, context)
                caption = (
                    f"🎉 *Promo Code Redeemed!*\n"
                    f"Code `{code}` has been successfully applied.\n"
                    f"🎁 *Reward:* {days} days of *{plan_code.upper()}* plan!\n\n"
                    f"{caption}"
                )
                try:
                    await context.bot.edit_message_caption(
                        chat_id=update.effective_chat.id,
                        message_id=menu_msg_id,
                        caption=caption,
                        reply_markup=reply_markup,
                        parse_mode="Markdown"
                    )
                    return
                except Exception:
                    pass
            await update.message.reply_text(f"Redeemed promo code! Granted {days} days of {plan_code.upper()} plan.")

        elif state == "WAITING_BRANDING_INPUT":
            target_chan = context.user_data.get("manage_channel")
            if not target_chan:
                return
            # Use text_html to preserve premium emojis (<tg-emoji>) and bold/italic formatting
            raw_text = text.strip()  # plain text for none/empty check
            html_text = (update.message.text_html or "").strip()
            branding_val = "none" if raw_text.lower() in ("none", "empty") else html_text
            await self._upsert_config(user_id, target_chan, {"branding_text": branding_val})
            context.user_data["cache"] = None

            if menu_msg_id:
                caption, reply_markup = await self._render_channel_settings(user_id, target_chan, context)
                caption = f"{E['check']} *Branding updated!*\n\n{caption}"
                try:
                    await context.bot.edit_message_caption(
                        chat_id=update.effective_chat.id,
                        message_id=menu_msg_id,
                        caption=caption,
                        reply_markup=reply_markup,
                        parse_mode="Markdown"
                    )
                    return
                except Exception:
                    pass
            await update.message.reply_text("Branding updated successfully!")

        elif state == "WAITING_POSTS_INPUT":
            cache = await self._get_cached_data(user_id, context)
            has_sub = self._has_active_sub(cache)
            plan_code = cache["sub_data"].get("plan_code", "free") if has_sub else "free"
            plan = get_plan(plan_code)
            max_posts = plan.posts_per_day

            try:
                posts_val = int(text)
                if not (1 <= posts_val <= max_posts):
                    raise ValueError()
            except ValueError:
                await self._send_input_error(
                    update, context,
                    f"{E['cross']} Enter a number between 1 and {max_posts}.",
                    "settings"
                )
                return

            target_chan = context.user_data.get("manage_channel")
            if not target_chan:
                return
            await self._upsert_config(user_id, target_chan, {"posts_per_day": posts_val})
            context.user_data["cache"] = None

            if menu_msg_id:
                caption, reply_markup = await self._render_channel_settings(user_id, target_chan, context)
                caption = f"{E['check']} *Posts per day → {posts_val}*\n\n{caption}"
                try:
                    await context.bot.edit_message_caption(
                        chat_id=update.effective_chat.id,
                        message_id=menu_msg_id,
                        caption=caption,
                        reply_markup=reply_markup,
                        parse_mode="Markdown"
                    )
                    return
                except Exception:
                    pass
            await update.message.reply_text("Posts per day updated successfully!")

    # ─── Helpers ───────────────────────────────────────────────
    def _has_active_sub(self, cache: dict) -> bool:
        sub = cache.get("sub_data", {})
        if not sub or not sub.get("plan_code"):
            return False
        expires = sub.get("expires_at")
        if not expires:
            return False
        from saas_worker import _parse_dt, _not_expired
        return _not_expired(expires)

    async def _show_sub_required(self, query: Any, feature: str, back_target: str) -> None:
        caption = (
            f"{E['lock']} *Subscription Required*\n\n"
            f"You need an active plan to {feature}.\n\n"
            f"{E['arrow']} Subscribe to unlock all features."
        )
        keyboard = [
            [InlineKeyboardButton(f"{E['star']} View Plans", callback_data="plans")],
            [InlineKeyboardButton(f"{E['back']} Back", callback_data=back_target)]
        ]
        await query.edit_message_caption(caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")

    async def _get_cached_data(self, user_id: int, context: ContextTypes.DEFAULT_TYPE, force: bool = False) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        cache = context.user_data.get("cache")
        if cache and not force:
            timestamp = cache.get("timestamp")
            if timestamp and (now - timestamp).total_seconds() < 10:
                return cache

        user_data, configs, sub_data, (ref_count, ref_earned) = await asyncio.gather(
            self._get_user_data(user_id),
            self._get_config_data(user_id),
            self._get_active_subscription(user_id),
            self._get_referral_stats(user_id)
        )
        cache = {
            "user_data": user_data,
            "configs": configs,
            "sub_data": sub_data,
            "ref_count": ref_count,
            "ref_earned": ref_earned,
            "timestamp": now
        }
        context.user_data["cache"] = cache
        return cache

    # ─── Screen renderers ──────────────────────────────────────

    async def _render_dashboard(self, user_id: int, context: ContextTypes.DEFAULT_TYPE) -> tuple[str, InlineKeyboardMarkup]:
        cache = await self._get_cached_data(user_id, context)
        user_data = cache["user_data"]
        configs = cache["configs"]
        sub_data = cache["sub_data"]

        try:
            balance = f"{float(user_data.get('credit_usd') or 0.0)}"
        except ValueError:
            balance = "0.0"
            
        has_sub = self._has_active_sub(cache)

        if has_sub:
            plan = get_plan(sub_data.get("plan_code", "free"))
            expiry_str = ""
            expires_at = sub_data.get("expires_at")
            if expires_at:
                formatted_expiry = _format_expiry(expires_at)
                if formatted_expiry:
                    expiry_str = f" (Expires: {formatted_expiry})"
            plan_str = f"{plan.name}{expiry_str}"
            max_ch = plan.max_channels
        else:
            plan = get_plan("free")
            plan_str = plan.name
            max_ch = plan.max_channels

        ch_str = f"{len(configs)}/{max_ch} connected"

        if len(configs) == 0:
            cat_str = "Not set"
        elif len(configs) == 1:
            cat_str = _cat_label(configs[0].get("category"))
        else:
            cat_str = "Multiple"
            
        # Determine Onboarding State
        missing_category = False
        for c in configs:
            if not c.get("category"):
                missing_category = True
                break
                
        if len(configs) == 0:
            onboarding_widget = (
                f"\n\n👇 *{_mdv2('Getting Started (1/3)')}* 👇\n"
                f'{_mdv2("You do not have any channels connected yet!")}\n'
                f"{_mdv2('Tap')} *{_mdv2('📢 Channels Setup')}* {_mdv2('below to add your first channel.')}"
            )
        elif missing_category:
            onboarding_widget = (
                f"\n\n👇 *{_mdv2('Getting Started (2/3)')}* 👇\n"
                f"{_mdv2('Channel connected! Now tell Axora what content to post.')}\n"
                f"{_mdv2('Tap')} *{_mdv2('📢 Channels Setup')}* {_mdv2('➔ select your channel ➔ tap')} *{_mdv2('📂 Category')}*{_mdv2('.')}"
            )
        elif not has_sub:
            onboarding_widget = (
                f"\n\n👇 *{_mdv2('Getting Started (3/3)')}* 👇\n"
                f"{_mdv2('Your channel is ready! To activate 24/7 automation and unlock premium AI features, upgrade your plan.')}\n"
                f"{_mdv2('Tap')} *{_mdv2('📊 Plans')}* {_mdv2('below to subscribe.')}"
            )
        else:
            onboarding_widget = (
                f"\n\n🟢 *{_mdv2('All Systems Go!')}*\n"
                f"{_mdv2('Your automation is running smoothly.')}\n"
                f"{_mdv2('Quick tip: open')} *{_mdv2('Channel Settings')}* {_mdv2('anytime to pause posts, change category, or tune posts/day.')}"
            )

        caption = (
            f"{_custom_emoji('🚀', SPACESHIP_CUSTOM_EMOJI_ID)} *{_mdv2('Welcome to Axora Dashboard')}*\n\n"
            f"{_mdv2('The #1 automated Telegram channel content bot.')}\n"
            f"🧠 *{_mdv2('Powered by Multi-AI & Vision Intelligence')}*\n\n"
            f"💰 {_mdv2('Balance:')} ${_mdv2(balance)}\n"
            f"📊 {_mdv2('Plan:')} {_mdv2(plan_str)}\n"
            f"📢 {_mdv2('Channels:')} {_mdv2(ch_str)}\n"
            f"📂 {_mdv2('Category:')} {_mdv2(cat_str)}"
            f"{onboarding_widget}"
        )

        keyboard = [
            [
                InlineKeyboardButton("📢 Channels Setup", callback_data="channels"),
            ],
            [
                InlineKeyboardButton("💰 Wallet", callback_data="wallet"),
                InlineKeyboardButton("📊 Plans", callback_data="plans"),
            ],
            [
                InlineKeyboardButton("🔗 Referrals", callback_data="referral"),
                InlineKeyboardButton("❓ Quick Guide", callback_data="help"),
            ],
            [
                InlineKeyboardButton("🎫 Promo Code", callback_data="claim_promo"),
            ]
        ]
        return caption, InlineKeyboardMarkup(keyboard)

    async def _render_channels(self, user_id: int, context: ContextTypes.DEFAULT_TYPE) -> tuple[str, InlineKeyboardMarkup]:
        cache = await self._get_cached_data(user_id, context)
        has_sub = self._has_active_sub(cache)
        
        # Get active plan limits
        plan_code = cache["sub_data"].get("plan_code", "free") if has_sub else "free"
        plan = get_plan(plan_code)
        max_ch = plan.max_channels

        configs = cache["configs"]
        channels = [c.get("target_channel") for c in configs]

        ch_lines = []
        for i, config in enumerate(configs, 1):
            ch = config.get("target_channel")
            raw_cat = config.get("category")
            cat = _cat_label(raw_cat) if raw_cat else "⚠️ Missing Category"
            if not raw_cat:
                status = "🟡 Setup Pending"
            else:
                status = f"{E['active']} On" if config.get("enabled", True) else f"{E['pause']} Paused"
            ch_lines.append(f"{i}. `{ch}` \n    └ {cat} | {status}")
            
        if not ch_lines:
            ch_lines.append("No channels connected.")

        status_overall = f"{E['active']} Active" if channels else f"{E['inactive']} Not connected"

        sub_note = ""
        if not has_sub:
            sub_note = (
                f"\n{E['arrow']} _You can set up your channel now, but_\n"
                f"_automation requires an active subscription._\n"
            )

        caption = (
            f"{E['channel']} *Channels ({len(channels)}/{max_ch})*\n"
            f"{E['separator']}\n\n"
            f"Status: {status_overall}\n\n"
            f"*Connected Channels*:\n" + "\n".join(ch_lines) + "\n"
            f"{sub_note}\n"
            f"{E['arrow']} Add bot as admin to channel ➔ tap Add Channel ➔ send @username\n\n"
            f"Quick tip: after adding a channel, open *Manage* to choose its category and posting speed.\n\n"
            f"{E['separator']}"
        )

        buttons = []
        # Manage buttons for each channel
        for ch in channels:
            buttons.append([InlineKeyboardButton(f"⚙️ Manage {ch}", callback_data=f"manage_chan_{ch}")])

        # Add Channel button if under limit
        if len(channels) < max_ch:
            buttons.append([InlineKeyboardButton(f"{E['add']} Add Channel", callback_data="add_channel")])
        else:
            buttons.append([InlineKeyboardButton(f"⚠️ Limit Reached ({max_ch}/{max_ch})", callback_data="noop")])

        buttons.append([InlineKeyboardButton(f"{E['back']} Menu", callback_data="menu")])

        return caption, InlineKeyboardMarkup(buttons)

    async def _render_categories(self, user_id: int, target_chan: str, context: ContextTypes.DEFAULT_TYPE) -> tuple[str, InlineKeyboardMarkup]:
        cache = await self._get_cached_data(user_id, context)
        configs = cache["configs"]
        conf = next((c for c in configs if c.get("target_channel") == target_chan), {})
        current_category = conf.get("category")

        cat_str = _cat_label(current_category) if current_category else "Not set"

        caption = (
            f"{E['category']} *Category for {target_chan}*\n"
            f"{E['separator']}\n\n"
            f"Current: *{cat_str}*\n\n"
            f"Select what content this channel receives:\n\n"
            f"Quick tip: Crypto includes BTC, ETH, SOL, TON, Pump.fun, DeFi, memecoins, exchanges, and market news.\n\n"
            f"{E['separator']}"
        )

        cat_map = [
            ("Crypto",     "crypto",    E["crypto"]),
            ("Finance",    "finance",   E["finance"]),
            ("Tech",       "tech",      E["tech"]),
            ("AI",         "ai",        E["ai"]),
            ("Hacking",    "hacking",   "🔓"),
            ("Gaming",     "gaming",    "🎮"),
            ("Usernames",  "fragment",  "🔷"),
            ("OGU",        "ogusers",   "🕵️"),
        ]
        keyboard = []
        row = []
        for label, code, emoji in cat_map:
            mark = f" {E['check']}" if current_category == code else ""
            row.append(InlineKeyboardButton(f"{emoji} {label}{mark}", callback_data=f"cat_{code}"))
            if len(row) == 2:
                keyboard.append(row)
                row = []
        if row:
            keyboard.append(row)
        keyboard.append([InlineKeyboardButton(f"{E['back']} Channel Settings", callback_data="settings")])

        return caption, InlineKeyboardMarkup(keyboard)

    async def _render_wallet(self, user_id: int, context: ContextTypes.DEFAULT_TYPE) -> tuple[str, InlineKeyboardMarkup]:
        cache = await self._get_cached_data(user_id, context)
        user_data = cache["user_data"]
        balance = user_data.get("credit_usd", "0.00")
        ref_earned = cache["ref_earned"]
        has_sub = self._has_active_sub(cache)

        if has_sub:
            plan = get_plan(cache["sub_data"].get("plan_code", "free"))
            plan_line = f"{E['active']} *{plan.name}* — active"
        else:
            plan = get_plan("free")
            plan_line = f"{E['active']} *{plan.name}* (Default)"

        caption = (
            f"{E['wallet']} *Wallet*\n"
            f"{E['separator']}\n\n"
            f"{E['balance']}  Balance: *${balance}*\n"
            f"{E['earn']}  Referral earnings: *${ref_earned}*\n"
            f"{E['plan']}  Subscription: {plan_line}\n\n"
            f"Quick tip: referral credit can be used toward a plan when your balance covers the price.\n\n"
            f"{E['separator']}"
        )

        keyboard = [
            [InlineKeyboardButton(f"{E['crown']} Upgrade Plan", callback_data="plans")],
            [InlineKeyboardButton("🎫 Redeem Promo", callback_data="claim_promo")],
            [InlineKeyboardButton("📜 Payment History", callback_data="purchase_history")],
            [InlineKeyboardButton(f"{E['back']} Menu", callback_data="menu")]
        ]
        return caption, InlineKeyboardMarkup(keyboard)

    async def _render_purchase_history(self, user_id: int, context: ContextTypes.DEFAULT_TYPE) -> tuple[str, InlineKeyboardMarkup]:
        try:
            invoices = await self.db.select(
                "invoices",
                {"telegram_user_id": user_id},
                order="created_at.desc",
                limit=5
            )
        except Exception:
            invoices = []

        if not invoices:
            caption = (
                "📜 *Purchase History*\n"
                f"{E['separator']}\n\n"
                "You have no past purchases."
            )
        else:
            lines = []
            for inv in invoices:
                plan = inv.get('plan_code', 'unknown').capitalize()
                amt = float(inv.get('usd_amount', 0))
                status = inv.get('status', 'unknown').upper()
                asset = inv.get('crypto_asset', 'LTC')
                dt = inv.get('created_at', '')[:10]
                icon = "✅" if status == "PAID" else ("⏳" if status == "PENDING" else "❌")
                lines.append(f"{icon} *{plan}* - ${amt:g} ({asset}) - {dt}\n    └ Status: {status}")
            
            caption = (
                "📜 *Purchase History (Last 5)*\n"
                f"{E['separator']}\n\n"
                + "\n\n".join(lines) +
                f"\n\n{E['separator']}"
            )
        
        keyboard = [
            [InlineKeyboardButton(f"{E['back']} Wallet", callback_data="wallet")]
        ]
        return caption, InlineKeyboardMarkup(keyboard)

    async def _render_plans(self, user_id: int, context: ContextTypes.DEFAULT_TYPE) -> tuple[str, InlineKeyboardMarkup]:
        cache = await self._get_cached_data(user_id, context)
        has_sub = self._has_active_sub(cache)
        current_plan = cache["sub_data"].get("plan_code") if has_sub else "free"

        free_plan  = get_plan("free")
        basic_plan = get_plan("basic")
        pro_plan   = get_plan("pro")

        free_mark  = f" {E['active']} Current" if current_plan == "free"  else ""
        basic_mark = f" {E['active']} Current" if current_plan == "basic" else ""
        pro_mark   = f" {E['active']} Current" if current_plan == "pro"   else ""

        caption = (
            f"{E['crown']} *Subscription Plans*\n"
            f"{E['separator']}\n\n"
            f"🆓 *Free* — $0/mo{free_mark}\n"
            f"    {E['arrow']} {free_plan.max_channels} channel\n"
            f"    {E['arrow']} {free_plan.posts_per_day} posts/day\n"
            f"    {E['arrow']} Forced branding (Powered by @Axoraopsbot)\n\n"
            f"{E['diamond']} *Basic* — ${basic_plan.monthly_usd:.0f}/mo{basic_mark}\n"
            f"    {E['arrow']} {basic_plan.max_channels} channel\n"
            f"    {E['arrow']} {basic_plan.posts_per_day} posts/day\n"
            f"    {E['arrow']} {basic_plan.referral_commission_pct:.0f}% referral commission\n\n"
            f"{E['star']} *Pro* — ${pro_plan.monthly_usd:.0f}/mo{pro_mark}\n"
            f"    {E['arrow']} {pro_plan.max_channels} channels\n"
            f"    {E['arrow']} {pro_plan.posts_per_day} posts/day\n"
            f"    {E['arrow']} {pro_plan.referral_commission_pct:.0f}% referral commission\n\n"
            f"Quick tip: Pro is best if you run multiple channels or want custom branding.\n\n"
            f"{E['separator']}"
        )

        basic_btn_text = f"{E['diamond']} Basic — ${basic_plan.monthly_usd:.0f}"
        pro_btn_text   = f"{E['star']} Pro — ${pro_plan.monthly_usd:.0f}"
        basic_callback = "buy_basic"
        pro_callback   = "buy_pro"

        if current_plan == "pro":
            basic_btn_text = "🔒 Basic (Downgrade Locked)"
            pro_btn_text   = "✅ Pro (Active)"
            basic_callback = "noop"
            pro_callback   = "noop"
        elif current_plan == "basic":
            basic_btn_text = "✅ Basic (Active)"
            basic_callback = "noop"

        keyboard = [
            [
                InlineKeyboardButton(basic_btn_text, callback_data=basic_callback),
                InlineKeyboardButton(pro_btn_text, callback_data=pro_callback),
            ],
            [InlineKeyboardButton(f"{E['back']} Menu", callback_data="menu")]
        ]
        return caption, InlineKeyboardMarkup(keyboard)

    async def _render_currency_select(self, user_id: int, context: ContextTypes.DEFAULT_TYPE, plan_code: str) -> tuple[str, InlineKeyboardMarkup]:
        plan = get_plan(plan_code)
        cache = await self._get_cached_data(user_id, context)
        user_data = cache["user_data"]
        credit_usd = float(user_data.get("credit_usd") or 0.0)

        caption = (
            f"🛒 *Select Payment Currency*\n\n"
            f"Plan: *{plan.name}* (${plan.monthly_usd}/mo)\n\n"
            "Select your preferred cryptocurrency below to generate an invoice.\n\n"
            "Quick tip: send the exact amount shown on the invoice, then tap Check Payment."
        )
        keyboard = []
        if credit_usd >= plan.monthly_usd:
            keyboard.append([
                InlineKeyboardButton(f"💳 Use Balance (${credit_usd:.2f})", callback_data=f"pay_balance_{plan_code}")
            ])
        else:
            keyboard.append([
                InlineKeyboardButton(f"💳 Balance Short (${credit_usd:.2f}/${plan.monthly_usd:.2f})", callback_data="noop")
            ])

        keyboard.extend([
            [
                InlineKeyboardButton("🪙 LTC (Litecoin)", callback_data=f"pay_{plan_code}_ltc"),
            ],
            [
                InlineKeyboardButton("💎 TON (Toncoin)", callback_data=f"pay_{plan_code}_ton"),
            ],
            [
                InlineKeyboardButton("🟢 USDT (TRC-20)", callback_data=f"pay_{plan_code}_usdt"),
            ],
            [
                InlineKeyboardButton("💬 Direct Pay via Admin", url="https://t.me/vevoke"),
            ],
            [
                InlineKeyboardButton(f"{E['back']} Back to Plans", callback_data="plans")
            ]
        ])
        return caption, InlineKeyboardMarkup(keyboard)

    async def _handle_buy(self, user_id: int, plan_code: str, asset: str, context: ContextTypes.DEFAULT_TYPE) -> tuple[str, InlineKeyboardMarkup]:
        wallet_address = {
            "LTC": self.settings.ltc_wallet_address,
            "TON": self.settings.ton_wallet_address,
            "USDT": self.settings.usdt_trc20_wallet_address,
        }.get(asset)

        if not wallet_address:
            caption = f"{E['cross']} Payments for {asset} not configured. Contact admin."
            keyboard = [
                [InlineKeyboardButton("💬 Direct Pay / Contact Admin", url="https://t.me/vevoke")],
                [InlineKeyboardButton(f"{E['back']} Plans", callback_data="plans")]
            ]
            return caption, InlineKeyboardMarkup(keyboard)

        plan = get_plan(plan_code)
        try:
            price = await fetch_crypto_usd_price(asset)
        except Exception:
            logger.exception("Failed to fetch price")
            caption = f"{E['cross']} Failed to fetch {asset} exchange rate. Try again later."
            keyboard = [
                [InlineKeyboardButton("💬 Direct Pay / Contact Admin", url="https://t.me/vevoke")],
                [InlineKeyboardButton(f"{E['back']} Plans", callback_data="plans")]
            ]
            return caption, InlineKeyboardMarkup(keyboard)

        quote = build_invoice_quote(
            plan, price, user_id,
            self.settings.invoice_expiry_minutes,
            asset=asset,
        )

        cache = await self._get_cached_data(user_id, context)
        user_data = cache["user_data"]
        credit_usd = Decimal(str(user_data.get("credit_usd") or 0))
        credit_applied = min(credit_usd, quote.usd_amount)
        payable_usd = quote.usd_amount - credit_applied

        if payable_usd <= Decimal("0"):
            invoice = await self.db.insert(
                "invoices",
                {
                    "telegram_user_id": user_id,
                    "plan_code": plan.code,
                    "usd_amount": str(quote.usd_amount),
                    "credit_applied_usd": str(credit_applied),
                    "crypto_asset": asset,
                    "crypto_amount": "0",
                    "wallet_address": wallet_address,
                    "status": "paid",
                    "expires_at": quote.expires_at.isoformat(),
                    "paid_at": datetime.now(timezone.utc).isoformat(),
                },
            )
            await self.db.update(
                "users",
                {"telegram_user_id": user_id},
                {"credit_usd": str(credit_usd - credit_applied)},
            )
            context.user_data["cache"] = None
            from saas_worker import activate_subscription
            await activate_subscription(self.db, invoice)

            caption = (
                f"{E['check']} *Subscription Activated!*\n\n"
                f"Plan *{plan.name}* activated using your referral credit."
            )
            keyboard = [[InlineKeyboardButton(f"{E['back']} Menu", callback_data="menu")]]
            return caption, InlineKeyboardMarkup(keyboard)

        adjusted_quote = build_invoice_quote(
            plan, price, user_id,
            self.settings.invoice_expiry_minutes,
            asset=asset,
            usd_override=payable_usd,
        )
        invoice = await self.db.insert(
            "invoices",
            {
                "telegram_user_id": user_id,
                "plan_code": plan.code,
                "usd_amount": str(quote.usd_amount),
                "credit_applied_usd": str(credit_applied),
                "crypto_asset": asset,
                "crypto_amount": str(adjusted_quote.crypto_amount),
                "wallet_address": wallet_address,
                "status": "pending",
                "expires_at": adjusted_quote.expires_at.isoformat(),
            },
        )

        credit_line = f"\nCredit applied: *${credit_applied}*" if credit_applied > 0 else ""

        emoji_asset = {
            "LTC": "🪙",
            "TON": "💎",
            "USDT": "🟢"
        }.get(asset, E["crypto"])

        caption = (
            f"{emoji_asset} *{asset} Invoice*\n"
            f"{E['separator']}\n\n"
            f"Plan: *{plan.name}*{credit_line}\n\n"
            f"Send exactly:\n`{adjusted_quote.crypto_amount}` {asset}\n\n"
            f"To:\n`{wallet_address}`\n\n"
            f"{E['arrow']} Expires in {self.settings.invoice_expiry_minutes} min\n"
            f"{E['arrow']} Auto-detected after confirmations\n\n"
            f"{E['separator']}"
        )

        keyboard = [
            [InlineKeyboardButton(f"{E['check']} Check Payment", callback_data=f"check_invoice_{invoice.get('id')}")],
            [InlineKeyboardButton("💬 Direct Pay / Contact Admin", url="https://t.me/vevoke")],
            [InlineKeyboardButton(f"{E['back']} Menu", callback_data="menu")]
        ]
        return caption, InlineKeyboardMarkup(keyboard)

    async def _handle_check_invoice(self, query: Any, invoice_id: str, context: ContextTypes.DEFAULT_TYPE) -> None:
        rows = await self.db.select("invoices", {"id": invoice_id}, limit=1)
        if not rows:
            await query.answer(text="Invoice not found.", show_alert=True)
            return

        invoice = rows[0]
        status = invoice.get("status")
        if status == "paid":
            await query.answer(text="Paid & activated!", show_alert=True)
            caption = f"{E['check']} *Subscription Activated!*\n\nPayment received. Your plan is live."
            keyboard = [[InlineKeyboardButton(f"{E['back']} Menu", callback_data="menu")]]
            await query.edit_message_caption(caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")
        elif status == "expired":
            await query.answer(text="Invoice expired.", show_alert=True)
            caption = f"{E['cross']} *Invoice Expired*\n\nPlease create a new one."
            keyboard = [[InlineKeyboardButton(f"{E['back']} Menu", callback_data="menu")]]
            await query.edit_message_caption(caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")
        else:
            from saas_worker import check_pending_crypto_invoices
            try:
                await check_pending_crypto_invoices(self.settings, self.db)
                recheck_rows = await self.db.select("invoices", {"id": invoice_id}, limit=1)
                if recheck_rows and recheck_rows[0].get("status") == "paid":
                    await query.answer(text="Paid & activated!", show_alert=True)
                    caption = f"{E['check']} *Subscription Activated!*\n\nPayment received. Your plan is live."
                    keyboard = [[InlineKeyboardButton(f"{E['back']} Menu", callback_data="menu")]]
                    await query.edit_message_caption(caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")
                    return
            except Exception:
                pass
            await query.answer(text="Payment not detected yet. Wait for confirmations.", show_alert=True)

    async def _handle_pay_balance(self, query: Any, user_id: int, plan_code: str, context: ContextTypes.DEFAULT_TYPE) -> None:
        cache = await self._get_cached_data(user_id, context, force=True)
        user_data = cache["user_data"]
        credit_usd = Decimal(str(user_data.get("credit_usd") or 0))
        plan = get_plan(plan_code)
        plan_price = Decimal(str(plan.monthly_usd))

        if credit_usd < plan_price:
            await query.answer(text="❌ Insufficient balance.", show_alert=True)
            return

        # Deduct balance
        new_balance = credit_usd - plan_price
        await self.db.update("users", {"telegram_user_id": user_id}, {"credit_usd": str(new_balance)})

        # Create a paid invoice for record keeping
        now = datetime.now(timezone.utc)
        invoice = await self.db.insert(
            "invoices",
            {
                "telegram_user_id": user_id,
                "plan_code": plan.code,
                "usd_amount": str(plan_price),
                "credit_applied_usd": str(plan_price),
                "crypto_asset": "BALANCE",
                "crypto_amount": "0",
                "wallet_address": "balance",
                "status": "paid",
                "expires_at": now.isoformat(),
                "paid_at": now.isoformat(),
            },
        )

        # Activate subscription
        from saas_worker import activate_subscription
        await activate_subscription(self.db, invoice)

        # Clear cache so dashboard/wallet update
        context.user_data["cache"] = None
        await query.answer(text="Paid & activated!", show_alert=True)

        caption = (
            f"🎉 *Subscription Activated!*\n\n"
            f"Thank you! Your plan *{plan.name}* has been successfully activated using your referral balance.\n\n"
            f"Remaining Balance: *${new_balance:.2f}*"
        )
        keyboard = [[InlineKeyboardButton(f"{E['back']} Menu", callback_data="menu")]]
        await query.edit_message_caption(caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")

    async def _render_referral(self, user_id: int, context: ContextTypes.DEFAULT_TYPE) -> tuple[str, InlineKeyboardMarkup]:
        cache = await self._get_cached_data(user_id, context)
        count = cache["ref_count"]
        total_earned = cache["ref_earned"]

        try:
            if context.bot.username is None:
                bot_me = await context.bot.get_me()
                bot_username = bot_me.username
            else:
                bot_username = context.bot.username
        except Exception:
            bot_username = "axora_bot"

        link = f"https://t.me/{bot_username}?start=ref_{user_id}"

        caption = (
            f"{E['link']} *Referral Program*\n"
            f"{E['separator']}\n\n"
            f"{E['users']}  Referred: *{count}*\n"
            f"{E['earn']}  Earned: *${total_earned}*\n\n"
            f"Your link:\n`{link}`\n\n"
            f"{E['arrow']} Share and earn commission on every payment!\n"
            f"Quick tip: send this link to channel owners who need automated news posts.\n\n"
            f"{E['separator']}"
        )

        keyboard = [
            [InlineKeyboardButton(f"{E['back']} Menu", callback_data="menu")]
        ]
        return caption, InlineKeyboardMarkup(keyboard)

    async def _render_channel_settings(self, user_id: int, target_chan: str, context: ContextTypes.DEFAULT_TYPE) -> tuple[str, InlineKeyboardMarkup]:
        cache = await self._get_cached_data(user_id, context)
        configs = cache["configs"]
        conf = next((c for c in configs if c.get("target_channel") == target_chan), {})
        has_sub = self._has_active_sub(cache)

        posts_per_day = conf.get("posts_per_day", self.settings.default_posts_per_day)
        branding_text = conf.get("branding_text", self.settings.default_branding_text)
        enabled = conf.get("enabled", True)
        show_source = conf.get("show_source", True)
        category = conf.get("category")
        
        is_configured = bool(category)

        if enabled:
            if is_configured:
                auto_str = f"{E['active']} Active"
            else:
                auto_str = f"🟡 Pending Setup"
        else:
            auto_str = f"{E['pause']} Paused"

        branding_plain = _strip_html(branding_text)
        branding_display = f"`{branding_plain}`" if branding_plain and branding_plain.lower() not in ("none", "empty") else "Not set"
        source_str = f"{E['active']} On" if show_source else f"{E['inactive']} Off"
        source_toggle_label = f"🔗 Source Link: {source_str}"
        
        warning_block = ""
        if not is_configured:
            warning_block = (
                f"\n⚠️ *Action Required* ⚠️\n"
                f"You must set a Category before automation can begin. "
                f"Tap the Category button below to pick what kind of content to post.\n"
                f"{E['separator']}\n"
            )

        caption = (
            f"⚙️ *Settings for {target_chan}*\n"
            f"{E['separator']}\n\n"
            f"{E['category']} Category: *{_cat_label(category) if category else '⚠️ NOT SET'}*\n"
            f"{E['arrow']} Posts/day: *{posts_per_day}*\n"
            f"{E['arrow']} Branding: {branding_display}\n"
            f"{E['arrow']} Source Button: *{source_str}*\n"
            f"{E['arrow']} Automation: {auto_str}\n\n"
            f"Quick tip: set Category first, then adjust posts/day. Source Button controls whether posts include the article link.\n\n"
            f"{E['separator']}"
            f"{warning_block}"
        )

        branding_label = f"{E['lock']} Custom Branding" if not has_sub else f"📝 Change Branding"

        keyboard = [
            [
                InlineKeyboardButton(f"{E['category']} Choose Category", callback_data="categories"),
            ],
            [
                InlineKeyboardButton(branding_label, callback_data="change_branding"),
                InlineKeyboardButton("⏱ Posting Speed", callback_data="change_posts"),
            ],
            [
                InlineKeyboardButton(source_toggle_label, callback_data="toggle_source"),
            ],
            [
                InlineKeyboardButton(
                    f"{E['pause']} Pause Automation" if enabled else f"{E['play']} Resume Automation",
                    callback_data="toggle_automation"
                ),
                InlineKeyboardButton(f"{E['remove']} Disconnect", callback_data=f"remove_chan_{target_chan}")
            ],
            [InlineKeyboardButton(f"{E['back']} Back to Channels", callback_data="channels")]
        ]
        return caption, InlineKeyboardMarkup(keyboard)

    async def _render_help(self, user_id: int, context: ContextTypes.DEFAULT_TYPE, page_idx: int = 0) -> tuple[str, InlineKeyboardMarkup]:
        basic_plan = get_plan("basic")
        pro_plan = get_plan("pro")
        pages = [
            # Page 0: Quick Start
            (
                f"🚀 *Axora Help: Quick Start* (1/4)\n"
                f"{E['separator']}\n\n"
                f"Axora curates, rewrites, and posts category-based news to your Telegram channels automatically.\n\n"
                f"*Three Steps to Automate Your Channel:*\n"
                f"1️⃣ *Add the Bot*: Make this bot an Admin in your channel.\n"
                f"2️⃣ *Choose a Category*: Pick Crypto, Finance, Tech, AI, Hacking, Gaming, Usernames, or OGU.\n"
                f"3️⃣ *Get a Plan*: Subscribe to Basic or Pro to start automated posts.\n\n"
                f"Use the navigation buttons below to browse detailed setup guides.\n\n"
                f"{E['separator']}"
            ),
            # Page 1: Channel Setup
            (
                f"📢 *Axora Help: Channel Setup* (2/4)\n"
                f"{E['separator']}\n\n"
                f"To post content automatically, Axora needs admin permissions in your channel.\n\n"
                f"*Follow these exact steps:*\n"
                f"1️⃣ Open your channel ➔ Info ➔ *Administrators*\n"
                f"2️⃣ Tap *Add Administrator* ➔ Search for this bot's username.\n"
                f"3️⃣ Give the bot the *Post Messages* permission (Required ✅).\n"
                f"4️⃣ Go to *My Channels* from Axora's Dashboard.\n"
                f"5️⃣ Tap *Add Channel* ➔ Send your channel username (e.g. `@mychannel`).\n\n"
                f"⚠️ *Note*: If your channel is private, ensure the bot is added as admin first, then send its `-100` ID.\n\n"
                f"{E['separator']}"
            ),
            # Page 2: AI & Categories
            (
                f"🤖 *Axora Help: AI & Categories* (3/4)\n"
                f"{E['separator']}\n\n"
                f"Axora pulls from category-specific sources, filters weak matches, then rewrites the best items through the Multi-AI system.\n\n"
                f"*Available Categories:*\n"
                f"• 🪙 *Crypto*: BTC, ETH, SOL, TON, Pump.fun, DeFi, memecoins, exchanges, and market news.\n"
                f"• 💹 *Finance*: Markets, macro, stocks, banks, earnings, and investing.\n"
                f"• 💻 *Tech*: Startups, software, platforms, gadgets, chips, and major tech companies.\n"
                f"• 🤖 *AI*: LLMs, model launches, AI products, research, and industry updates.\n"
                f"• 🔓 *Hacking*: Breaches, malware, ransomware, vulnerabilities, and threat intel.\n"
                f"• 🎮 *Gaming*: Game releases, studios, esports, hardware, and platform news.\n"
                f"• 🔷 *Usernames*: Fragment, Telegram usernames, gifts, numbers, and TON collectibles.\n"
                f"• 🕵️ *OGU*: Account trading, stolen accounts, scam reports, and marketplace risk.\n\n"
                f"💡 *Quality Filters*: Axora ranks sources by category relevance before rewriting, so each channel gets news that matches the selected niche.\n\n"
                f"🖼 *Vision Intelligence*: When enabled, images are checked for relevance, watermarks, logos, and unsafe content before posting.\n\n"
                f"{E['separator']}"
            ),
            # Page 3: Billing & Referrals
            (
                f"💳 *Axora Help: Billing & Referrals* (4/4)\n"
                f"{E['separator']}\n\n"
                f"*Subscriptions:*\n"
                f"• *Basic* (${basic_plan.monthly_usd:g}/mo): {basic_plan.max_channels} Channel, {basic_plan.posts_per_day} posts/day.\n"
                f"• *Pro* (${pro_plan.monthly_usd:g}/mo): {pro_plan.max_channels} Channels, {pro_plan.posts_per_day} posts/day, custom branding.\n\n"
                f"*Payment Flow:*\n"
                f"1️⃣ Go to *Plans* ➔ Choose Basic/Pro ➔ Select LTC, TON, or USDT.\n"
                f"2️⃣ Send the exact crypto amount to the generated invoice wallet.\n"
                f"3️⃣ Tap *Check Payment*. Subscriptions activate within minutes.\n\n"
                f"*Promo Codes & Referrals:*\n"
                f"• *Promo Codes*: Redeem via Wallet ➔ Claim Promo to get free/extended days.\n"
                f"• *Referrals*: Share your link from the *Referral* tab. Earn *{basic_plan.referral_commission_pct:g}%* (Basic) or *{pro_plan.referral_commission_pct:g}%* (Pro) commission on all purchases made by your referrals!\n\n"
                f"{E['separator']}"
            )
        ]

        if page_idx < 0 or page_idx >= len(pages):
            page_idx = 0

        caption = pages[page_idx]

        # Build pagination row
        nav_buttons = []
        prev_idx = page_idx - 1
        next_idx = page_idx + 1

        if prev_idx >= 0:
            nav_buttons.append(InlineKeyboardButton("⬅️ Prev", callback_data=f"help_{prev_idx}"))
        else:
            nav_buttons.append(InlineKeyboardButton("❌", callback_data="noop"))

        nav_buttons.append(InlineKeyboardButton(f"Page {page_idx + 1}/{len(pages)}", callback_data="noop"))

        if next_idx < len(pages):
            nav_buttons.append(InlineKeyboardButton("Next ➡️", callback_data=f"help_{next_idx}"))
        else:
            nav_buttons.append(InlineKeyboardButton("❌", callback_data="noop"))

        keyboard = [
            nav_buttons,
            [InlineKeyboardButton(f"{E['back']} Dashboard", callback_data="menu")]
        ]
        return caption, InlineKeyboardMarkup(keyboard)

    # ─── Database helpers ──────────────────────────────────────

    async def _get_user_data(self, user_id: int) -> dict[str, Any]:
        rows = await self.db.select("users", {"telegram_user_id": user_id}, limit=1)
        return rows[0] if rows else {}

    async def _get_config_data(self, user_id: int) -> list[dict[str, Any]]:
        rows = await self.db.select("automation_configs", {"telegram_user_id": user_id})
        return rows

    async def _get_active_subscription(self, user_id: int) -> dict[str, Any]:
        rows = await self.db.select(
            "subscriptions",
            {"telegram_user_id": user_id, "status": "active"},
            order="expires_at.desc",
            limit=1,
        )
        return rows[0] if rows else {}

    async def _get_referral_stats(self, user_id: int) -> tuple[int, Decimal]:
        referred_users = await self.db.select("users", {"referrer_telegram_user_id": user_id})
        count = len(referred_users)

        ledger = await self.db.select("referral_ledger", {"referrer_telegram_user_id": user_id})
        total_earned = Decimal("0.00")
        for row in ledger:
            total_earned += Decimal(str(row.get("credit_usd") or 0))
        return count, total_earned

    async def _upsert_user(
        self,
        telegram_user_id: int,
        username: str | None,
        referrer_code: str | None,
    ) -> dict[str, Any]:
        referrer_id = None
        if referrer_code and referrer_code.startswith("ref_"):
            try:
                referrer_id = int(referrer_code.removeprefix("ref_"))
            except ValueError:
                referrer_id = None
        payload = {
            "telegram_user_id": telegram_user_id,
            "username": username,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        if referrer_id and referrer_id != telegram_user_id:
            payload["referrer_telegram_user_id"] = referrer_id

        return await self.db.upsert(
            "users",
            payload,
            "telegram_user_id",
        )

    async def _upsert_config(self, telegram_user_id: int, target_channel: str, patch: dict[str, Any]) -> None:
        existing = await self.db.select(
            "automation_configs",
            {"telegram_user_id": telegram_user_id, "target_channel": target_channel},
            limit=1,
        )
        if existing:
            payload = {
                **patch,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            await self.db.update("automation_configs", {"id": existing[0]["id"]}, payload)
        else:
            payload = {
                "telegram_user_id": telegram_user_id,
                "target_channel": target_channel,
                "posts_per_day": self.settings.default_posts_per_day,
                "branding_text": self.settings.default_branding_text,
                "updated_at": datetime.now(timezone.utc).isoformat(),
                **patch,
            }
            await self.db.insert("automation_configs", payload)

    async def _send_input_error(
        self,
        update: Update,
        context: ContextTypes.DEFAULT_TYPE,
        error_msg: str,
        back_callback: str
    ) -> None:
        menu_msg_id = context.user_data.get("menu_message_id")
        if menu_msg_id:
            keyboard = [[InlineKeyboardButton(f"{E['back']} Back", callback_data=back_callback)]]
            try:
                await context.bot.edit_message_caption(
                    chat_id=update.effective_chat.id,
                    message_id=menu_msg_id,
                    caption=f"{error_msg}\n\nSend a new value or tap Back.",
                    reply_markup=InlineKeyboardMarkup(keyboard),
                    parse_mode="Markdown"
                )
            except Exception:
                pass
