from typing import Any
from urllib.parse import quote

import httpx


class SupabaseError(RuntimeError):
    pass


class SupabaseRestClient:
    def __init__(self, url: str, service_role_key: str) -> None:
        self.url = url.rstrip("/")
        self.headers = {
            "apikey": service_role_key,
            "Authorization": f"Bearer {service_role_key}",
            "Content-Type": "application/json",
        }

    async def select(
        self,
        table: str,
        filters: dict[str, Any] | None = None,
        *,
        order: str | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        params: dict[str, str] = {"select": "*"}
        for key, value in (filters or {}).items():
            params[key] = _filter_value(value)
        if order:
            params["order"] = order
        if limit is not None:
            params["limit"] = str(limit)
        return await self._request("GET", table, params=params)

    async def insert(self, table: str, payload: dict[str, Any]) -> dict[str, Any]:
        rows = await self._request(
            "POST",
            table,
            json=payload,
            extra_headers={"Prefer": "return=representation"},
        )
        return rows[0] if rows else {}

    async def upsert(
        self,
        table: str,
        payload: dict[str, Any],
        conflict_target: str,
    ) -> dict[str, Any]:
        rows = await self._request(
            "POST",
            table,
            params={"on_conflict": conflict_target},
            json=payload,
            extra_headers={
                "Prefer": "resolution=merge-duplicates,return=representation",
            },
        )
        return rows[0] if rows else {}

    async def update(
        self,
        table: str,
        filters: dict[str, Any],
        payload: dict[str, Any],
    ) -> list[dict[str, Any]]:
        return await self._request(
            "PATCH",
            table,
            params={key: _filter_value(value) for key, value in filters.items()},
            json=payload,
            extra_headers={"Prefer": "return=representation"},
        )

    async def delete(
        self,
        table: str,
        filters: dict[str, Any],
    ) -> list[dict[str, Any]]:
        return await self._request(
            "DELETE",
            table,
            params={key: _filter_value(value) for key, value in filters.items()},
            extra_headers={"Prefer": "return=representation"},
        )

    async def _request(
        self,
        method: str,
        table: str,
        *,
        params: dict[str, str] | None = None,
        json: Any | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> Any:
        headers = {**self.headers, **(extra_headers or {})}
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.request(
                method,
                f"{self.url}/rest/v1/{quote(table)}",
                params=params,
                json=json,
                headers=headers,
            )
        if response.status_code >= 400:
            raise SupabaseError(f"{method} {table} failed: {response.status_code} {response.text}")
        if not response.text:
            return []
        return response.json()


def _filter_value(value: Any) -> str:
    if isinstance(value, str) and "." in value[:8]:
        return value
    if isinstance(value, bool):
        return f"eq.{str(value).lower()}"
    if value is None:
        return "is.null"
    if isinstance(value, list):
        joined = ",".join(str(item) for item in value)
        return f"in.({joined})"
    return f"eq.{value}"
