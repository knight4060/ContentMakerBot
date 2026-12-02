from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import tempfile
import time
from pathlib import Path
from urllib.parse import parse_qsl

from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)
MAX_VIDEO_BYTES = 20 * 1024 * 1024
MAX_INIT_DATA_AGE_SECONDS = 24 * 60 * 60
ADVISOR_DAILY_LIMIT_SECONDS = 15 * 60
ADVISOR_SESSIONS: dict[int, dict[str, object]] = {}


class SeoRequest(BaseModel):
    topic: str = Field(min_length=1, max_length=2000)
    platform: str
    language: str


class ContentRequest(BaseModel):
    topic: str = Field(min_length=1, max_length=2000)
    platform: str
    language: str


class AdvisorRequest(BaseModel):
    message: str = Field(min_length=1, max_length=3000)


def validate_telegram_init_data(raw: str, bot_token: str) -> dict:
    """Verify Telegram Mini App initData using the bot-token HMAC procedure."""
    if not raw or len(raw) > 16_384:
        raise ValueError("Telegram initData is missing or too large")
    pairs = parse_qsl(raw, keep_blank_values=True, strict_parsing=True)
    values: dict[str, str] = {}
    for key, value in pairs:
        if key in values:
            raise ValueError("Duplicate Telegram initData field")
        values[key] = value
    received_hash = values.pop("hash", None)
    if not received_hash or len(received_hash) != 64:
        raise ValueError("Telegram initData hash is missing")
    data_check_string = "\n".join(
        f"{key}={value}" for key, value in sorted(values.items())
    )
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    calculated_hash = hmac.new(
        secret_key, data_check_string.encode(), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(calculated_hash, received_hash):
        raise ValueError("Telegram initData signature is invalid")
    try:
        auth_date = int(values["auth_date"])
        user = json.loads(values["user"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError("Telegram initData user/auth_date is invalid") from exc
    now = int(time.time())
    if auth_date > now + 60 or now - auth_date > MAX_INIT_DATA_AGE_SECONDS:
        raise ValueError("Telegram initData has expired")
    if not isinstance(user, dict) or not isinstance(user.get("id"), int):
        raise ValueError("Telegram user data is invalid")
    return {"user": user, "auth_date": auth_date}


def create_app(
    database,
    settings,
    *,
    advisor_system_prompt,
    can_use_advisor,
    can_use_ai,
    get_ai_entitlement,
    record_ai_use,
) -> FastAPI:
    from bot.ai_seo import generate_seo_content
    from bot.ai_content import generate_caption_and_hashtags, generate_video_platform_content
    from bot.ai_video import analyze_video
    from google import genai

    app = FastAPI(title="ContentMaker API", version="1.0.0")
    allowed_origins = [
        item.strip()
        for item in os.getenv("MINIAPP_ALLOWED_ORIGINS", "*").split(",")
        if item.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins or ["*"],
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    async def authenticated_user(authorization: str | None) -> dict:
        if not authorization or not authorization.startswith("tma "):
            raise HTTPException(status_code=401, detail="Telegram autentifikatsiyasi talab qilinadi.")
        try:
            verified = validate_telegram_init_data(
                authorization[4:].strip(), settings.bot_token
            )
        except ValueError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        user = verified["user"]
        telegram_id = int(user["id"])
        try:
            if await database.is_blocked(telegram_id):
                raise HTTPException(status_code=403, detail="Hisobingiz bloklangan.")
            language_code = user.get("language_code")
            await database.upsert_user(
                telegram_id=telegram_id,
                username=user.get("username"),
                first_name=user.get("first_name"),
                language_code=language_code if language_code in {"uz", "en", "ru"} else None,
            )
        except HTTPException:
            raise
        except Exception as exc:
            logger.exception("Mini App user lookup failed")
            raise HTTPException(status_code=503, detail="Foydalanuvchi ma'lumotlarini tekshirib bo'lmadi.") from exc
        return user

    async def require_ai_quota(telegram_id: int) -> bool:
        allowed, reason, use_bonus = await can_use_ai(telegram_id)
        if not allowed:
            raise HTTPException(status_code=429, detail=reason)
        return use_bonus

    @app.get("/health")
    async def health():
        return {"ok": True, "service": "contentmaker-api"}

    @app.post("/api/telegram/auth")
    async def telegram_auth(authorization: str | None = Header(default=None)):
        user = await authenticated_user(authorization)
        telegram_id = int(user["id"])
        try:
            plan, _limit, _unused, _extra = await get_ai_entitlement(telegram_id)
            subscription = await database.get_active_subscription(telegram_id)
            trial = await database.get_trial_info(telegram_id)
            expires_at = (
                subscription.get("expires_at") if subscription
                else trial.get("trial_ends_at") if plan == "creator_trial"
                else None
            )
            advisor_allowed = await can_use_advisor(telegram_id)
            advisor_remaining = (
                int((await database.advisor_quota_action(telegram_id, "status")).get("remaining_seconds", ADVISOR_DAILY_LIMIT_SECONDS))
                if advisor_allowed else ADVISOR_DAILY_LIMIT_SECONDS
            )
            return {
                "user": {
                    "id": telegram_id,
                    "first_name": str(user.get("first_name") or "Creator")[:128],
                    "username": user.get("username"),
                    "photo_url": user.get("photo_url"),
                },
                "plan": plan,
                "expires_at": expires_at,
                "advisor_allowed": advisor_allowed,
                "advisor_remaining_seconds": advisor_remaining,
            }
        except Exception as exc:
            logger.exception("Mini App entitlement lookup failed")
            raise HTTPException(status_code=503, detail="Obuna ma'lumotlarini olishda xatolik.") from exc

    @app.post("/api/video/analyze")
    async def video_analyze(
        video: UploadFile = File(...),
        language: str = Form(default="uz"),
        authorization: str | None = Header(default=None),
    ):
        user = await authenticated_user(authorization)
        telegram_id = int(user["id"])
        if not settings.gemini_api_key:
            raise HTTPException(status_code=503, detail="Gemini API hozircha sozlanmagan.")
        mime_type = video.content_type or "application/octet-stream"
        suffix = Path(video.filename or "upload.mp4").suffix.lower()
        allowed_types = {
            ".mp4": "video/mp4",
            ".mov": "video/quicktime",
            ".webm": "video/webm",
        }
        if suffix not in allowed_types or mime_type not in {
            allowed_types[suffix], "application/octet-stream"
        }:
            raise HTTPException(status_code=415, detail="Faqat MP4, MOV yoki WEBM video yuboring.")
        use_bonus = await require_ai_quota(telegram_id)
        temp_path = None
        try:
            total = 0
            with tempfile.NamedTemporaryFile(
                prefix="contentmaker_api_", suffix=suffix, delete=False
            ) as temp:
                temp_path = temp.name
                while chunk := await video.read(1024 * 1024):
                    total += len(chunk)
                    if total > MAX_VIDEO_BYTES:
                        raise HTTPException(status_code=413, detail="Video 20 MB dan katta bo'lmasligi kerak.")
                    temp.write(chunk)
            if total == 0:
                raise HTTPException(status_code=400, detail="Video fayli bo'sh.")
            language = language if language in {"uz", "en", "ru"} else "uz"
            result = await asyncio.to_thread(
                analyze_video,
                temp_path,
                allowed_types[suffix],
                language,
                settings.gemini_api_key,
                settings.gemini_model,
                settings.gemini_fallback_model,
            )
            await record_ai_use(telegram_id, use_bonus)
            try:
                await database.save_ai_analysis(
                    telegram_id, "video_analysis", "video", language, result
                )
            except Exception:
                logger.exception("Could not save Mini App video analysis history")
            return {"result": result}
        except HTTPException:
            raise
        except Exception as exc:
            logger.exception("Mini App video analysis failed")
            raise HTTPException(status_code=502, detail="Video tahlilida xatolik yuz berdi. Qayta urinib ko'ring.") from exc
        finally:
            await video.close()
            if temp_path:
                try:
                    os.unlink(temp_path)
                except FileNotFoundError:
                    pass

    @app.post("/api/seo/generate")
    async def seo_generate(
        payload: SeoRequest,
        authorization: str | None = Header(default=None),
    ):
        user = await authenticated_user(authorization)
        telegram_id = int(user["id"])
        if not settings.gemini_api_key:
            raise HTTPException(status_code=503, detail="Gemini API hozircha sozlanmagan.")
        if payload.platform not in {"instagram", "youtube", "tiktok", "pinterest"}:
            raise HTTPException(status_code=422, detail="Platforma noto'g'ri tanlangan.")
        if payload.language not in {"uz", "en", "ru"}:
            raise HTTPException(status_code=422, detail="Natija tili noto'g'ri tanlangan.")
        plan, _ai_limit, _unused, _extra = await get_ai_entitlement(telegram_id)
        seo_limits = {"free": 5, "starter": 10, "creator": 20, "creator_trial": 20, "ultimate": None}
        seo_limit = seo_limits.get(plan, 5)
        seo_used = await database.get_daily_source_count(telegram_id, "seo_generation")
        if seo_limit is not None and seo_used >= seo_limit:
            raise HTTPException(status_code=429, detail=f"Bugungi SEO limitingiz tugadi ({seo_limit} ta). Tarifingizni yangilang yoki ertaga qayta urinib ko‘ring.")
        try:
            result = await asyncio.to_thread(
                generate_seo_content,
                payload.topic,
                payload.platform,
                payload.language,
                settings.gemini_api_key,
                settings.gemini_model,
            )
            await database.save_ai_analysis(
                telegram_id, "seo_generation", payload.platform,
                payload.language, result,
            )
            return {"result": result}
        except HTTPException:
            raise
        except Exception as exc:
            logger.exception("Mini App SEO generation failed")
            raise HTTPException(status_code=502, detail="SEO yaratishda xatolik yuz berdi.") from exc

    @app.post("/api/content/generate")
    async def content_generate(
        payload: ContentRequest,
        authorization: str | None = Header(default=None),
    ):
        user = await authenticated_user(authorization)
        telegram_id = int(user["id"])
        if not settings.gemini_api_key:
            raise HTTPException(status_code=503, detail="Gemini API hozircha sozlanmagan.")
        if payload.platform not in {"instagram", "youtube", "tiktok"}:
            raise HTTPException(status_code=422, detail="Platforma noto'g'ri tanlangan.")
        if payload.language not in {"uz", "en", "ru"}:
            raise HTTPException(status_code=422, detail="Natija tili noto'g'ri tanlangan.")
        try:
            caption, hashtags = await asyncio.to_thread(
                generate_caption_and_hashtags,
                payload.topic,
                payload.platform,
                payload.language,
                settings.gemini_api_key,
                settings.gemini_model,
            )
            result = f"{caption}\n\n{hashtags}"
            try:
                await database.save_ai_analysis(
                    telegram_id, "hashtag_description", payload.platform,
                    payload.language, result,
                )
            except Exception:
                logger.exception("Could not save Mini App hashtag/description history")
            return {"caption": caption, "hashtags": hashtags}
        except HTTPException:
            raise
        except Exception as exc:
            logger.exception("Mini App hashtag/description generation failed")
            raise HTTPException(status_code=502, detail="Hashtag va description yaratishda xatolik yuz berdi.") from exc


    @app.post("/api/content/generate-from-video")
    async def content_generate_from_video(
        video: UploadFile = File(...),
        platforms: str = Form(...),
        language: str = Form(default="uz"),
        authorization: str | None = Header(default=None),
    ):
        user = await authenticated_user(authorization)
        telegram_id = int(user["id"])
        if not settings.gemini_api_key:
            raise HTTPException(status_code=503, detail="Gemini API hozircha sozlanmagan.")
        try:
            selected_platforms = json.loads(platforms)
        except (TypeError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=422, detail="Platformalar ro‘yxati noto‘g‘ri.") from exc
        supported_platforms = {"youtube", "instagram", "tiktok", "facebook", "pinterest"}
        if (
            not isinstance(selected_platforms, list)
            or not selected_platforms
            or len(selected_platforms) > len(supported_platforms)
            or any(not isinstance(item, str) or item not in supported_platforms for item in selected_platforms)
        ):
            raise HTTPException(status_code=422, detail="Kamida bitta to‘g‘ri platformani tanlang.")
        selected_platforms = list(dict.fromkeys(selected_platforms))
        if language not in {"uz", "en", "ru"}:
            raise HTTPException(status_code=422, detail="Natija tili noto‘g‘ri tanlangan.")

        mime_type = video.content_type or "application/octet-stream"
        suffix = Path(video.filename or "upload.mp4").suffix.lower()
        allowed_types = {
            ".mp4": "video/mp4",
            ".mov": "video/quicktime",
            ".webm": "video/webm",
        }
        if suffix not in allowed_types or mime_type not in {
            allowed_types[suffix], "application/octet-stream"
        }:
            raise HTTPException(status_code=415, detail="Faqat MP4, MOV yoki WEBM video yuboring.")

        use_bonus = await require_ai_quota(telegram_id)
        temp_path = None
        try:
            total = 0
            with tempfile.NamedTemporaryFile(
                prefix="contentmaker_generator_", suffix=suffix, delete=False
            ) as temp:
                temp_path = temp.name
                while chunk := await video.read(1024 * 1024):
                    total += len(chunk)
                    if total > MAX_VIDEO_BYTES:
                        raise HTTPException(status_code=413, detail="Video 20 MB dan katta bo‘lmasligi kerak.")
                    temp.write(chunk)
            if total == 0:
                raise HTTPException(status_code=400, detail="Video fayli bo‘sh.")

            analysis = await asyncio.to_thread(
                analyze_video,
                temp_path,
                allowed_types[suffix],
                language,
                settings.gemini_api_key,
                settings.gemini_model,
                settings.gemini_fallback_model,
            )
            results = await asyncio.to_thread(
                generate_video_platform_content,
                analysis,
                selected_platforms,
                language,
                settings.gemini_api_key,
                settings.gemini_model,
            )
            # One completed generator run consumes exactly one existing AI quota unit.
            await record_ai_use(telegram_id, use_bonus)
            try:
                await database.save_ai_analysis(
                    telegram_id,
                    "video_analysis",
                    "multi_platform",
                    language,
                    json.dumps({"analysis": analysis, "results": results}, ensure_ascii=False),
                )
            except Exception:
                logger.exception("Could not save AI Content Generator history")
            return {"analysis": analysis, "results": results}
        except HTTPException:
            raise
        except Exception as exc:
            logger.exception("AI Content Generator failed")
            raise HTTPException(status_code=502, detail="Videodan kontent yaratishda xatolik yuz berdi. Qayta urinib ko‘ring.") from exc
        finally:
            await video.close()
            if temp_path:
                try:
                    os.unlink(temp_path)
                except FileNotFoundError:
                    pass

    @app.post("/api/advisor/start")
    async def advisor_start(authorization: str | None = Header(default=None)):
        user = await authenticated_user(authorization)
        telegram_id = int(user["id"])
        if not await can_use_advisor(telegram_id):
            raise HTTPException(status_code=403, detail="AI bilan suhbat faqat faol Creator yoki Ultimate obunachilari uchun mavjud.")
        quota = await database.advisor_quota_action(telegram_id, "start")
        remaining = max(0, int(quota.get("remaining_seconds", 0)))
        if remaining <= 0 or not quota.get("is_active"):
            raise HTTPException(status_code=429, detail="Bugungi 15 daqiqalik AI suhbat limitingiz tugadi. Ertaga qayta urinib ko‘ring.")
        if not quota.get("was_active"):
            ADVISOR_SESSIONS[telegram_id] = {"history": []}
        else:
            ADVISOR_SESSIONS.setdefault(telegram_id, {"history": []})
        expires_at = quota.get("expires_at")
        return {
            "expires_at": int(expires_at) if expires_at else None,
            "duration_seconds": remaining,
            "remaining_seconds": remaining,
            "used_seconds": int(quota.get("used_seconds", 0)),
            "is_active": True,
        }

    @app.post("/api/advisor/stop")
    async def advisor_stop(authorization: str | None = Header(default=None)):
        user = await authenticated_user(authorization)
        telegram_id = int(user["id"])
        quota = await database.advisor_quota_action(telegram_id, "stop")
        ADVISOR_SESSIONS.pop(telegram_id, None)
        return {
            "ok": True,
            "remaining_seconds": max(0, int(quota.get("remaining_seconds", 0))),
            "used_seconds": int(quota.get("used_seconds", 0)),
        }

    @app.post("/api/advisor/chat")
    async def advisor_chat(
        payload: AdvisorRequest,
        authorization: str | None = Header(default=None),
    ):
        user = await authenticated_user(authorization)
        telegram_id = int(user["id"])
        if not settings.gemini_api_key:
            raise HTTPException(status_code=503, detail="Gemini API hozircha sozlanmagan.")
        if not await can_use_advisor(telegram_id):
            raise HTTPException(status_code=403, detail="AI maslahatchi uchun Creator yoki Ultimate obunasi kerak.")
        quota = await database.advisor_quota_action(telegram_id, "status")
        if not quota.get("is_active") or int(quota.get("remaining_seconds", 0)) <= 0:
            ADVISOR_SESSIONS.pop(telegram_id, None)
            raise HTTPException(status_code=410, detail="Bugungi 15 daqiqalik AI suhbat limitingiz tugadi. Ertaga qayta urinib ko‘ring.")
        session = ADVISOR_SESSIONS.setdefault(telegram_id, {"history": []})
        history = list(session.get("history", []))
        language_code = user.get("language_code")
        language = language_code if language_code in {"uz", "en", "ru"} else "uz"
        transcript = "\n".join(
            f"{'Foydalanuvchi' if item['role'] == 'user' else 'ContentMaker AI'}: {item['text']}"
            for item in history[-10:]
        )
        prompt = (
            advisor_system_prompt(language)
            + "\n\nOldingi suhbat:\n" + transcript
            + "\n\nYangi savol: " + payload.message.strip()
        )
        def generate_reply():
            client = genai.Client(api_key=settings.gemini_api_key)
            try:
                response = client.models.generate_content(
                    model=settings.gemini_model, contents=prompt
                )
                return (response.text or "").strip()
            finally:
                client.close()
        try:
            reply = await asyncio.to_thread(generate_reply)
            quota_after = await database.advisor_quota_action(telegram_id, "status")
            if not quota_after.get("is_active") or int(quota_after.get("remaining_seconds", 0)) <= 0:
                ADVISOR_SESSIONS.pop(telegram_id, None)
                raise HTTPException(status_code=410, detail="Bugungi 15 daqiqalik AI suhbat limitingiz tugadi. Ertaga qayta urinib ko‘ring.")
            if not reply:
                raise RuntimeError("Gemini returned an empty response")
            history.extend([
                {"role": "user", "text": payload.message.strip()},
                {"role": "assistant", "text": reply[:4000]},
            ])
            session["history"] = history[-12:]
            return {"reply": reply[:4000]}
        except HTTPException:
            raise
        except Exception as exc:
            logger.exception("Mini App advisor request failed")
            raise HTTPException(status_code=502, detail="ContentMaker AI javob tayyorlay olmadi.") from exc

    return app
