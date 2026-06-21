from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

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
        app.add_handler(CommandHandler("help", self.help))
        app.add_handler(CommandHandler("plans", self.plans))
        app.add_handler(CommandHandler("buy", self.buy))
        app.add_handler(CommandHandler("channel", self.channel))
        app.add_handler(CommandHandler("category", self.category))
        app.add_handler(CommandHandler("status", self.status))
        app.add_handler(CommandHandler("referral", self.referral))
        return app

    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user = update.effective_user
        if user is None or update.message is None:
            return
        referrer_code = context.args[0] if context.args else None
        await self._upsert_user(user.id, user.username, referrer_code)
        await update.message.reply_text(
            "Welcome to FineClaim Automations.\n\n"
            "Commands:\n"
            "/plans - view plans\n"
            "/buy basic - create LTC invoice\n"
            "/channel @yourchannel - set target channel\n"
            "/category crypto - choose content category\n"
            "/referral - get referral link\n\n"
            "Add this bot as admin to your target channel so it can post."
        )

    async def help(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.message:
            await update.message.reply_text(
                "Setup: /channel @channel, /category crypto, /buy basic.\n"
                "Supported categories: crypto, tech, ai, finance."
            )

    async def plans(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.message:
            lines = [
                f"{plan.name}: ${plan.monthly_usd:.0f}/month, "
                f"{plan.max_channels} channel(s), {plan.posts_per_day} posts/day"
                for plan in PLANS.values()
            ]
            await update.message.reply_text("\n".join(lines) + "\n\nBuy with /buy basic or /buy pro")

    async def buy(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_user is None or update.message is None:
            return
        await self._upsert_user(
            update.effective_user.id,
            update.effective_user.username,
            None,
        )
        if not context.args:
            await update.message.reply_text("Usage: /buy basic")
            return
        if not self.settings.ltc_wallet_address:
            await update.message.reply_text("Payments are not configured yet. Add LTC_WALLET_ADDRESS.")
            return

        plan = get_plan(context.args[0])
        price = await fetch_ltc_usd_price()
        quote = build_invoice_quote(
            plan,
            price,
            update.effective_user.id,
            self.settings.invoice_expiry_minutes,
        )
        user_rows = await self.db.select(
            "users",
            {"telegram_user_id": update.effective_user.id},
            limit=1,
        )
        credit_usd = Decimal(str(user_rows[0].get("credit_usd") or 0)) if user_rows else Decimal("0")
        credit_applied = min(credit_usd, quote.usd_amount)
        payable_usd = quote.usd_amount - credit_applied
        if payable_usd <= Decimal("0"):
            invoice = await self.db.insert(
                "invoices",
                {
                    "telegram_user_id": update.effective_user.id,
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
                {"telegram_user_id": update.effective_user.id},
                {"credit_usd": str(credit_usd - credit_applied)},
            )
            from saas_worker import activate_subscription

            await activate_subscription(self.db, invoice)
            await update.message.reply_text("Subscription activated using your referral credit.")
            return

        adjusted_ltc = build_invoice_quote(
            plan,
            price,
            update.effective_user.id,
            self.settings.invoice_expiry_minutes,
            usd_override=payable_usd,
        )
        invoice = await self.db.insert(
            "invoices",
            {
                "telegram_user_id": update.effective_user.id,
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
        await update.message.reply_text(
            "LTC invoice created.\n\n"
            f"Plan: {plan.name}\n"
            f"Credit applied: ${credit_applied}\n"
            f"Send exactly: {adjusted_ltc.ltc_amount} LTC\n"
            f"To: {self.settings.ltc_wallet_address}\n"
            f"Invoice ID: {invoice.get('id')}\n\n"
            "Your subscription activates automatically after confirmations."
        )

    async def channel(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_user is None or update.message is None:
            return
        if not context.args:
            await update.message.reply_text("Usage: /channel @yourchannel")
            return
        await self._upsert_config(update.effective_user.id, {"target_channel": context.args[0]})
        await update.message.reply_text("Target channel saved. Add this bot as admin there.")

    async def category(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_user is None or update.message is None:
            return
        if not context.args or context.args[0].lower() not in self.settings.category_feeds:
            await update.message.reply_text("Usage: /category crypto | tech | ai | finance")
            return
        await self._upsert_config(update.effective_user.id, {"category": context.args[0].lower()})
        await update.message.reply_text(f"Category saved: {context.args[0].lower()}")

    async def status(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_user is None or update.message is None:
            return
        configs = await self.db.select(
            "automation_configs",
            {"telegram_user_id": update.effective_user.id},
            limit=1,
        )
        subscriptions = await self.db.select(
            "subscriptions",
            {"telegram_user_id": update.effective_user.id, "status": "active"},
            order="expires_at.desc",
            limit=1,
        )
        config = configs[0] if configs else {}
        subscription = subscriptions[0] if subscriptions else {}
        await update.message.reply_text(
            "Status\n"
            f"Channel: {config.get('target_channel') or 'not set'}\n"
            f"Category: {config.get('category') or 'not set'}\n"
            f"Subscription: {subscription.get('plan_code') or 'inactive'}"
        )

    async def referral(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_user is None or update.message is None or context.bot.username is None:
            return
        await self._upsert_user(update.effective_user.id, update.effective_user.username, None)
        link = f"https://t.me/{context.bot.username}?start=ref_{update.effective_user.id}"
        await update.message.reply_text(
            f"Your referral link:\n{link}\n\n"
            "Commission is tracked as internal subscription credit after referred users pay."
        )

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
