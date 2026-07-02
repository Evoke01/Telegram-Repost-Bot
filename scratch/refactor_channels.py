import re

file_path = r"c:\Users\EVOKE\Documents\GitHub\Telegram Repost Bot\management_bot.py"
with open(file_path, "r", encoding="utf-8") as f:
    content = f.read()

# Remove the old global categories and settings from dashboard
# (already done by refactor_dash.py)

# Let's replace `handle_callback` routing for channel-specific configs.
# We will use regex or find/replace to update the callback routes.

def replace_block(text, search, replacement):
    if search.strip() in text:
        return text.replace(search.strip(), replacement.strip())
    else:
        print(f"COULD NOT FIND:\n{search[:200]}...")
        return text

# Replace add_channel check
search_add = '''
            elif data == "add_channel":
                context.user_data["state"] = "WAITING_CHANNEL_INPUT"
'''
repl_add = '''
            elif data == "add_channel":
                context.user_data["state"] = "WAITING_CHANNEL_INPUT"
'''
# Actually the add_channel WAITING_CHANNEL_INPUT handler needs changing:
search_wait_chan = '''
        if state == "WAITING_CHANNEL_INPUT":
            cache = await self._get_cached_data(user_id, context)
            config_data = cache["config_data"]
            has_sub = self._has_active_sub(cache)
            plan_code = cache["sub_data"].get("plan_code", "free") if has_sub else "free"
            plan = get_plan(plan_code)
            max_ch = plan.max_channels

            target_channels = config_data.get("target_channel") or ""
            channels = [c.strip() for c in target_channels.split(",") if c.strip()]

            if len(channels) >= max_ch:
'''
repl_wait_chan = '''
        if state == "WAITING_CHANNEL_INPUT":
            cache = await self._get_cached_data(user_id, context)
            configs = cache["configs"]
            has_sub = self._has_active_sub(cache)
            plan_code = cache["sub_data"].get("plan_code", "free") if has_sub else "free"
            plan = get_plan(plan_code)
            max_ch = plan.max_channels

            channels = [c.get("target_channel") for c in configs]

            if len(channels) >= max_ch:
'''
content = replace_block(content, search_wait_chan, repl_wait_chan)

search_add_save = '''
            channels.append(text)
            new_val = ",".join(channels)
            await self._upsert_config(user_id, {"target_channel": new_val})
            context.user_data["cache"] = None
'''
repl_add_save = '''
            await self._upsert_config(user_id, text, {})
            context.user_data["cache"] = None
'''
content = replace_block(content, search_add_save, repl_add_save)

search_rem_chan = '''
            elif data.startswith("remove_chan_"):
                target_chan = data.removeprefix("remove_chan_")
                cache = await self._get_cached_data(user_id, context)
                target_channels = cache["config_data"].get("target_channel") or ""
                channels = [c.strip() for c in target_channels.split(",") if c.strip()]
                if target_chan in channels:
                    channels.remove(target_chan)
                new_val = ",".join(channels) if channels else None
                await self._upsert_config(user_id, {"target_channel": new_val})
                context.user_data["cache"] = None
                caption, reply_markup = await self._render_channels(user_id, context)
                await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")
'''
repl_rem_chan = '''
            elif data.startswith("remove_chan_"):
                target_chan = data.removeprefix("remove_chan_")
                await self.db.delete("automation_configs", {"telegram_user_id": user_id, "target_channel": target_chan})
                context.user_data["cache"] = None
                caption, reply_markup = await self._render_channels(user_id, context)
                await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")
'''
content = replace_block(content, search_rem_chan, repl_rem_chan)

# Update _render_channels to show manage buttons instead of remove
search_render_chan = '''
        target_channels = config_data.get("target_channel") or ""
        channels = [c.strip() for c in target_channels.split(",") if c.strip()]

        ch_lines = []
        for i, ch in enumerate(channels, 1):
            ch_lines.append(f"{i}. `{ch}`")
        if not ch_lines:
            ch_lines.append("No channels connected.")

        status = f"{E['active']} Active" if channels else f"{E['inactive']} Not connected"

        sub_note = ""
        if not has_sub:
            sub_note = (
                f"\\n{E['arrow']} _You can set up your channel now, but_\\n"
                f"_automation requires an active subscription._\\n"
            )

        caption = (
            f"{E['channel']} *Channels ({len(channels)}/{max_ch})*\\n"
            f"{E['separator']}\\n\\n"
            f"Status: {status}\\n\\n"
            f"*Connected Channels*:\\n" + "\\n".join(ch_lines) + "\\n"
            f"{sub_note}\\n"
            f"{E['arrow']} Add bot as admin to channel ➔ tap Add Channel ➔ send @username\\n\\n"
            f"{E['separator']}"
        )

        buttons = []
        # Disconnect buttons for each channel
        for ch in channels:
            buttons.append([InlineKeyboardButton(f"{E['remove']} Disconnect {ch}", callback_data=f"remove_chan_{ch}")])

        # Add Channel button if under limit
        if len(channels) < max_ch:
            buttons.append([InlineKeyboardButton(f"{E['add']} Add Channel", callback_data="add_channel")])
        else:
            buttons.append([InlineKeyboardButton(f"⚠️ Limit Reached ({max_ch}/{max_ch})", callback_data="noop")])

        buttons.append([InlineKeyboardButton(f"{E['back']} Menu", callback_data="menu")])

        return caption, InlineKeyboardMarkup(buttons)
'''
repl_render_chan = '''
        configs = cache["configs"]
        channels = [c.get("target_channel") for c in configs]

        ch_lines = []
        for i, config in enumerate(configs, 1):
            ch = config.get("target_channel")
            cat = _cat_label(config.get("category"))
            status = f"{E['active']} On" if config.get("enabled", True) else f"{E['pause']} Paused"
            ch_lines.append(f"{i}. `{ch}` \\n    └ {cat} | {status}")
            
        if not ch_lines:
            ch_lines.append("No channels connected.")

        status_overall = f"{E['active']} Active" if channels else f"{E['inactive']} Not connected"

        sub_note = ""
        if not has_sub:
            sub_note = (
                f"\\n{E['arrow']} _You can set up your channel now, but_\\n"
                f"_automation requires an active subscription._\\n"
            )

        caption = (
            f"{E['channel']} *Channels ({len(channels)}/{max_ch})*\\n"
            f"{E['separator']}\\n\\n"
            f"Status: {status_overall}\\n\\n"
            f"*Connected Channels*:\\n" + "\\n".join(ch_lines) + "\\n"
            f"{sub_note}\\n"
            f"{E['arrow']} Add bot as admin to channel ➔ tap Add Channel ➔ send @username\\n\\n"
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
'''
# Note: I need to replace cache["config_data"] assignment at start of _render_channels
search_rc_start = '''
    async def _render_channels(self, user_id: int, context: ContextTypes.DEFAULT_TYPE) -> tuple[str, InlineKeyboardMarkup]:
        cache = await self._get_cached_data(user_id, context)
        config_data = cache["config_data"]
'''
repl_rc_start = '''
    async def _render_channels(self, user_id: int, context: ContextTypes.DEFAULT_TYPE) -> tuple[str, InlineKeyboardMarkup]:
        cache = await self._get_cached_data(user_id, context)
'''
content = replace_block(content, search_rc_start, repl_rc_start)
content = replace_block(content, search_render_chan, repl_render_chan)

with open(file_path, "w", encoding="utf-8") as f:
    f.write(content)
print("done")
