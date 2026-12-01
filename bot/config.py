from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


def parse_admin_ids(raw: str) -> frozenset[int]:
    result: set[int] = set()
    for value in raw.split(","):
        value = value.strip()
        if value:
            try:
                result.add(int(value))
            except ValueError as exc:
                raise ValueError("ADMIN_IDS must be comma-separated numeric Telegram IDs") from exc
    return frozenset(result)


@dataclass(frozen=True, slots=True)
class Settings:
    bot_token: str
    supabase_url: str
    supabase_service_role_key: str
    admin_ids: frozenset[int]
    gemini_api_key: str
    gemini_model: str
    gemini_fallback_model: str
    log_level: str
    miniapp_url: str

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            bot_token=os.getenv("BOT_TOKEN", "").strip(),
            supabase_url=os.getenv("SUPABASE_URL", "").strip(),
            supabase_service_role_key=os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip(),
            admin_ids=parse_admin_ids(os.getenv("ADMIN_IDS", "")),
            gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip(),
            gemini_fallback_model=os.getenv("GEMINI_FALLBACK_MODEL", "gemini-2.5-flash-lite").strip(),
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
            miniapp_url=os.getenv("MINIAPP_URL", "https://content-maker-bot-steel.vercel.app").strip(),
        )

    def validate_for_bot(self) -> None:
        missing = [
            name for name, value in (
                ("BOT_TOKEN", self.bot_token),
                ("SUPABASE_URL", self.supabase_url),
                ("SUPABASE_SERVICE_ROLE_KEY", self.supabase_service_role_key),
            ) if not value
        ]
        if missing:
            raise RuntimeError("Missing required environment variables: " + ", ".join(missing))


settings = Settings.from_env()
