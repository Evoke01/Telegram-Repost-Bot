import os

file_path = r"c:\Users\EVOKE\Documents\GitHub\Telegram Repost Bot\management_bot.py"
with open(file_path, "r", encoding="utf-8") as f:
    content = f.read()

# Replace _get_cached_data returning a single config_data dict
# with configs: list
old_cache = '''
    async def _get_cached_data(self, user_id: int, context: ContextTypes.DEFAULT_TYPE, force: bool = False) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        cache = context.user_data.get("cache")
        if cache and not force:
            timestamp = cache.get("timestamp")
            if timestamp and (now - timestamp).total_seconds() < 10:
                return cache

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
'''

new_cache = '''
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
'''
if old_cache.strip() in content:
    content = content.replace(old_cache.strip(), new_cache.strip())
else:
    print("Could not find _get_cached_data")

# Save changes
with open(file_path, "w", encoding="utf-8") as f:
    f.write(content)

print("done")
