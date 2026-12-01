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
        data = getattr(response, "data", None) if response is not None else None
        if not isinstance(data, dict):
            return {"analyses_used": 0, "bonus_credits_used": 0}
        return {
            "analyses_used": int(data.get("analyses_used") or 0),
            "bonus_credits_used": int(data.get("bonus_credits_used") or 0),
        }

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

    async def get_daily_source_count(self, telegram_id: int, source_type: str) -> int:
        from datetime import datetime, time, timezone
        now = datetime.now(timezone.utc)
        day_start = datetime.combine(now.date(), time.min, tzinfo=timezone.utc)
        response = await asyncio.to_thread(
            lambda: self._client.table("ai_analyses").select("id", count="exact")
            .eq("telegram_id", telegram_id).eq("source_type", source_type)
            .gte("created_at", day_start.isoformat()).lt("created_at", now.isoformat())
            .limit(1).execute()
        )
        return int(response.count or 0)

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

    async def get_trial_info(self, telegram_id: int) -> dict[str, Any]:
        response = await asyncio.to_thread(
            lambda: self._client.table("telegram_users")
            .select("trial_started_at,trial_ends_at,trial_used,referred_by")
            .eq("telegram_id", telegram_id).maybe_single().execute()
        )
        data = getattr(response, "data", None) if response is not None else None
        return data if isinstance(data, dict) else {}

    async def start_trial_if_new(self, telegram_id: int) -> None:
        from datetime import datetime, timedelta, timezone
        info = await self.get_trial_info(telegram_id)
        if info.get("trial_used"):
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
        rows = response.data or []
        return rows[0] if rows else None

    async def activate_subscription(self, telegram_id: int, plan: str, days: int = 30) -> None:
        from datetime import datetime, timedelta, timezone
        now = datetime.now(timezone.utc)
        await asyncio.to_thread(
            lambda: self._client.table("subscriptions").insert({
                "telegram_id": telegram_id, "plan": plan, "status": "active",
                "starts_at": now.isoformat(),
                "expires_at": (now + timedelta(days=days)).isoformat(),
                "granted_by_admin": False,
            }).execute()
        )

    async def save_star_payment(self, telegram_id: int, plan: str, stars: int, charge_id: str) -> bool:
        existing = await asyncio.to_thread(
            lambda: self._client.table("star_payments").select("id")
            .eq("telegram_charge_id", charge_id).limit(1).execute()
        )
        if existing.data:
            return False
        from datetime import datetime, timezone
        await asyncio.to_thread(
            lambda: self._client.table("star_payments").insert({
                "telegram_id": telegram_id, "plan": plan, "stars_amount": stars,
                "telegram_charge_id": charge_id, "status": "paid",
                "paid_at": datetime.now(timezone.utc).isoformat(),
            }).execute()
        )
        return True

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
                "inviter_telegram_id": inviter_id, "invited_telegram_id": invited_id,
                "status": "pending", "bonus_credits": 1,
            }).execute()
        )
        return True

    async def qualify_referral(self, invited_id: int) -> int | None:
        from datetime import datetime, timezone
        rows = await asyncio.to_thread(
            lambda: self._client.table("referrals").select("*")
            .eq("invited_telegram_id", invited_id).eq("status", "pending").limit(1).execute()
        )
        if not rows.data:
            return None
        row = rows.data[0]
        await asyncio.to_thread(
            lambda: self._client.table("referrals").update({
                "status": "qualified", "qualified_at": datetime.now(timezone.utc).isoformat()
            }).eq("id", row["id"]).eq("status", "pending").execute()
        )
        return int(row["inviter_telegram_id"])

    async def get_referral_counts(self, telegram_id: int) -> dict[str, int]:
        response = await asyncio.to_thread(
            lambda: self._client.table("referrals").select("status")
            .eq("inviter_telegram_id", telegram_id).execute()
        )
        rows = response.data or []
        return {
            "qualified": sum(1 for row in rows if row.get("status") == "qualified"),
            "pending": sum(1 for row in rows if row.get("status") == "pending"),
        }

    async def cancel_active_subscriptions(self, telegram_id: int) -> int:
        response = await asyncio.to_thread(
            lambda: self._client.table("subscriptions").update({"status": "cancelled"})
            .eq("telegram_id", telegram_id).eq("status", "active").execute()
        )
        return len(response.data or [])

    async def grant_subscription(
        self, telegram_id: int, plan: str, days: int = 30,
        granted_by_admin: int | None = None,
    ) -> None:
        from datetime import datetime, timedelta, timezone
        now = datetime.now(timezone.utc)
        payload = {
            "telegram_id": telegram_id, "plan": plan, "status": "active",
            "starts_at": now.isoformat(),
            "expires_at": (now + timedelta(days=days)).isoformat(),
            "granted_by_admin": granted_by_admin,
        }
        await asyncio.to_thread(
            lambda: self._client.table("subscriptions").insert(payload).execute()
        )


    async def record_bonus_use(self, telegram_id: int) -> None:
        from datetime import date
        today = date.today().isoformat()
        current = await self.get_usage(telegram_id)
        payload = {
            "telegram_id": telegram_id, "usage_date": today,
            "analyses_used": int(current.get("analyses_used", 0)),
            "bonus_credits_used": int(current.get("bonus_credits_used", 0)) + 1,
        }
        await asyncio.to_thread(
            lambda: self._client.table("ai_usage_daily")
            .upsert(payload, on_conflict="telegram_id,usage_date").execute()
        )

    async def get_total_bonus_used(self, telegram_id: int) -> int:
        response = await asyncio.to_thread(
            lambda: self._client.table("ai_usage_daily").select("bonus_credits_used")
            .eq("telegram_id", telegram_id).execute()
        )
        return sum(int(row.get("bonus_credits_used", 0)) for row in (response.data or []))

    async def save_ai_analysis(
        self,
        telegram_id: int,
        source_type: str,
        source_platform: str,
        output_language: str,
        result: str,
        source_url: str | None = None,
        score: int | None = None,
    ) -> None:
        from datetime import datetime, timezone
        payload = {
            "telegram_id": telegram_id,
            "source_type": source_type,
            "source_platform": source_platform,
            "source_url": source_url,
            "output_language": output_language,
            "analysis_result": result,
            "score": score,
            "status": "completed",
            "completed_at": datetime.now(timezone.utc).isoformat(),
        }
        await asyncio.to_thread(
            lambda: self._client.table("ai_analyses").insert(payload).execute()
        )


    async def add_sponsor_channel(self, chat_id: int, title: str, username: str) -> None:
        await asyncio.to_thread(
            lambda: self._client.table("sponsor_channels").upsert({
                "chat_id": chat_id, "title": title, "username": username.lstrip("@"),
                "is_active": True,
            }, on_conflict="chat_id").execute()
        )

    async def get_sponsor_channels(self) -> list[dict[str, Any]]:
        response = await asyncio.to_thread(
            lambda: self._client.table("sponsor_channels").select(
                "id,chat_id,title,username,is_active"
            ).eq("is_active", True).order("created_at").execute()
        )
        return response.data or []

    async def remove_sponsor_channel(self, sponsor_id: str) -> None:
        await asyncio.to_thread(
            lambda: self._client.table("sponsor_channels").delete()
            .eq("id", sponsor_id).execute()
        )


    async def advisor_quota_action(self, telegram_id: int, action: str) -> dict[str, Any]:
        """Atomically start, stop, or inspect a user's Asia/Tashkent daily advisor quota."""
        if action not in {"start", "stop", "status"}:
            raise ValueError("Unsupported advisor quota action")
        response = await asyncio.to_thread(
            lambda: self._client.rpc(
                "advisor_daily_quota_action",
                {"p_telegram_id": telegram_id, "p_action": action},
            ).execute()
        )
        data = getattr(response, "data", None)
        if isinstance(data, list):
            data = data[0] if data else None
        if not isinstance(data, dict):
            raise RuntimeError("Advisor quota RPC returned an invalid response")
        return data
