import re

with open("management_bot.py", "r", encoding="utf-8") as f:
    content = f.read()

# 1. Update _get_config_data to return list
content = re.sub(
    r'async def _get_config_data\(self, user_id: int\) -> dict\[str, Any\]:\s*rows = await self\.db\.select\("automation_configs", \{"telegram_user_id": user_id\}, limit=1\)\s*return rows\[0\] if rows else \{\}',
    r'''async def _get_config_data(self, user_id: int) -> list[dict[str, Any]]:
        return await self.db.select("automation_configs", {"telegram_user_id": user_id})''',
    content
)

# 2. Update cache key
content = re.sub(
    r'"config_data": config_data,',
    r'"configs": config_data,',
    content
)

with open("management_bot.py", "w", encoding="utf-8") as f:
    f.write(content)
print("done")
