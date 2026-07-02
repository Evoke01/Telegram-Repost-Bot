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

# In handle_callback, replace categories, cat_X, settings, etc.
search_cb = '''
            elif data == "categories":
                caption, reply_markup = await self._render_categories(user_id, context)
                await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")

            elif data.startswith("cat_"):
                category = data.split("_", 1)[1]
                await self._upsert_config(user_id, {"category": category})
                context.user_data["cache"] = None
                caption, reply_markup = await self._render_categories(user_id, context)
                await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")
'''

repl_cb = '''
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
'''
content = replace_block(content, search_cb, repl_cb)

search_cb2 = '''
            elif data == "settings":
                caption, reply_markup = await self._render_settings(user_id, context)
                await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")

            elif data == "change_branding":
                cache = await self._get_cached_data(user_id, context)
                if not self._has_active_sub(cache):
                    await self._show_sub_required(query, "change branding", "settings")
                    return
                context.user_data["state"] = "WAITING_BRANDING_INPUT"
                caption = (
                    f"◈ *Change Branding*\\n\\n"
                    "Send your custom branding text. This appears at the bottom of all automated posts.\\n\\n"
                    f"{E['arrow']} Example: `Follow @MyChannel`\\n"
                    f"{E['arrow']} Send `none` to disable branding."
                )
                keyboard = [
                    [InlineKeyboardButton(f"{E['back']} Settings", callback_data="settings")]
                ]
                await query.edit_message_caption(caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")

            elif data == "change_posts":
                cache = await self._get_cached_data(user_id, context)
                has_sub = self._has_active_sub(cache)
                plan = get_plan(cache["sub_data"].get("plan_code", "free") if has_sub else "free")
                max_posts = plan.posts_per_day
                context.user_data["state"] = "WAITING_POSTS_INPUT"
                caption = (
                    f"◈ *Posts Per Day*\\n\\n"
                    f"Your plan allows up to *{max_posts}* posts/day.\\n"
                    f"Send a number between *1* and *{max_posts}*."
                )
                keyboard = [
                    [InlineKeyboardButton(f"{E['back']} Settings", callback_data="settings")]
                ]
                await query.edit_message_caption(caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")

            elif data == "toggle_automation":
                cache = await self._get_cached_data(user_id, context)
                current_enabled = cache["config_data"].get("enabled", True)
                await self._upsert_config(user_id, {"enabled": not current_enabled})
                context.user_data["cache"] = None
                caption, reply_markup = await self._render_settings(user_id, context)
                await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")

            elif data == "toggle_source":
                cache = await self._get_cached_data(user_id, context)
                current_source = cache["config_data"].get("show_source", True)
                await self._upsert_config(user_id, {"show_source": not current_source})
                context.user_data["cache"] = None
                caption, reply_markup = await self._render_settings(user_id, context)
                await query.edit_message_caption(caption=caption, reply_markup=reply_markup, parse_mode="Markdown")
'''

repl_cb2 = '''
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
                    f"◈ *Change Branding for {target_chan}*\\n\\n"
                    "Send your custom branding text. This appears at the bottom of all automated posts.\\n\\n"
                    f"{E['arrow']} Example: `Follow @MyChannel`\\n"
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
                    f"◈ *Posts Per Day for {target_chan}*\\n\\n"
                    f"Your plan allows up to *{max_posts}* posts/day.\\n"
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
'''
content = replace_block(content, search_cb2, repl_cb2)

# Also fix the text handlers for BRANDING and POSTS
search_msg_brand = '''
        elif state == "WAITING_BRANDING_INPUT":
            # Use text_html to preserve premium emojis (<tg-emoji>) and bold/italic formatting
            raw_text = text.strip()  # plain text for none/empty check
            html_text = (update.message.text_html or "").strip()
            branding_val = "none" if raw_text.lower() in ("none", "empty") else html_text
            await self._upsert_config(user_id, {"branding_text": branding_val})
            context.user_data["cache"] = None

            if menu_msg_id:
                caption, reply_markup = await self._render_settings(user_id, context)
                caption = f"{E['check']} *Branding updated!*\\n\\n{caption}"
'''
repl_msg_brand = '''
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
                caption = f"{E['check']} *Branding updated!*\\n\\n{caption}"
'''
content = replace_block(content, search_msg_brand, repl_msg_brand)

search_msg_posts = '''
            await self._upsert_config(user_id, {"posts_per_day": posts_val})
            context.user_data["cache"] = None

            if menu_msg_id:
                caption, reply_markup = await self._render_settings(user_id, context)
                caption = f"{E['check']} *Posts per day → {posts_val}*\\n\\n{caption}"
'''
repl_msg_posts = '''
            target_chan = context.user_data.get("manage_channel")
            if not target_chan:
                return
            await self._upsert_config(user_id, target_chan, {"posts_per_day": posts_val})
            context.user_data["cache"] = None

            if menu_msg_id:
                caption, reply_markup = await self._render_channel_settings(user_id, target_chan, context)
                caption = f"{E['check']} *Posts per day → {posts_val}*\\n\\n{caption}"
'''
content = replace_block(content, search_msg_posts, repl_msg_posts)


with open(file_path, "w", encoding="utf-8") as f:
    f.write(content)
print("done")
