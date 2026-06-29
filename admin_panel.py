"""Admin panel for AXORA management bot.

Provides platform-owner controls: user management, subscription/invoice
browsing, revenue analytics, and broadcast — all inside Telegram.
"""

from datetime import datetime, timezone, timedelta
from decimal import Decimal
from typing import Any

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes

from config_saas import SaasSettings
from supabase_client import SupabaseRestClient
from plans import PLANS, get_plan
from logger import logger


# ─── Emoji map (admin) ───
A = {
    "crown":     "👑",
    "users":     "👥",
    "subs":      "💳",
    "invoices":  "🧾",
    "chart":     "📊",
    "broadcast": "📢",
    "back":      "←",
    "check":     "✅",
    "cross":     "❌",
    "arrow":     "▸",
    "line":      "━",
    "star":      "⭐",
    "diamond":   "💎",
    "balance":   "💰",
    "active":    "✅",
    "inactive":  "⭕",
    "lock":      "🔒",
    "warn":      "⚠️",
    "pause":     "⏸️",
    "play":      "▶️",
    "link":      "🔗",
    "channel":   "📢",
    "category":  "📂",
    "separator": "━━━━━━━━━━━━━━━━━━━━━",
    "page":      "📄",
}

PAGE_SIZE = 8

# Human-readable display names for category codes (mirrors management_bot.py)
_CAT_LABELS: dict[str, str] = {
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
    if not code:
        return "—"
    return _CAT_LABELS.get(code.lower(), code.capitalize())


def escape_markdown(text: str) -> str:
    if not text:
        return ""
    for char in ('_', '*', '`', '['):
        text = text.replace(char, f"\\{char}")
    return text


class AdminPanel:
    """Handles all ``adm_*`` callbacks and ``ADMIN_*`` input states."""

    def __init__(self, settings: SaasSettings, db: SupabaseRestClient) -> None:
        self.settings = settings
        self.db = db

    # ─── Auth ──────────────────────────────────────────────────
    def is_admin(self, username: str | None) -> bool:
        if not username:
            return False
        return username.lower().lstrip("@") in self.settings.admin_usernames

    # ─── /admin entry ──────────────────────────────────────────
    async def admin_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user = update.effective_user
        if user is None or update.message is None:
            return
        if not self.is_admin(user.username):
            await update.message.reply_text(f"{A['lock']} Access denied.")
            return

        context.user_data["state"] = None
        caption, reply_markup = await self._render_admin_dashboard()
        await update.message.reply_text(
            text=caption,
            reply_markup=reply_markup,
            parse_mode="Markdown",
        )

    # ─── Callback router ──────────────────────────────────────
    async def handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
        """Route ``adm_*`` callbacks. Returns True if handled."""
        query = update.callback_query
        if query is None or not query.data or not query.data.startswith("adm_"):
            return False

        user = update.effective_user
        if not self.is_admin(user.username if user else None):
            await query.answer("Access denied", show_alert=True)
            return True

        await query.answer()
        data = query.data

        # Clear admin input state on navigation
        context.user_data["state"] = None

        try:
            if data == "adm_home":
                caption, kb = await self._render_admin_dashboard()
                await self._safe_edit(query, caption, kb)

            elif data.startswith("adm_users_p"):
                page = int(data.removeprefix("adm_users_p"))
                caption, kb = await self._render_user_list(page)
                await self._safe_edit(query, caption, kb)

            elif data.startswith("adm_user_"):
                tg_id = int(data.removeprefix("adm_user_"))
                caption, kb = await self._render_user_detail(tg_id)
                await self._safe_edit(query, caption, kb)

            elif data.startswith("adm_addcr_"):
                tg_id = int(data.removeprefix("adm_addcr_"))
                context.user_data["state"] = f"ADMIN_ADD_CREDIT_{tg_id}"
                caption = (
                    f"{A['balance']} *Add Credit*\n\n"
                    f"User: `{tg_id}`\n\n"
                    f"Send the amount in USD (e.g. `5.00`):"
                )
                kb = InlineKeyboardMarkup([
                    [InlineKeyboardButton(f"{A['back']} Back", callback_data=f"adm_user_{tg_id}")]
                ])
                await self._safe_edit(query, caption, kb)

            elif data.startswith("adm_deductcr_"):
                tg_id = int(data.removeprefix("adm_deductcr_"))
                context.user_data["state"] = f"ADMIN_DEDUCT_CREDIT_{tg_id}"
                caption = (
                    f"{A['balance']} *Deduct Credit*\n\n"
                    f"User: `{tg_id}`\n\n"
                    f"Send the amount in USD to deduct (e.g. `3.00`):"
                )
                kb = InlineKeyboardMarkup([
                    [InlineKeyboardButton(f"{A['back']} Back", callback_data=f"adm_user_{tg_id}")]
                ])
                await self._safe_edit(query, caption, kb)

            elif data.startswith("adm_toggle_"):
                tg_id = int(data.removeprefix("adm_toggle_"))
                await self._toggle_user_automation(tg_id)
                caption, kb = await self._render_user_detail(tg_id)
                await self._safe_edit(query, caption, kb)

            elif data.startswith("adm_setsub_"):
                tg_id = int(data.removeprefix("adm_setsub_"))
                caption = (
                    f"👑 *Manage Subscription*\n\n"
                    f"User ID: `{tg_id}`\n\n"
                    f"Choose an option to grant or modify their subscription:"
                )
                kb = InlineKeyboardMarkup([
                    [
                        InlineKeyboardButton("💎 Give Basic Plan (+30 days)", callback_data=f"adm_givesub_{tg_id}_basic"),
                    ],
                    [
                        InlineKeyboardButton("⭐ Give Pro Plan (+30 days)", callback_data=f"adm_givesub_{tg_id}_pro"),
                    ],
                    [
                        InlineKeyboardButton("❌ Remove Active Plan", callback_data=f"adm_givesub_{tg_id}_none"),
                    ],
                    [
                        InlineKeyboardButton(f"{A['back']} Back to User", callback_data=f"adm_user_{tg_id}"),
                    ]
                ])
                await self._safe_edit(query, caption, kb)

            elif data.startswith("adm_givesub_"):
                parts = data.removeprefix("adm_givesub_").split("_")
                tg_id = int(parts[0])
                plan_code = parts[1]
                await self._grant_subscription(tg_id, plan_code)
                
                # Notify the recipient user
                try:
                    if plan_code == "none":
                        msg = "⚠️ *Your active subscription has been deactivated by the administrator.*"
                    else:
                        msg = f"🎉 *Your subscription has been updated by the administrator!*\n\n🎁 You have been granted the *{plan_code.upper()}* plan (30 days)."
                    await context.bot.send_message(chat_id=tg_id, text=msg, parse_mode="Markdown")
                except Exception as notify_err:
                    logger.warning("Failed to notify user %s of subscription change: %s", tg_id, notify_err)
                
                caption, kb = await self._render_user_detail(tg_id)
                action_str = f"Plan updated to {plan_code.upper()}" if plan_code != "none" else "Plan removed"
                caption = f"✅ *{action_str} successfully!*\n\n{caption}"
                await self._safe_edit(query, caption, kb)

            elif data == "adm_subs_active":
                caption, kb = await self._render_subscriptions("active")
                await self._safe_edit(query, caption, kb)

            elif data == "adm_subs_expired":
                caption, kb = await self._render_subscriptions("expired")
                await self._safe_edit(query, caption, kb)

            elif data.startswith("adm_inv_"):
                status = data.removeprefix("adm_inv_")
                caption, kb = await self._render_invoices(status)
                await self._safe_edit(query, caption, kb)

            elif data == "adm_analytics":
                caption, kb = await self._render_analytics()
                await self._safe_edit(query, caption, kb)

            elif data.startswith("adm_channels_p"):
                page = int(data.removeprefix("adm_channels_p"))
                caption, kb = await self._render_channel_overview(page)
                await self._safe_edit(query, caption, kb)

            elif data == "adm_broadcast":
                context.user_data["state"] = "ADMIN_BROADCAST"
                caption = (
                    f"{A['broadcast']} *Broadcast Message*\n\n"
                    "Type the message you want to send to *all* registered users.\n\n"
                    f"{A['arrow']} Markdown formatting is supported."
                )
                kb = InlineKeyboardMarkup([
                    [InlineKeyboardButton(f"{A['back']} Admin Panel", callback_data="adm_home")]
                ])
                await self._safe_edit(query, caption, kb)

            elif data == "adm_broadcast_confirm":
                pending = context.user_data.get("admin_broadcast_text")
                if not pending:
                    await query.edit_message_text("No message to send.")
                    return True
                sent, failed = await self._broadcast_message(context, pending)
                context.user_data["admin_broadcast_text"] = None
                caption = (
                    f"{A['check']} *Broadcast Complete*\n\n"
                    f"Sent: *{sent}*\n"
                    f"Failed: *{failed}*"
                )
                kb = InlineKeyboardMarkup([
                    [InlineKeyboardButton(f"{A['back']} Admin Panel", callback_data="adm_home")]
                ])
                await self._safe_edit(query, caption, kb)

            elif data == "adm_broadcast_cancel":
                context.user_data["admin_broadcast_text"] = None
                caption, kb = await self._render_admin_dashboard()
                await self._safe_edit(query, caption, kb)

            elif data == "adm_promo_home":
                caption, kb = await self._render_promo_home()
                await self._safe_edit(query, caption, kb)

            elif data == "adm_promo_create":
                context.user_data["state"] = "ADMIN_CREATE_PROMO"
                caption = (
                    "➕ *Create Promo Code*\n\n"
                    "Send the promo details in this exact format:\n\n"
                    "`CODE PLAN_CODE DAYS MAX_USES`\n\n"
                    "· `CODE`: Alphanumeric code (e.g. `SUMMER50`)\n"
                    "· `PLAN_CODE`: `basic` or `pro`\n"
                    "· `DAYS`: Number of days to grant (e.g. `30`)\n"
                    "· `MAX_USES`: Max claims allowed (e.g. `5`)\n\n"
                    "Example:\n`TESTPRO pro 7 5`"
                )
                kb = InlineKeyboardMarkup([
                    [InlineKeyboardButton(f"{A['back']} Cancel", callback_data="adm_promo_home")]
                ])
                await self._safe_edit(query, caption, kb)

            elif data.startswith("adm_promo_del_"):
                promo_id = data.removeprefix("adm_promo_del_")
                await self.db.delete("promo_codes", {"id": promo_id})
                caption, kb = await self._render_promo_home()
                caption = f"✅ *Promo code deleted successfully!*\n\n{caption}"
                await self._safe_edit(query, caption, kb)

        except Exception as exc:
            logger.exception("Admin panel callback error")
            try:
                await query.answer(text=f"Error: {exc}", show_alert=True)
            except Exception:
                pass
            try:
                err_caption = (
                    f"{A['cross']} *Admin Error*\n\n"
                    f"Action: `{data}`\n"
                    f"Error: {escape_markdown(str(exc))}\n\n"
                    f"Tap below to go back."
                )
                kb = InlineKeyboardMarkup([
                    [InlineKeyboardButton(f"{A['back']} Admin Panel", callback_data="adm_home")]
                ])
                await self._safe_edit(query, err_caption, kb)
            except Exception:
                pass

        return True

    async def _safe_edit(self, query, caption: str, kb: InlineKeyboardMarkup) -> None:
        """Edit message with Markdown, falling back to plain text on failure."""
        try:
            await query.edit_message_text(
                text=caption, reply_markup=kb, parse_mode="Markdown"
            )
        except Exception as md_err:
            logger.warning("Markdown edit failed (%s), retrying without parse_mode", md_err)
            try:
                # Strip markdown formatting for plain-text fallback
                plain = caption.replace("*", "").replace("`", "")
                await query.edit_message_text(
                    text=plain, reply_markup=kb
                )
            except Exception:
                logger.exception("Plain text edit also failed")

    # ─── Text input handler ────────────────────────────────────
    async def handle_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
        """Handle admin text inputs. Returns True if handled."""
        state = context.user_data.get("state", "")
        if not state or not state.startswith("ADMIN_"):
            return False

        user = update.effective_user
        if not self.is_admin(user.username if user else None):
            return False

        text = update.message.text.strip()

        try:
            await context.bot.delete_message(
                chat_id=update.effective_chat.id,
                message_id=update.message.message_id,
            )
        except Exception:
            pass

        if state.startswith("ADMIN_ADD_CREDIT_"):
            tg_id = int(state.removeprefix("ADMIN_ADD_CREDIT_"))
            try:
                amount = round(float(text), 2)
                if amount <= 0:
                    raise ValueError()
            except ValueError:
                await update.message.reply_text(f"{A['cross']} Invalid amount. Send a positive number.")
                return True
            await self._adjust_credit(tg_id, amount)
            context.user_data["state"] = None
            caption, kb = await self._render_user_detail(tg_id)
            caption = f"{A['check']} *Added ${amount:.2f} credit*\n\n{caption}"
            await update.message.reply_text(text=caption, reply_markup=kb, parse_mode="Markdown")
            return True

        elif state.startswith("ADMIN_DEDUCT_CREDIT_"):
            tg_id = int(state.removeprefix("ADMIN_DEDUCT_CREDIT_"))
            try:
                amount = round(float(text), 2)
                if amount <= 0:
                    raise ValueError()
            except ValueError:
                await update.message.reply_text(f"{A['cross']} Invalid amount. Send a positive number.")
                return True
            await self._adjust_credit(tg_id, -amount)
            context.user_data["state"] = None
            caption, kb = await self._render_user_detail(tg_id)
            caption = f"{A['check']} *Deducted ${amount:.2f} credit*\n\n{caption}"
            await update.message.reply_text(text=caption, reply_markup=kb, parse_mode="Markdown")
            return True

        elif state == "ADMIN_BROADCAST":
            context.user_data["admin_broadcast_text"] = text
            context.user_data["state"] = None
            users = await self.db.select("users")
            caption = (
                f"{A['warn']} *Confirm Broadcast*\n\n"
                f"This will send to *{len(users)}* users:\n\n"
                f"─────────────\n"
                f"{text}\n"
                f"─────────────\n"
            )
            kb = InlineKeyboardMarkup([
                [
                    InlineKeyboardButton(f"{A['check']} Send", callback_data="adm_broadcast_confirm"),
                    InlineKeyboardButton(f"{A['cross']} Cancel", callback_data="adm_broadcast_cancel"),
                ]
            ])
            await update.message.reply_text(text=caption, reply_markup=kb, parse_mode="Markdown")
            return True

        elif state == "ADMIN_CREATE_PROMO":
            parts = text.split()
            if len(parts) != 4:
                await update.message.reply_text(f"{A['cross']} Invalid format. Send: `CODE PLAN_CODE DAYS MAX_USES`")
                return True
                
            code = parts[0].upper()
            plan_code = parts[1].lower()
            
            if plan_code not in ("basic", "pro"):
                await update.message.reply_text(f"{A['cross']} Plan code must be `basic` or `pro`.")
                return True
                
            try:
                days = int(parts[2])
                max_uses = int(parts[3])
                if days <= 0 or max_uses <= 0:
                    raise ValueError()
            except ValueError:
                await update.message.reply_text(f"{A['cross']} Days and Max Uses must be positive integers.")
                return True
                
            try:
                existing = await self.db.select("promo_codes", {"code": code}, limit=1)
                if existing:
                    await update.message.reply_text(f"{A['cross']} Promo code `{code}` already exists.")
                    return True
                    
                await self.db.insert("promo_codes", {
                    "code": code,
                    "plan_code": plan_code,
                    "days_grant": days,
                    "max_uses": max_uses,
                    "uses_count": 0,
                })
                
                context.user_data["state"] = None
                caption, kb = await self._render_promo_home()
                caption = f"✅ *Promo code `{code}` created successfully!*\n\n{caption}"
                await update.message.reply_text(text=caption, reply_markup=kb, parse_mode="Markdown")
            except Exception as exc:
                logger.exception("Failed to create promo code")
                await update.message.reply_text(f"{A['cross']} Database error: {exc}")
            return True

        return False

    # ─── Screen renderers ──────────────────────────────────────

    async def _render_admin_dashboard(self) -> tuple[str, InlineKeyboardMarkup]:
        users = await self.db.select("users")
        subs = await self.db.select("subscriptions", {"status": "active"})
        invoices_paid = await self.db.select("invoices", {"status": "paid"})

        total_users = len(users)
        active_subs = len([s for s in subs if _not_expired(s.get("expires_at", ""))])
        total_revenue = sum(float(inv.get("usd_amount") or 0) for inv in invoices_paid)

        caption = (
            f"{A['crown']} *AXORA Admin Panel*\n"
            f"{A['separator']}\n\n"
            f"{A['users']}  Total Users: *{total_users}*\n"
            f"{A['subs']}  Active Subs: *{active_subs}*\n"
            f"{A['chart']}  Revenue: *${total_revenue:,.2f}*\n\n"
            f"{A['separator']}"
        )

        keyboard = [
            [
                InlineKeyboardButton(f"{A['users']} Users", callback_data="adm_users_p0"),
                InlineKeyboardButton(f"{A['subs']} Subscriptions", callback_data="adm_subs_active"),
            ],
            [
                InlineKeyboardButton(f"{A['invoices']} Invoices", callback_data="adm_inv_paid"),
                InlineKeyboardButton(f"{A['chart']} Analytics", callback_data="adm_analytics"),
            ],
            [
                InlineKeyboardButton(f"{A['broadcast']} Broadcast", callback_data="adm_broadcast"),
                InlineKeyboardButton("🎫 Promo Codes", callback_data="adm_promo_home"),
            ],
            [
                InlineKeyboardButton("📢 Channel Overview", callback_data="adm_channels_p0"),
            ],
        ]
        return caption, InlineKeyboardMarkup(keyboard)

    async def _render_user_list(self, page: int) -> tuple[str, InlineKeyboardMarkup]:
        users = await self.db.select("users")
        users.sort(key=lambda u: u.get("created_at", ""), reverse=True)

        total = len(users)
        total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
        page = max(0, min(page, total_pages - 1))
        start = page * PAGE_SIZE
        page_users = users[start:start + PAGE_SIZE]

        lines = [
            f"{A['users']} *Users* — Page {page + 1}/{total_pages}\n"
            f"{A['separator']}\n"
        ]
        for u in page_users:
            tg_id = u.get("telegram_user_id")
            uname = u.get("username") or "—"
            credit = u.get("credit_usd", "0.00")
            lines.append(f"{A['arrow']} `{tg_id}` @{escape_markdown(uname)} — ${credit}")

        if not page_users:
            lines.append("No users found.")

        caption = "\n".join(lines) + f"\n\n{A['separator']}"

        buttons: list[list[InlineKeyboardButton]] = []

        # User detail buttons (2 per row)
        row: list[InlineKeyboardButton] = []
        for u in page_users:
            tg_id = u.get("telegram_user_id")
            uname = u.get("username") or str(tg_id)
            row.append(InlineKeyboardButton(f"@{uname}", callback_data=f"adm_user_{tg_id}"))
            if len(row) == 2:
                buttons.append(row)
                row = []
        if row:
            buttons.append(row)

        # Pagination
        nav: list[InlineKeyboardButton] = []
        if page > 0:
            nav.append(InlineKeyboardButton("◀ Prev", callback_data=f"adm_users_p{page - 1}"))
        if page < total_pages - 1:
            nav.append(InlineKeyboardButton("Next ▶", callback_data=f"adm_users_p{page + 1}"))
        if nav:
            buttons.append(nav)

        buttons.append([InlineKeyboardButton(f"{A['back']} Admin Panel", callback_data="adm_home")])
        return caption, InlineKeyboardMarkup(buttons)

    async def _render_user_detail(self, tg_id: int) -> tuple[str, InlineKeyboardMarkup]:
        users = await self.db.select("users", {"telegram_user_id": tg_id}, limit=1)
        user = users[0] if users else {}

        configs = await self.db.select("automation_configs", {"telegram_user_id": tg_id}, limit=1)
        config = configs[0] if configs else {}

        subs = await self.db.select(
            "subscriptions",
            {"telegram_user_id": tg_id, "status": "active"},
            order="expires_at.desc",
            limit=1,
        )
        sub = subs[0] if subs else {}

        username = user.get("username") or "—"
        credit = user.get("credit_usd", "0.00")
        referrer = user.get("referrer_telegram_user_id") or "—"
        created = _short_dt(user.get("created_at", ""))

        channel = config.get("target_channel") or "—"
        category = _cat_label(config.get("category"))
        posts_day = config.get("posts_per_day", "—")
        enabled = config.get("enabled", True)
        automation_str = f"{A['active']} On" if enabled else f"{A['pause']} Off"

        if sub and sub.get("plan_code"):
            try:
                plan = get_plan(sub["plan_code"])
                plan_str = f"{plan.name}"
                expires = _short_dt(sub.get("expires_at", ""))
                sub_line = f"{A['active']} {plan_str} (expires {expires})"
            except ValueError:
                sub_line = f"{A['inactive']} Unknown plan"
        else:
            sub_line = f"{A['inactive']} None"

        caption = (
            f"{A['users']} *User Detail*\n"
            f"{A['separator']}\n\n"
            f"{A['arrow']}  ID: `{tg_id}`\n"
            f"{A['arrow']}  Username: @{escape_markdown(username)}\n"
            f"{A['arrow']}  Credit: *${credit}*\n"
            f"{A['arrow']}  Referrer: `{referrer}`\n"
            f"{A['arrow']}  Joined: {created}\n\n"
            f"{A['subs']}  Plan: {sub_line}\n"
            f"{A['channel']}  Channel: `{channel}`\n"
            f"{A['category']}  Category: *{category}*\n"
            f"{A['arrow']}  Posts/day: *{posts_day}*\n"
            f"{A['arrow']}  Automation: {automation_str}\n\n"
            f"{A['separator']}"
        )

        keyboard = [
            [
                InlineKeyboardButton(f"{A['balance']} Add Credit", callback_data=f"adm_addcr_{tg_id}"),
                InlineKeyboardButton(f"{A['balance']} Deduct", callback_data=f"adm_deductcr_{tg_id}"),
            ],
            [
                InlineKeyboardButton(f"{A['crown']} Manage Plan", callback_data=f"adm_setsub_{tg_id}"),
                InlineKeyboardButton(
                    f"{A['pause']} Pause" if enabled else f"{A['play']} Resume",
                    callback_data=f"adm_toggle_{tg_id}",
                ),
            ],
            [InlineKeyboardButton(f"{A['back']} Users", callback_data="adm_users_p0")],
        ]
        return caption, InlineKeyboardMarkup(keyboard)

    async def _render_subscriptions(self, status: str) -> tuple[str, InlineKeyboardMarkup]:
        subs = await self.db.select("subscriptions", {"status": status}, order="expires_at.desc")

        title = "Active" if status == "active" else "Expired"
        lines = [
            f"{A['subs']} *{title} Subscriptions* ({len(subs)})\n"
            f"{A['separator']}\n"
        ]

        shown = subs[:15]
        for s in shown:
            tg_id = s.get("telegram_user_id")
            plan_code = s.get("plan_code", "?")
            expires = _short_dt(s.get("expires_at", ""))
            expired_flag = "" if _not_expired(s.get("expires_at", "")) else " ⚠️"
            lines.append(f"{A['arrow']} `{tg_id}` — {plan_code.upper()} → {expires}{expired_flag}")

        if not shown:
            lines.append("No subscriptions found.")
        elif len(subs) > 15:
            lines.append(f"\n_...and {len(subs) - 15} more_")

        caption = "\n".join(lines) + f"\n\n{A['separator']}"

        keyboard = [
            [
                InlineKeyboardButton(
                    f"{'✅ ' if status == 'active' else ''}Active",
                    callback_data="adm_subs_active",
                ),
                InlineKeyboardButton(
                    f"{'✅ ' if status == 'expired' else ''}Expired",
                    callback_data="adm_subs_expired",
                ),
            ],
            [InlineKeyboardButton(f"{A['back']} Admin Panel", callback_data="adm_home")],
        ]
        return caption, InlineKeyboardMarkup(keyboard)

    async def _render_invoices(self, status: str) -> tuple[str, InlineKeyboardMarkup]:
        invoices = await self.db.select("invoices", {"status": status})
        invoices.sort(key=lambda i: i.get("created_at", ""), reverse=True)

        status_label = status.capitalize()
        lines = [
            f"{A['invoices']} *{status_label} Invoices* ({len(invoices)})\n"
            f"{A['separator']}\n"
        ]

        shown = invoices[:15]
        for inv in shown:
            tg_id = inv.get("telegram_user_id")
            plan = inv.get("plan_code", "?").upper()
            usd = inv.get("usd_amount", "0")
            date = _short_dt(inv.get("created_at", ""))
            tx = inv.get("tx_hash")
            tx_str = f" `{tx[:10]}…`" if tx else ""
            lines.append(f"{A['arrow']} `{tg_id}` — {plan} ${usd}{tx_str} — {date}")

        if not shown:
            lines.append("No invoices found.")
        elif len(invoices) > 15:
            lines.append(f"\n_...and {len(invoices) - 15} more_")

        caption = "\n".join(lines) + f"\n\n{A['separator']}"

        keyboard = [
            [
                InlineKeyboardButton(f"{'✅ ' if status == 'paid' else ''}Paid", callback_data="adm_inv_paid"),
                InlineKeyboardButton(f"{'✅ ' if status == 'pending' else ''}Pending", callback_data="adm_inv_pending"),
                InlineKeyboardButton(f"{'✅ ' if status == 'expired' else ''}Expired", callback_data="adm_inv_expired"),
            ],
            [InlineKeyboardButton(f"{A['back']} Admin Panel", callback_data="adm_home")],
        ]
        return caption, InlineKeyboardMarkup(keyboard)

    async def _render_analytics(self) -> tuple[str, InlineKeyboardMarkup]:
        users = await self.db.select("users")
        subs = await self.db.select("subscriptions", {"status": "active"})
        invoices_paid = await self.db.select("invoices", {"status": "paid"})
        referral_ledger = await self.db.select("referral_ledger")
        configs = await self.db.select("automation_configs")

        total_users = len(users)
        active_subs = len([s for s in subs if _not_expired(s.get("expires_at", ""))])

        total_revenue = Decimal("0")
        revenue_basic = Decimal("0")
        revenue_pro = Decimal("0")
        for inv in invoices_paid:
            amt = Decimal(str(inv.get("usd_amount") or 0))
            total_revenue += amt
            if inv.get("plan_code") == "basic":
                revenue_basic += amt
            elif inv.get("plan_code") == "pro":
                revenue_pro += amt

        total_referral = sum(float(r.get("credit_usd") or 0) for r in referral_ledger)
        total_channels = len([c for c in configs if c.get("target_channel")])
        automation_on = len([c for c in configs if c.get("enabled", True) and c.get("target_channel")])

        caption = (
            f"{A['chart']} *Analytics*\n"
            f"{A['separator']}\n\n"
            f"*Users*\n"
            f"{A['arrow']}  Total: *{total_users}*\n"
            f"{A['arrow']}  Active subs: *{active_subs}*\n"
            f"{A['arrow']}  Conversion: *{_pct(active_subs, total_users)}*\n\n"
            f"*Revenue*\n"
            f"{A['arrow']}  Total: *${total_revenue:,.2f}*\n"
            f"{A['arrow']}  Basic: *${revenue_basic:,.2f}*\n"
            f"{A['arrow']}  Pro: *${revenue_pro:,.2f}*\n"
            f"{A['arrow']}  Avg per user: *${_avg(total_revenue, len(invoices_paid))}*\n\n"
            f"*Referrals*\n"
            f"{A['arrow']}  Total payouts: *${total_referral:,.2f}*\n"
            f"{A['arrow']}  Referral entries: *{len(referral_ledger)}*\n\n"
            f"*Automation*\n"
            f"{A['arrow']}  Channels set: *{total_channels}*\n"
            f"{A['arrow']}  Automation on: *{automation_on}*\n\n"
            f"{A['separator']}"
        )

        keyboard = [
            [InlineKeyboardButton(f"{A['back']} Admin Panel", callback_data="adm_home")]
        ]
        return caption, InlineKeyboardMarkup(keyboard)

    # ─── Admin actions ─────────────────────────────────────────

    async def _adjust_credit(self, tg_id: int, amount: float) -> None:
        users = await self.db.select("users", {"telegram_user_id": tg_id}, limit=1)
        if not users:
            return
        current = float(users[0].get("credit_usd") or 0)
        new_credit = max(0, round(current + amount, 2))
        await self.db.update(
            "users",
            {"telegram_user_id": tg_id},
            {"credit_usd": str(new_credit)},
        )

    async def _toggle_user_automation(self, tg_id: int) -> None:
        configs = await self.db.select("automation_configs", {"telegram_user_id": tg_id}, limit=1)
        if not configs:
            return
        current = configs[0].get("enabled", True)
        await self.db.update(
            "automation_configs",
            {"id": configs[0]["id"]},
            {"enabled": not current},
        )

    async def _grant_subscription(self, tg_id: int, plan_code: str) -> None:
        now = datetime.now(timezone.utc)
        existing = await self.db.select(
            "subscriptions",
            {"telegram_user_id": tg_id, "status": "active"},
            order="expires_at.desc",
            limit=1
        )
        
        if plan_code == "none":
            if existing:
                await self.db.update("subscriptions", {"id": existing[0]["id"]}, {"status": "expired"})
            return

        if existing and _not_expired(existing[0]["expires_at"]):
            current_expiry = datetime.fromisoformat(existing[0]["expires_at"].replace("Z", "+00:00"))
            new_expiry = current_expiry + timedelta(days=30)
            await self.db.update(
                "subscriptions",
                {"id": existing[0]["id"]},
                {
                    "plan_code": plan_code,
                    "expires_at": new_expiry.isoformat(),
                }
            )
        else:
            await self.db.insert(
                "subscriptions",
                {
                    "telegram_user_id": tg_id,
                    "plan_code": plan_code,
                    "status": "active",
                    "starts_at": now.isoformat(),
                    "expires_at": (now + timedelta(days=30)).isoformat(),
                }
            )

    async def _broadcast_message(self, context: ContextTypes.DEFAULT_TYPE, text: str) -> tuple[int, int]:
        users = await self.db.select("users")
        sent = 0
        failed = 0
        for user in users:
            tg_id = user.get("telegram_user_id")
            if not tg_id:
                continue
            try:
                await context.bot.send_message(chat_id=tg_id, text=text, parse_mode="Markdown")
                sent += 1
            except Exception:
                failed += 1
        return sent, failed

    async def _render_promo_home(self) -> tuple[str, InlineKeyboardMarkup]:
        promos = await self.db.select("promo_codes")
        promos.sort(key=lambda p: p.get("created_at", ""), reverse=True)
        
        lines = [
            f"🎫 *Promo Codes*\n"
            f"{A['separator']}\n"
        ]
        for p in promos:
            code = p.get("code")
            plan = p.get("plan_code", "").upper()
            days = p.get("days_grant")
            uses = p.get("uses_count", 0)
            max_uses = p.get("max_uses", 0)
            
            exp_str = ""
            if p.get("expires_at"):
                exp_dt = datetime.fromisoformat(p["expires_at"].replace("Z", "+00:00"))
                if exp_dt < datetime.now(timezone.utc):
                    exp_str = " (Expired)"
                else:
                    exp_str = f" (Expires: {_short_dt(p['expires_at'])})"
            
            lines.append(f"· `{code}` ({plan}, {days}d) — Uses: {uses}/{max_uses}{exp_str}")
            
        if not promos:
            lines.append("No active promo codes found.")
            
        caption = "\n".join(lines) + f"\n\n{A['separator']}"
        
        buttons: list[list[InlineKeyboardButton]] = []
        for p in promos[:8]:
            buttons.append([
                InlineKeyboardButton(f"❌ Delete `{p['code']}`", callback_data=f"adm_promo_del_{p['id']}")
            ])
            
        buttons.append([
            InlineKeyboardButton("➕ Create Promo", callback_data="adm_promo_create"),
        ])
        buttons.append([InlineKeyboardButton(f"{A['back']} Admin Panel", callback_data="adm_home")])
        
        return caption, InlineKeyboardMarkup(buttons)

    async def _render_channel_overview(self, page: int) -> tuple[str, InlineKeyboardMarkup]:
        configs = await self.db.select("automation_configs")
        users = await self.db.select("users")
        subs = await self.db.select("subscriptions", {"status": "active"})
        
        user_map = {u.get("telegram_user_id"): u for u in users}
        sub_map = {s.get("telegram_user_id"): s for s in subs if _not_expired(s.get("expires_at", ""))}
        
        # Sort configs by user joining date or fallback to ID
        configs.sort(key=lambda c: user_map.get(c.get("telegram_user_id"), {}).get("created_at", ""), reverse=True)
        
        total = len(configs)
        page_size = 5
        total_pages = max(1, (total + page_size - 1) // page_size)
        page = max(0, min(page, total_pages - 1))
        start = page * page_size
        page_configs = configs[start:start + page_size]
        
        lines = [
            f"📢 *Channel Overview* — Page {page + 1}/{total_pages}\n"
            f"{A['separator']}\n"
        ]
        
        for c in page_configs:
            tg_id = c.get("telegram_user_id")
            user = user_map.get(tg_id, {})
            sub = sub_map.get(tg_id, {})
            
            uname = user.get("username") or "—"
            plan_code = sub.get("plan_code", "free").upper()
            
            target_channels = c.get("target_channel") or "None"
            category = _cat_label(c.get("category"))
            enabled = c.get("enabled", True)
            status_str = "🟢 Active" if enabled else "🔴 Paused"
            
            lines.append(
                f"👤 *@{escape_markdown(uname)}* (`{tg_id}`)\n"
                f"· Plan: *{plan_code}*\n"
                f"· Category: *{category}* | Status: {status_str}\n"
                f"· Channels: `{target_channels}`\n"
                f"────────────────"
            )
            
        if not page_configs:
            lines.append("No channel configurations found.")
            
        caption = "\n".join(lines) + f"\n\n{A['separator']}"
        
        buttons: list[list[InlineKeyboardButton]] = []
        
        # Quick access to user details
        row: list[InlineKeyboardButton] = []
        for c in page_configs:
            tg_id = c.get("telegram_user_id")
            user = user_map.get(tg_id, {})
            uname = user.get("username") or str(tg_id)
            row.append(InlineKeyboardButton(f"👤 @{uname}", callback_data=f"adm_user_{tg_id}"))
            if len(row) == 2:
                buttons.append(row)
                row = []
        if row:
            buttons.append(row)
            
        # Pagination
        nav: list[InlineKeyboardButton] = []
        if page > 0:
            nav.append(InlineKeyboardButton("◀ Prev", callback_data=f"adm_channels_p{page - 1}"))
        if page < total_pages - 1:
            nav.append(InlineKeyboardButton("Next ▶", callback_data=f"adm_channels_p{page + 1}"))
        if nav:
            buttons.append(nav)
            
        buttons.append([InlineKeyboardButton(f"{A['back']} Admin Panel", callback_data="adm_home")])
        
        return caption, InlineKeyboardMarkup(buttons)


# ─── Helpers ───────────────────────────────────────────────

def _not_expired(value: str) -> bool:
    if not value:
        return False
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt > datetime.now(timezone.utc)
    except Exception:
        return False


def _short_dt(value: str) -> str:
    if not value:
        return "—"
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.strftime("%d %b %Y")
    except Exception:
        return "—"


def _pct(part: int, total: int) -> str:
    if total == 0:
        return "0%"
    return f"{part / total * 100:.1f}%"


def _avg(total: Decimal, count: int) -> str:
    if count == 0:
        return "$0.00"
    return f"${total / count:,.2f}"
