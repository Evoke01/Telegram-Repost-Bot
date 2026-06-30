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

# Refactoring _render_channels to show missing category warning
search_chan = '''
        ch_lines = []
        for i, config in enumerate(configs, 1):
            ch = config.get("target_channel")
            cat = _cat_label(config.get("category"))
            status = f"{E['active']} On" if config.get("enabled", True) else f"{E['pause']} Paused"
            ch_lines.append(f"{i}. `{ch}` \\n    └ {cat} | {status}")
'''

repl_chan = '''
        ch_lines = []
        for i, config in enumerate(configs, 1):
            ch = config.get("target_channel")
            raw_cat = config.get("category")
            cat = _cat_label(raw_cat) if raw_cat else "⚠️ Missing Category"
            if not raw_cat:
                status = "🟡 Setup Pending"
            else:
                status = f"{E['active']} On" if config.get("enabled", True) else f"{E['pause']} Paused"
            ch_lines.append(f"{i}. `{ch}` \\n    └ {cat} | {status}")
'''

content = replace_block(content, search_chan, repl_chan)


# Refactoring _render_channel_settings to show detailed warnings and better button labels
search_settings = '''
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
'''

repl_settings = '''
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
                f"\\n⚠️ *Action Required* ⚠️\\n"
                f"You must set a Category before automation can begin. "
                f"Tap the Category button below to pick what kind of content to post.\\n"
                f"{E['separator']}\\n"
            )

        caption = (
            f"⚙️ *Settings for {target_chan}*\\n"
            f"{E['separator']}\\n\\n"
            f"{E['category']} Category: *{_cat_label(category) if category else '⚠️ NOT SET'}*\\n"
            f"{E['arrow']} Posts/day: *{posts_per_day}*\\n"
            f"{E['arrow']} Branding: {branding_display}\\n"
            f"{E['arrow']} Source Button: *{source_str}*\\n"
            f"{E['arrow']} Automation: {auto_str}\\n\\n"
            f"{E['separator']}"
            f"{warning_block}"
        )

        branding_label = f"{E['lock']} Custom Branding" if not has_sub else f"📝 Change Branding"

        keyboard = [
            [
                InlineKeyboardButton(f"{E['category']} Select Category", callback_data="categories"),
            ],
            [
                InlineKeyboardButton(branding_label, callback_data="change_branding"),
                InlineKeyboardButton("⏱ Posts/Day", callback_data="change_posts"),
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
'''

content = replace_block(content, search_settings, repl_settings)

with open(file_path, "w", encoding="utf-8") as f:
    f.write(content)
print("done")
