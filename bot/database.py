from __future__ import annotations

import asyncio
from typing import Any

from supabase import Client, create_client


class Database:
    """Async wrapper for the synchronous Supabase Python client.

    This service-role client is for trusted server-side use only.
    Never send its key to a user or expose it in a public client.
    """

    def __init__(self, url: str, service_role_key: str) -> None:
        self._client: Client = create_client(url, service_role_key)

    async def upsert_user(
        self,
        telegram_id: int,
        username: str | None,
        first_name: str | None,
        language_code: str | None = None,
    ) -> None:
        payload: dict[str, Any] = {
            "telegram_id": telegram_id,
            "username": username,
            "first_name": first_name,
        }
        if language_code in {"uz", "en", "ru"}:
            payload["language_code"] = language_code
        await asyncio.to_thread(
            lambda: self._client.table("telegram_users")
            .upsert(payload, on_conflict="telegram_id").execute()
        )

    async def set_language(self, telegram_id: int, language: str) -> None:
        if language not in {"uz", "en", "ru"}:
            raise ValueError("Unsupported language")
        await asyncio.to_thread(
            lambda: self._client.table("telegram_users")
            .update({"language_code": language})
            .eq("telegram_id", telegram_id).execute()
        )

    async def get_language(self, telegram_id: int) -> str:
        response = await asyncio.to_thread(
            lambda: self._client.table("telegram_users")
            .select("language_code")
            .eq("telegram_id", telegram_id)
            .maybe_single().execute()
        )
        return (response.data or {}).get("language_code", "uz")
