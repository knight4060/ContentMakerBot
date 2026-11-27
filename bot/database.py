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

    async def get_user_settings(self, telegram_id: int) -> dict[str, Any]:
        response = await asyncio.to_thread(
            lambda: self._client.table("user_settings").select("*")
            .eq("telegram_id", telegram_id).maybe_single().execute()
        )
        return response.data or {}

    async def update_user_settings(self, telegram_id: int, **values: Any) -> None:
        allowed = {"ai_model", "default_platform", "notifications_enabled"}
        payload = {key: value for key, value in values.items() if key in allowed}
        if not payload:
            return
        payload["telegram_id"] = telegram_id
        await asyncio.to_thread(
            lambda: self._client.table("user_settings")
            .upsert(payload, on_conflict="telegram_id").execute()
        )

    async def get_usage(self, telegram_id: int) -> dict[str, Any]:
        from datetime import date
        today = date.today().isoformat()
        response = await asyncio.to_thread(
            lambda: self._client.table("ai_usage_daily").select("*")
            .eq("telegram_id", telegram_id).eq("usage_date", today)
            .maybe_single().execute()
        )
        return response.data or {"analyses_used": 0, "bonus_credits_used": 0}

    async def record_analysis(self, telegram_id: int) -> None:
        from datetime import date
        today = date.today().isoformat()
        current = await self.get_usage(telegram_id)
        payload = {
            "telegram_id": telegram_id,
            "usage_date": today,
            "analyses_used": int(current.get("analyses_used", 0)) + 1,
            "bonus_credits_used": int(current.get("bonus_credits_used", 0)),
        }
        await asyncio.to_thread(
            lambda: self._client.table("ai_usage_daily")
            .upsert(payload, on_conflict="telegram_id,usage_date").execute()
        )

    async def get_recent_analyses(self, telegram_id: int, limit: int = 5) -> list[dict[str, Any]]:
        response = await asyncio.to_thread(
            lambda: self._client.table("ai_analyses").select(
                "source_platform,source_url,score,status,created_at"
            ).eq("telegram_id", telegram_id).order("created_at", desc=True)
            .limit(max(1, min(limit, 10))).execute()
        )
        return response.data or []

    async def get_user_count(self) -> int:
        response = await asyncio.to_thread(
            lambda: self._client.table("telegram_users").select("telegram_id", count="exact").limit(1).execute()
        )
        return int(response.count or 0)

    async def is_blocked(self, telegram_id: int) -> bool:
        response = await asyncio.to_thread(
            lambda: self._client.table("telegram_users").select("is_blocked")
            .eq("telegram_id", telegram_id).maybe_single().execute()
        )
        return bool((response.data or {}).get("is_blocked", False))

    async def set_blocked(self, telegram_id: int, blocked: bool) -> None:
        await asyncio.to_thread(
            lambda: self._client.table("telegram_users")
            .update({"is_blocked": blocked}).eq("telegram_id", telegram_id).execute()
        )

    async def get_all_user_ids(self) -> list[int]:
        response = await asyncio.to_thread(
            lambda: self._client.table("telegram_users").select("telegram_id").eq("is_blocked", False).limit(10000).execute()
        )
        return [int(row["telegram_id"]) for row in (response.data or []) if row.get("telegram_id") is not None]

    async def start_trial_if_new(self, telegram_id: int) -> None:
        from datetime import datetime, timedelta, timezone
        row = await asyncio.to_thread(
            lambda: self._client.table("telegram_users").select("trial_used")
            .eq("telegram_id", telegram_id).maybe_single().execute()
        )
        if (row.data or {}).get("trial_used"):
            return
        now = datetime.now(timezone.utc)
        await asyncio.to_thread(
            lambda: self._client.table("telegram_users").update({
                "trial_started_at": now.isoformat(),
                "trial_ends_at": (now + timedelta(days=3)).isoformat(),
                "trial_used": True,
            }).eq("telegram_id", telegram_id).execute()
        )

    async def get_active_subscription(self, telegram_id: int) -> dict[str, Any] | None:
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc).isoformat()
        response = await asyncio.to_thread(
            lambda: self._client.table("subscriptions").select("*")
            .eq("telegram_id", telegram_id).eq("status", "active")
            .gt("expires_at", now).order("expires_at", desc=True).limit(1).execute()
        )
        return (response.data or [None])[0]

    async def activate_subscription(self, telegram_id: int, plan: str, days: int = 30) -> None:
        from datetime import datetime, timedelta, timezone
        now = datetime.now(timezone.utc)
        payload = {
            "telegram_id": telegram_id, "plan": plan, "status": "active",
            "starts_at": now.isoformat(),
            "expires_at": (now + timedelta(days=days)).isoformat(),
            "granted_by_admin": False,
        }
        await asyncio.to_thread(
            lambda: self._client.table("subscriptions").insert(payload).execute()
        )

    async def save_star_payment(self, telegram_id: int, plan: str, stars: int, charge_id: str) -> None:
        await asyncio.to_thread(
            lambda: self._client.table("star_payments").insert({
                "telegram_id": telegram_id, "plan": plan, "stars_amount": stars,
                "telegram_charge_id": charge_id, "status": "paid",
                "paid_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
            }).execute()
        )

    async def add_referral(self, inviter_id: int, invited_id: int) -> bool:
        if inviter_id == invited_id:
            return False
        existing = await asyncio.to_thread(
            lambda: self._client.table("referrals").select("id")
            .eq("invited_telegram_id", invited_id).limit(1).execute()
        )
        if existing.data:
            return False
        await asyncio.to_thread(
            lambda: self._client.table("telegram_users").update({"referred_by": inviter_id})
            .eq("telegram_id", invited_id).execute()
        )
        await asyncio.to_thread(
            lambda: self._client.table("referrals").insert({
                "inviter_telegram_id": inviter_id,
                "invited_telegram_id": invited_id,
                "status": "pending",
                "bonus_credits": 1,
            }).execute()
        )
        return True

    async def qualify_referral(self, invited_id: int) -> None:
        from datetime import datetime, timezone
        rows = await asyncio.to_thread(
            lambda: self._client.table("referrals").select("*")
            .eq("invited_telegram_id", invited_id).eq("status", "pending").limit(1).execute()
        )
        if not rows.data:
            return
        referral = rows.data[0]
        await asyncio.to_thread(
            lambda: self._client.table("referrals").update({
                "status": "qualified", "qualified_at": datetime.now(timezone.utc).isoformat()
            }).eq("id", referral["id"]).execute()
        )
        inviter = int(referral["inviter_telegram_id"])
        from datetime import date
        today = date.today().isoformat()
        usage = await self.get_usage(inviter)
        payload = {
            "telegram_id": inviter, "usage_date": today,
            "analyses_used": int(usage.get("analyses_used", 0)),
            "bonus_credits_used": int(usage.get("bonus_credits_used", 0)) - 1,
        }
        # A negative bonus_credits_used value represents one earned credit.
        await asyncio.to_thread(
            lambda: self._client.table("ai_usage_daily")
            .upsert(payload, on_conflict="telegram_id,usage_date").execute()
        )
