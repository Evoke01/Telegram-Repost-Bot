import os

file_path = r"c:\Users\EVOKE\Documents\GitHub\Telegram Repost Bot\management_bot.py"
with open(file_path, "r", encoding="utf-8") as f:
    content = f.read()

old_dash = '''
    async def _render_dashboard(self, user_id: int, context: ContextTypes.DEFAULT_TYPE) -> tuple[str, InlineKeyboardMarkup]:
        cache = await self._get_cached_data(user_id, context)
        user_data = cache["user_data"]
        config_data = cache["config_data"]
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

        target_channels = config_data.get("target_channel") or ""
        channels = [c.strip() for c in target_channels.split(",") if c.strip()]
        ch_str = f"{len(channels)}/{max_ch} connected"

        category = config_data.get("category")
        cat_str = _cat_label(category)

        caption = (
            f"🚀 *Welcome to Axora Dashboard*\\n\\n"
            f"The #1 automated Telegram channel content bot.\\n"
            f"🧠 *Powered by Multi-AI & Vision Intelligence*\\n\\n"
            f"💰 Balance: ${balance}\\n"
            f"📊 Plan: {plan_str}\\n"
            f"📢 Channels: {ch_str}\\n"
            f"📂 Category: {cat_str}"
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
                InlineKeyboardButton("🎫 Promo Code", callback_data="claim_promo"),
                InlineKeyboardButton("❓ Help", callback_data="help"),
            ]
        ]
        return caption, InlineKeyboardMarkup(keyboard)
'''

new_dash = '''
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

        caption = (
            f"🚀 *Welcome to Axora Dashboard*\\n\\n"
            f"The #1 automated Telegram channel content bot.\\n"
            f"🧠 *Powered by Multi-AI & Vision Intelligence*\\n\\n"
            f"💰 Balance: ${balance}\\n"
            f"📊 Plan: {plan_str}\\n"
            f"📢 Channels: {ch_str}\\n"
            f"📂 Category: {cat_str}"
        )

        keyboard = [
            [
                InlineKeyboardButton("📢 My Channels", callback_data="channels"),
            ],
            [
                InlineKeyboardButton("💰 Wallet", callback_data="wallet"),
                InlineKeyboardButton("📊 Plans", callback_data="plans"),
            ],
            [
                InlineKeyboardButton("🔗 Referral", callback_data="referral"),
                InlineKeyboardButton("❓ Help", callback_data="help"),
            ],
            [
                InlineKeyboardButton("🎫 Promo Code", callback_data="claim_promo"),
            ]
        ]
        return caption, InlineKeyboardMarkup(keyboard)
'''

if old_dash.strip() in content:
    content = content.replace(old_dash.strip(), new_dash.strip())
else:
    print("Could not find _render_dashboard")

with open(file_path, "w", encoding="utf-8") as f:
    f.write(content)
print("done")
