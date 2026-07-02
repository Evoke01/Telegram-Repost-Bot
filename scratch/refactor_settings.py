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

search_cats = '''
    async def _render_categories(self, user_id: int, context: ContextTypes.DEFAULT_TYPE) -> tuple[str, InlineKeyboardMarkup]:
        cache = await self._get_cached_data(user_id, context)
        config_data = cache["config_data"]
        current_category = config_data.get("category")

        cat_str = _cat_label(current_category) if current_category else "Not set"

        caption = (
            f"{E['category']} *Categories*\\n"
            f"{E['separator']}\\n\\n"
            f"Current: *{cat_str}*\\n\\n"
            f"Select what content your channel receives:\\n\\n"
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
        keyboard.append([InlineKeyboardButton(f"{E['back']} Menu", callback_data="menu")])

        return caption, InlineKeyboardMarkup(keyboard)
'''

repl_cats = '''
    async def _render_categories(self, user_id: int, target_chan: str, context: ContextTypes.DEFAULT_TYPE) -> tuple[str, InlineKeyboardMarkup]:
        cache = await self._get_cached_data(user_id, context)
        configs = cache["configs"]
        conf = next((c for c in configs if c.get("target_channel") == target_chan), {})
        current_category = conf.get("category")

        cat_str = _cat_label(current_category) if current_category else "Not set"

        caption = (
            f"{E['category']} *Category for {target_chan}*\\n"
            f"{E['separator']}\\n\\n"
            f"Current: *{cat_str}*\\n\\n"
            f"Select what content this channel receives:\\n\\n"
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
'''
content = replace_block(content, search_cats, repl_cats)


search_settings = '''
    async def _render_settings(self, user_id: int, context: ContextTypes.DEFAULT_TYPE) -> tuple[str, InlineKeyboardMarkup]:
        cache = await self._get_cached_data(user_id, context)
        config_data = cache["config_data"]
        has_sub = self._has_active_sub(cache)

        posts_per_day = config_data.get("posts_per_day", self.settings.default_posts_per_day)
        branding_text = config_data.get("branding_text", self.settings.default_branding_text)
        enabled = config_data.get("enabled", True)
        show_source = config_data.get("show_source", True)

        target_channels = config_data.get("target_channel") or ""
        channels = [c.strip() for c in target_channels.split(",") if c.strip()]
        category = config_data.get("category")
        is_configured = len(channels) > 0 and bool(category)

        if enabled:
            if is_configured:
                auto_str = f"{E['active']} Active"
            else:
                auto_str = f"{E['inactive']} Inactive (Setup pending)"
        else:
            auto_str = f"{E['pause']} Paused"

        # Strip any HTML tags (e.g. <tg-emoji>) before displaying in Markdown mode
        branding_plain = _strip_html(branding_text)
        branding_display = f"`{branding_plain}`" if branding_plain and branding_plain.lower() not in ("none", "empty") else "Not set"
        source_str = f"{E['active']} On" if show_source else f"{E['inactive']} Off"
        source_toggle_label = f"🔗 Source Link: {source_str}"

        caption = (
            f"{E['settings']} *Settings*\\n"
            f"{E['separator']}\\n\\n"
            f"{E['arrow']}  Posts/day: *{posts_per_day}*\\n"
            f"{E['arrow']}  Branding: {branding_display}\\n"
            f"{E['arrow']}  Source Button: *{source_str}*\\n"
            f"{E['arrow']}  Automation: {auto_str}\\n\\n"
            f"{E['separator']}"
        )

        branding_label = f"{E['lock']} Branding (Paid)" if not has_sub else f"{E['active']} Branding"

        keyboard = [
            [
                InlineKeyboardButton(branding_label, callback_data="change_branding"),
                InlineKeyboardButton("Posts/Day", callback_data="change_posts"),
            ],
            [
                InlineKeyboardButton(source_toggle_label, callback_data="toggle_source"),
            ],
            [
                InlineKeyboardButton(
                    f"{E['pause']} Pause" if enabled else f"{E['play']} Resume",
                    callback_data="toggle_automation"
                )
            ],
            [InlineKeyboardButton(f"{E['back']} Menu", callback_data="menu")]
        ]
        return caption, InlineKeyboardMarkup(keyboard)
'''

repl_settings = '''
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
                auto_str = f"{E['inactive']} Inactive (Select category)"
        else:
            auto_str = f"{E['pause']} Paused"

        branding_plain = _strip_html(branding_text)
        branding_display = f"`{branding_plain}`" if branding_plain and branding_plain.lower() not in ("none", "empty") else "Not set"
        source_str = f"{E['active']} On" if show_source else f"{E['inactive']} Off"
        source_toggle_label = f"🔗 Source Link: {source_str}"

        caption = (
            f"⚙️ *Settings for {target_chan}*\\n"
            f"{E['separator']}\\n\\n"
            f"{E['category']} Category: *{_cat_label(category) if category else 'Not set'}*\\n"
            f"{E['arrow']} Posts/day: *{posts_per_day}*\\n"
            f"{E['arrow']} Branding: {branding_display}\\n"
            f"{E['arrow']} Source Button: *{source_str}*\\n"
            f"{E['arrow']} Automation: {auto_str}\\n\\n"
            f"{E['separator']}"
        )

        branding_label = f"{E['lock']} Branding (Paid)" if not has_sub else f"{E['active']} Branding"

        keyboard = [
            [
                InlineKeyboardButton(f"{E['category']} Category", callback_data="categories"),
            ],
            [
                InlineKeyboardButton(branding_label, callback_data="change_branding"),
                InlineKeyboardButton("Posts/Day", callback_data="change_posts"),
            ],
            [
                InlineKeyboardButton(source_toggle_label, callback_data="toggle_source"),
            ],
            [
                InlineKeyboardButton(
                    f"{E['pause']} Pause" if enabled else f"{E['play']} Resume",
                    callback_data="toggle_automation"
                ),
                InlineKeyboardButton(f"{E['remove']} Remove", callback_data=f"remove_chan_{target_chan}")
            ],
            [InlineKeyboardButton(f"{E['back']} Channels", callback_data="channels")]
        ]
        return caption, InlineKeyboardMarkup(keyboard)
'''

content = replace_block(content, search_settings, repl_settings)

with open(file_path, "w", encoding="utf-8") as f:
    f.write(content)
print("done")
