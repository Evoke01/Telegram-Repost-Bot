import re

file_path = r"c:\Users\EVOKE\Documents\GitHub\Telegram Repost Bot\management_bot.py"
with open(file_path, "r", encoding="utf-8") as f:
    content = f.read()

def replace_block(text, search, replacement):
    if search.strip() in text:
        return text.replace(search.strip(), replacement.strip())
    else:
        print(f"COULD NOT FIND:\\n{search[:200]}...")
        return text

search_dash = '''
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

repl_dash = '''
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
                f"\\n\\n👇 *Getting Started (1/3)* 👇\\n"
                f"You don't have any channels connected yet!\\n"
                f"Tap *📢 My Channels* below to add your first channel."
            )
        elif missing_category:
            onboarding_widget = (
                f"\\n\\n👇 *Getting Started (2/3)* 👇\\n"
                f"Channel connected! Now tell Axora what content to post.\\n"
                f"Tap *📢 My Channels* ➔ select your channel ➔ tap *📂 Category*."
            )
        elif not has_sub:
            onboarding_widget = (
                f"\\n\\n👇 *Getting Started (3/3)* 👇\\n"
                f"Your channel is ready! To activate 24/7 automation and unlock premium AI features, upgrade your plan.\\n"
                f"Tap *📊 Plans* below to subscribe."
            )
        else:
            onboarding_widget = (
                f"\\n\\n🟢 *All Systems Go!*\\n"
                f"Your automation is running smoothly."
            )

        caption = (
            f"🚀 *Welcome to Axora Dashboard*\\n\\n"
            f"The #1 automated Telegram channel content bot.\\n"
            f"🧠 *Powered by Multi-AI & Vision Intelligence*\\n\\n"
            f"💰 Balance: ${balance}\\n"
            f"📊 Plan: {plan_str}\\n"
            f"📢 Channels: {ch_str}\\n"
            f"📂 Category: {cat_str}"
            f"{onboarding_widget}"
        )

        keyboard = [
            [
                InlineKeyboardButton("📢 My Channels (Setup & Manage)", callback_data="channels"),
            ],
            [
                InlineKeyboardButton("💰 Wallet (Balance & Ref)", callback_data="wallet"),
                InlineKeyboardButton("📊 Plans (Upgrade)", callback_data="plans"),
            ],
            [
                InlineKeyboardButton("🔗 Referral (Earn $$)", callback_data="referral"),
                InlineKeyboardButton("❓ Help (Guide)", callback_data="help"),
            ],
            [
                InlineKeyboardButton("🎫 Claim Promo Code", callback_data="claim_promo"),
            ]
        ]
        return caption, InlineKeyboardMarkup(keyboard)
'''

content = replace_block(content, search_dash, repl_dash)

with open(file_path, "w", encoding="utf-8") as f:
    f.write(content)
print("done")
