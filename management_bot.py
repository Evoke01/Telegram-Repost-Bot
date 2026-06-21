from datetime import datetime, timezone
from decimal import Decimal
import asyncio
from typing import Any

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes

from config_saas import SaasSettings
from payments import build_invoice_quote, fetch_ltc_usd_price
from plans import PLANS, get_plan
from supabase_client import SupabaseRestClient


class ManagementBot:
    def __init__(self, settings: SaasSettings, db: SupabaseRestClient) -> None:
        self.settings = settings
        self.db = db

    def build_application(self) -> Application:
        app = Application.builder().token(self.settings.platform_bot_token).build()
        app.add_handler(CommandHandler("start", self.start))
        app.add_handler(CallbackQueryHandler(self.handle_callback))
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_message))
        return app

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
                    parse_mode="Markdown"
                )
            context.user_data["menu_message_id"] = sent_msg.message_id
        except Exception:
            # Fallback to plain text if banner fails
            sent_msg = await update.message.reply_text(
                text=caption,
                reply_markup=reply_markup,
                parse_mode="Markdown"
            )
            context.user_data["menu_message_id"] = sent_msg.message_id

    async def handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        if query is None:
            return
        
        await query.answer()
        user_id = update.effective_user.id
        data = query.data
        
        # Clear input state on navigation
        context.user_data["state"] = None
        
        if data == "menu":
            caption, reply_markup = await self._render_dashboard(user_id, context)
            await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")
            
        elif data == "channels":
            caption, reply_markup = await self._render_channels(user_id, context)
            await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")
            
        elif data == "add_channel":
            context.user_data["state"] = "WAITING_CHANNEL_INPUT"
            caption = (
                "➕ *Add Channel*\n\n"
                "Please send the channel username (including the @, e.g., `@mychannel`) where you want Axora to post:\n\n"
                "⚠️ *Important*: Make sure you have added this bot as an Admin in the channel with posting permissions before sending the username."
            )
            keyboard = [
                [InlineKeyboardButton("← Back to Channels", callback_data="channels")]
            ]
            await query.edit_message_caption(caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")
            
        elif data == "remove_channel":
            await self._upsert_config(user_id, {"target_channel": None})
            context.user_data["cache"] = None
            caption, reply_markup = await self._render_channels(user_id, context)
            await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")
            
        elif data == "categories":
            caption, reply_markup = await self._render_categories(user_id, context)
            await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")
            
        elif data.startswith("cat_"):
            category = data.split("_")[1]
            await self._upsert_config(user_id, {"category": category})
            context.user_data["cache"] = None
            caption, reply_markup = await self._render_categories(user_id, context)
            await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")
            
        elif data == "wallet":
            caption, reply_markup = await self._render_wallet(user_id, context)
            await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")
            
        elif data == "plans":
            caption, reply_markup = await self._render_plans(user_id, context)
            await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")
            
        elif data.startswith("buy_"):
            plan_code = data.split("_")[1]
            caption, reply_markup = await self._handle_buy(user_id, plan_code, context)
            await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")
            
        elif data.startswith("check_invoice_"):
            invoice_id = data.removeprefix("check_invoice_")
            await self._handle_check_invoice(query, invoice_id, context)
            
        elif data == "referral":
            caption, reply_markup = await self._render_referral(user_id, context)
            await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")
            
        elif data == "settings":
            caption, reply_markup = await self._render_settings(user_id, context)
            await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")
            
        elif data == "change_branding":
            context.user_data["state"] = "WAITING_BRANDING_INPUT"
            caption = (
                "📝 *Change Branding Text*\n\n"
                "Please send your custom branding text. This text will be appended to the bottom of all automated posts in your channel.\n\n"
                "Example: `Follow @MyChannel for updates!`\n\n"
                "Send `none` or `empty` to disable branding completely."
            )
            keyboard = [
                [InlineKeyboardButton("← Back to Settings", callback_data="settings")]
            ]
            await query.edit_message_caption(caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")
            
        elif data == "change_posts":
            context.user_data["state"] = "WAITING_POSTS_INPUT"
            caption = (
                "🔢 *Posts Per Day*\n\n"
                "Please send the number of automated posts you want Axora to publish to your channel daily (between 1 and 24)."
            )
            keyboard = [
                [InlineKeyboardButton("← Back to Settings", callback_data="settings")]
            ]
            await query.edit_message_caption(caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")
            
        elif data == "toggle_automation":
            cache = await self._get_cached_data(user_id, context)
            current_enabled = cache["config_data"].get("enabled", True)
            await self._upsert_config(user_id, {"enabled": not current_enabled})
            context.user_data["cache"] = None
            caption, reply_markup = await self._render_settings(user_id, context)
            await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")
            
        elif data == "help":
            caption, reply_markup = await self._render_help(user_id, context)
            await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")

    async def handle_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user = update.effective_user
        if user is None or update.message is None or not update.message.text:
            return
            
        state = context.user_data.get("state")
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
            if not text.startswith("@") and not text.startswith("-100"):
                if text.replace("_", "").isalnum():
                    text = f"@{text}"
                else:
                    await self._send_input_error(
                        update,
                        context,
                        "❌ Invalid channel username format. It must start with @.",
                        "channels"
                    )
                    return
            
            try:
                chat = await context.bot.get_chat(text)
                member = await context.bot.get_chat_member(chat.id, context.bot.id)
                if member.status not in ("administrator", "creator"):
                    await self._send_input_error(
                        update,
                        context,
                        "⚠️ Bot is not an admin in that channel. Please add the bot as admin with posting permissions and try again.",
                        "channels"
                    )
                    return
            except Exception:
                await self._send_input_error(
                    update,
                    context,
                    f"⚠️ Could not access the channel `{text}`. Make sure the username is correct and the bot has been added as admin.",
                    "channels"
                )
                return
                
            await self._upsert_config(user_id, {"target_channel": text})
            context.user_data["cache"] = None
            
            if menu_msg_id:
                caption, reply_markup = await self._render_channels(user_id, context)
                caption = f"✅ *Channel connected successfully!*\n\n{caption}"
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
            
        elif state == "WAITING_BRANDING_INPUT":
            branding_val = "" if text.lower() in ("none", "empty") else text
            await self._upsert_config(user_id, {"branding_text": branding_val})
            context.user_data["cache"] = None
            
            if menu_msg_id:
                caption, reply_markup = await self._render_settings(user_id, context)
                caption = f"✅ *Branding updated successfully!*\n\n{caption}"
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
            try:
                posts_val = int(text)
                if not (1 <= posts_val <= 24):
                    raise ValueError()
            except ValueError:
                await self._send_input_error(
                    update,
                    context,
                    "❌ Invalid number. Please send an integer between 1 and 24.",
                    "settings"
                )
                return
                
            cache = await self._get_cached_data(user_id, context)
            sub_data = cache["sub_data"]
            plan_code = sub_data.get("plan_code", "free")
            plan = get_plan(plan_code) if plan_code != "free" else None
            max_posts = plan.posts_per_day if plan else 3
            
            if posts_val > max_posts:
                await self._send_input_error(
                    update,
                    context,
                    f"❌ Your current plan allows a maximum of {max_posts} posts per day. Please upgrade your plan or enter a smaller number.",
                    "settings"
                )
                return
                
            await self._upsert_config(user_id, {"posts_per_day": posts_val})
            context.user_data["cache"] = None
            
            if menu_msg_id:
                caption, reply_markup = await self._render_settings(user_id, context)
                caption = f"✅ *Posts per day updated successfully!*\n\n{caption}"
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

    async def _get_cached_data(self, user_id: int, context: ContextTypes.DEFAULT_TYPE, force: bool = False) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        cache = context.user_data.get("cache")
        if cache and not force:
            timestamp = cache.get("timestamp")
            if timestamp and (now - timestamp).total_seconds() < 10:
                return cache

        # Fetch all user relevant details in parallel
        user_data, config_data, sub_data, (ref_count, ref_earned) = await asyncio.gather(
            self._get_user_data(user_id),
            self._get_config_data(user_id),
            self._get_active_subscription(user_id),
            self._get_referral_stats(user_id)
        )
        cache = {
            "user_data": user_data,
            "config_data": config_data,
            "sub_data": sub_data,
            "ref_count": ref_count,
            "ref_earned": ref_earned,
            "timestamp": now
        }
        context.user_data["cache"] = cache
        return cache

    async def _render_dashboard(self, user_id: int, context: ContextTypes.DEFAULT_TYPE) -> tuple[str, InlineKeyboardMarkup]:
        cache = await self._get_cached_data(user_id, context)
        user_data = cache["user_data"]
        config_data = cache["config_data"]
        sub_data = cache["sub_data"]
        
        balance = user_data.get("credit_usd", "0.00")
        
        plan_code = sub_data.get("plan_code", "free")
        if plan_code != "free":
            plan = get_plan(plan_code)
            plan_name = f"{plan.name} (Active)"
        else:
            plan_name = "Free (Inactive)"
            
        target_channel = config_data.get("target_channel")
        channels_count = 1 if target_channel else 0
        channels_str = target_channel if target_channel else "None"
        
        category = config_data.get("category")
        category_str = category.capitalize() if category else "Not set"
        
        caption = (
            "🚀 *Welcome to Axora Dashboard*\n\n"
            "The #1 automated Telegram channel content bot.\n"
            "AI-powered news posts delivered to your channel.\n\n"
            f"💰 *Balance*: ${balance}\n"
            f"📊 *Plan*: {plan_name}\n"
            f"📢 *Channels*: {channels_count} connected ({channels_str})\n"
            f"📂 *Category*: {category_str}\n\n"
            "━━━━━━━━━━━━━━━━━━━━━"
        )
        
        keyboard = [
            [
                InlineKeyboardButton("📢 My Channels", callback_data="channels"),
                InlineKeyboardButton("📂 Categories", callback_data="categories"),
            ],
            [
                InlineKeyboardButton("💰 Wallet", callback_data="wallet"),
                InlineKeyboardButton("📊 Plans", callback_data="plans"),
            ],
            [
                InlineKeyboardButton("🔗 Referral", callback_data="referral"),
                InlineKeyboardButton("⚙️ Settings", callback_data="settings"),
            ],
            [
                InlineKeyboardButton("❓ Help", callback_data="help"),
            ]
        ]
        return caption, InlineKeyboardMarkup(keyboard)

    async def _render_channels(self, user_id: int, context: ContextTypes.DEFAULT_TYPE) -> tuple[str, InlineKeyboardMarkup]:
        cache = await self._get_cached_data(user_id, context)
        config_data = cache["config_data"]
        target_channel = config_data.get("target_channel")
        
        channels_str = f"`{target_channel}`" if target_channel else "None"
        
        caption = (
            "📢 *My Channels*\n\n"
            f"Connected channel: {channels_str}\n\n"
            "To connect a channel:\n"
            "1. Add this bot as admin to your channel\n"
            "2. Tap '➕ Add Channel' below\n"
            "3. Send your channel username (including the @)\n\n"
            "━━━━━━━━━━━━━━━━━━━━━"
        )
        
        buttons = []
        if target_channel:
            buttons.append([InlineKeyboardButton("❌ Disconnect Channel", callback_data="remove_channel")])
        else:
            buttons.append([InlineKeyboardButton("➕ Add Channel", callback_data="add_channel")])
        buttons.append([InlineKeyboardButton("← Back to Menu", callback_data="menu")])
        
        return caption, InlineKeyboardMarkup(buttons)

    async def _render_categories(self, user_id: int, context: ContextTypes.DEFAULT_TYPE) -> tuple[str, InlineKeyboardMarkup]:
        cache = await self._get_cached_data(user_id, context)
        config_data = cache["config_data"]
        current_category = config_data.get("category")
        
        category_str = current_category.capitalize() if current_category else "Not set"
        
        caption = (
            "📂 *Select a Category*\n\n"
            "Choose what content your channel receives:\n\n"
            f"Current category: *{category_str}*\n\n"
            "━━━━━━━━━━━━━━━━━━━━━"
        )
        
        categories = [("Crypto", "crypto", "🪙"), ("Finance", "finance", "💹"), ("Tech", "tech", "💻"), ("AI", "ai", "🤖")]
        keyboard = []
        row = []
        for label, code, emoji in categories:
            mark = " ✅" if current_category == code else ""
            row.append(InlineKeyboardButton(f"{emoji} {label}{mark}", callback_data=f"cat_{code}"))
            if len(row) == 2:
                keyboard.append(row)
                row = []
        keyboard.append([InlineKeyboardButton("← Back to Menu", callback_data="menu")])
        
        return caption, InlineKeyboardMarkup(keyboard)

    async def _render_wallet(self, user_id: int, context: ContextTypes.DEFAULT_TYPE) -> tuple[str, InlineKeyboardMarkup]:
        cache = await self._get_cached_data(user_id, context)
        user_data = cache["user_data"]
        balance = user_data.get("credit_usd", "0.00")
        total_earned = cache["ref_earned"]
        
        caption = (
            "💰 *Wallet*\n\n"
            f"Balance / Credit: ${balance}\n"
            f"Referral Credit Earned: ${total_earned}\n\n"
            "━━━━━━━━━━━━━━━━━━━━━"
        )
        
        keyboard = [
            [InlineKeyboardButton("💳 Buy Subscription", callback_data="plans")],
            [InlineKeyboardButton("← Back to Menu", callback_data="menu")]
        ]
        return caption, InlineKeyboardMarkup(keyboard)

    async def _render_plans(self, user_id: int, context: ContextTypes.DEFAULT_TYPE) -> tuple[str, InlineKeyboardMarkup]:
        caption = (
            "📊 *Subscription Plans*\n\n"
            "┌─ Basic — $9/mo ─────────┐\n"
            "│ • 1 channel              │\n"
            "│ • 3 posts/day            │\n"
            "│ • 20% referral commission│\n"
            "└──────────────────────────┘\n\n"
            "┌─ Pro — $19/mo ───────────┐\n"
            "│ • 3 channels             │\n"
            "│ • 10 posts/day           │\n"
            "│ • 25% referral commission│\n"
            "└──────────────────────────┘"
        )
        
        keyboard = [
            [
                InlineKeyboardButton("🟢 Buy Basic — $9", callback_data="buy_basic"),
                InlineKeyboardButton("🔵 Buy Pro — $19", callback_data="buy_pro"),
            ],
            [InlineKeyboardButton("← Back to Menu", callback_data="menu")]
        ]
        return caption, InlineKeyboardMarkup(keyboard)

    async def _handle_buy(self, user_id: int, plan_code: str, context: ContextTypes.DEFAULT_TYPE) -> tuple[str, InlineKeyboardMarkup]:
        if not self.settings.ltc_wallet_address:
            caption = "❌ Payments are not configured yet. Please set `LTC_WALLET_ADDRESS` in environment variables."
            keyboard = [[InlineKeyboardButton("← Back", callback_data="plans")]]
            return caption, InlineKeyboardMarkup(keyboard)
            
        plan = get_plan(plan_code)
        price = await fetch_ltc_usd_price()
        quote = build_invoice_quote(
            plan,
            price,
            user_id,
            self.settings.invoice_expiry_minutes,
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
                    "crypto_asset": "LTC",
                    "crypto_amount": "0",
                    "wallet_address": self.settings.ltc_wallet_address,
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
            
            caption = "🎉 *Subscription Activated!*\n\nYour subscription has been activated using your referral credit."
            keyboard = [[InlineKeyboardButton("← Back to Menu", callback_data="menu")]]
            return caption, InlineKeyboardMarkup(keyboard)
            
        adjusted_ltc = build_invoice_quote(
            plan,
            price,
            user_id,
            self.settings.invoice_expiry_minutes,
            usd_override=payable_usd,
        )
        invoice = await self.db.insert(
            "invoices",
            {
                "telegram_user_id": user_id,
                "plan_code": plan.code,
                "usd_amount": str(quote.usd_amount),
                "credit_applied_usd": str(credit_applied),
                "crypto_asset": "LTC",
                "crypto_amount": str(adjusted_ltc.ltc_amount),
                "wallet_address": self.settings.ltc_wallet_address,
                "status": "pending",
                "expires_at": adjusted_ltc.expires_at.isoformat(),
            },
        )
        
        caption = (
            "💳 *LTC Invoice Created*\n\n"
            f"Plan: *{plan.name}*\n"
            f"Credit Applied: ${credit_applied}\n"
            "━━━━━━━━━━━━━━━━━━━\n\n"
            f"Send exactly: `{adjusted_ltc.ltc_amount}` LTC\n"
            f"To: `{self.settings.ltc_wallet_address}`\n\n"
            f"⏳ Expires in {self.settings.invoice_expiry_minutes} minutes\n"
            f"Invoice ID: `{invoice.get('id')}`\n\n"
            "Payment is detected automatically. Your plan activates after confirmations."
        )
        
        keyboard = [
            [InlineKeyboardButton("🔄 Check Payment Status", callback_data=f"check_invoice_{invoice.get('id')}")],
            [InlineKeyboardButton("← Back to Menu", callback_data="menu")]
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
            await query.answer(text="Invoice paid & activated!", show_alert=True)
            caption = "🎉 *Subscription Activated!*\n\nYour payment has been received and subscription is active."
            keyboard = [[InlineKeyboardButton("← Back to Menu", callback_data="menu")]]
            await query.edit_message_caption(caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")
        elif status == "expired":
            await query.answer(text="Invoice has expired.", show_alert=True)
            caption = "❌ *Invoice Expired*\n\nThis invoice has expired. Please create a new subscription quote."
            keyboard = [[InlineKeyboardButton("← Back to Menu", callback_data="menu")]]
            await query.edit_message_caption(caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")
        else:
            from saas_worker import check_pending_ltc_invoices
            try:
                await check_pending_ltc_invoices(self.settings, self.db)
                recheck_rows = await self.db.select("invoices", {"id": invoice_id}, limit=1)
                if recheck_rows and recheck_rows[0].get("status") == "paid":
                    await query.answer(text="Invoice paid & activated!", show_alert=True)
                    caption = "🎉 *Subscription Activated!*\n\nYour payment has been received and subscription is active."
                    keyboard = [[InlineKeyboardButton("← Back to Menu", callback_data="menu")]]
                    await query.edit_message_caption(caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")
                    return
            except Exception:
                pass
            await query.answer(text="Payment not detected yet. Please ensure payment is sent and wait for confirmations.", show_alert=True)

    async def _render_referral(self, user_id: int, context: ContextTypes.DEFAULT_TYPE) -> tuple[str, InlineKeyboardMarkup]:
        cache = await self._get_cached_data(user_id, context)
        count = cache["ref_count"]
        total_earned = cache["ref_earned"]
        
        if context.bot.username is None:
            bot_me = await context.bot.get_me()
            bot_username = bot_me.username
        else:
            bot_username = context.bot.username
            
        link = f"https://t.me/{bot_username}?start=ref_{user_id}"
        safe_link = link.replace("_", "\\_")
        
        caption = (
            "🔗 *Referral Program*\n\n"
            f"Your link:\n{safe_link}\n\n"
            f"👥 Referred users: *{count}*\n"
            f"💰 Total earned: *${total_earned}*\n\n"
            "Share your link and earn commission on every subscription payment!"
        )
        
        keyboard = [[InlineKeyboardButton("← Back to Menu", callback_data="menu")]]
        return caption, InlineKeyboardMarkup(keyboard)

    async def _render_settings(self, user_id: int, context: ContextTypes.DEFAULT_TYPE) -> tuple[str, InlineKeyboardMarkup]:
        cache = await self._get_cached_data(user_id, context)
        config_data = cache["config_data"]
        
        posts_per_day = config_data.get("posts_per_day", self.settings.default_posts_per_day)
        branding_text = config_data.get("branding_text", self.settings.default_branding_text)
        enabled = config_data.get("enabled", True)
        
        automation_status = "✅ Enabled" if enabled else "⏸️ Paused"
        branding_display = f"`{branding_text}`" if branding_text else "Disabled / Not Set"
        
        caption = (
            "⚙️ *Settings*\n\n"
            f"Posts per day: *{posts_per_day}*\n"
            f"Branding: {branding_display}\n"
            f"Automation: *{automation_status}*\n\n"
            "━━━━━━━━━━━━━━━━━━━━━"
        )
        
        keyboard = [
            [
                InlineKeyboardButton("📝 Change Branding", callback_data="change_branding"),
                InlineKeyboardButton("🔢 Posts Per Day", callback_data="change_posts"),
            ],
            [
                InlineKeyboardButton(
                    "⏸️ Pause Automation" if enabled else "▶️ Resume Automation",
                    callback_data="toggle_automation"
                )
            ],
            [InlineKeyboardButton("← Back to Menu", callback_data="menu")]
        ]
        return caption, InlineKeyboardMarkup(keyboard)

    async def _render_help(self, user_id: int, context: ContextTypes.DEFAULT_TYPE) -> tuple[str, InlineKeyboardMarkup]:
        caption = (
            "❓ *How It Works*\n\n"
            "1️⃣ Add this bot as admin to your channel\n"
            "2️⃣ Pick a content category\n"
            "3️⃣ Subscribe to a plan\n"
            "4️⃣ AI posts curated content automatically!\n\n"
            "Supported categories: Crypto, Tech, AI, Finance\n\n"
            "Need help? Contact support."
        )
        
        keyboard = [[InlineKeyboardButton("← Back to Menu", callback_data="menu")]]
        return caption, InlineKeyboardMarkup(keyboard)

    async def _get_user_data(self, user_id: int) -> dict[str, Any]:
        rows = await self.db.select("users", {"telegram_user_id": user_id}, limit=1)
        return rows[0] if rows else {}

    async def _get_config_data(self, user_id: int) -> dict[str, Any]:
        rows = await self.db.select("automation_configs", {"telegram_user_id": user_id}, limit=1)
        return rows[0] if rows else {}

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

    async def _upsert_config(self, telegram_user_id: int, patch: dict[str, Any]) -> None:
        existing = await self.db.select(
            "automation_configs",
            {"telegram_user_id": telegram_user_id},
            limit=1,
        )
        payload = {
            "telegram_user_id": telegram_user_id,
            "posts_per_day": self.settings.default_posts_per_day,
            "branding_text": self.settings.default_branding_text,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            **patch,
        }
        if existing:
            await self.db.update("automation_configs", {"id": existing[0]["id"]}, payload)
        else:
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
            keyboard = [[InlineKeyboardButton("← Back", callback_data=back_callback)]]
            try:
                await context.bot.edit_message_caption(
                    chat_id=update.effective_chat.id,
                    message_id=menu_msg_id,
                    caption=f"{error_msg}\n\nSend a new value to try again, or tap Back.",
                    reply_markup=InlineKeyboardMarkup(keyboard),
                    parse_mode="Markdown"
                )
            except Exception:
                pass
