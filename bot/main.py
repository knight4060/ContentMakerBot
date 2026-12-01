from __future__ import annotations

import asyncio
import html
import re
import logging
import os
import tempfile
import uuid
import time
from pathlib import Path

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from google import genai
from google.genai import types

from aiogram.types import BufferedInputFile, BotCommand, CallbackQuery, CopyTextButton, InlineKeyboardButton, InlineKeyboardMarkup, LabeledPrice, MenuButtonWebApp, Message, PreCheckoutQuery, ReplyKeyboardMarkup, WebAppInfo
from aiogram.exceptions import TelegramBadRequest

from bot.ai_video import analyze_video
from bot.ai_content import generate_caption_and_hashtags
from bot.ai_seo import generate_seo_content
from bot.tts import synthesize_speech
from bot.video_downloader import download_video, cleanup_download
from bot.config import settings
from bot.database import Database
from bot.keyboards import LANGUAGE_KEYBOARD, MENU_LABELS, main_menu

router = Router()
db: Database | None = None
logger = logging.getLogger(__name__)
REPORT_AUDIO_CACHE: dict[str, dict[str, object]] = {}

# Track the latest bot panel so navigation replaces it with a fresh message.
CHAT_PANEL_IDS: dict[int, int] = {}


async def delete_message_safely(bot: Bot, chat_id: int, message_id: int) -> None:
    try:
        await bot.delete_message(chat_id=chat_id, message_id=message_id)
    except TelegramBadRequest as exc:
        # The message may already be deleted or too old to remove.
        logger.debug("Could not delete previous panel %s: %s", message_id, exc)


async def show_chat_panel(message: Message, user_id: int, text: str, reply_markup=None) -> Message:
    previous_id = CHAT_PANEL_IDS.get(user_id)
    if previous_id:
        await delete_message_safely(message.bot, message.chat.id, previous_id)
    sent = await message.answer(text, reply_markup=reply_markup)
    CHAT_PANEL_IDS[user_id] = sent.message_id
    return sent


async def edit_or_send(message: Message, text: str, reply_markup=None) -> Message:
    # Replace the old bot message instead of editing it.
    await delete_message_safely(message.bot, message.chat.id, message.message_id)
    sent = await message.answer(text, reply_markup=reply_markup)
    CHAT_PANEL_IDS[message.chat.id] = sent.message_id
    return sent



def format_report_for_telegram(report: str) -> str:
    """Safely render Gemini's **bold** Markdown as Telegram HTML."""
    escaped = html.escape(report)
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped, flags=re.DOTALL)



def studio_launch_keyboard(*rows: list[InlineKeyboardButton]) -> InlineKeyboardMarkup:
    """Attach the Mini App launch button directly below the current bot message."""
    return InlineKeyboardMarkup(inline_keyboard=[*rows, [
        InlineKeyboardButton(text="🚀 ContentMaker Studio", web_app=WebAppInfo(url=settings.miniapp_url))
    ]])


def audio_button(token: str, language: str) -> InlineKeyboardMarkup:
    labels = {
        "uz": "🎧 Audio eshitish",
        "en": "🎧 Listen to audio",
        "ru": "🎧 Прослушать аудио",
    }
    return studio_launch_keyboard([
        InlineKeyboardButton(text=labels.get(language, labels["uz"]), callback_data=f"tts:{token}")
    ])

class AdvisorStates(StatesGroup):
    active = State()


class AnalysisStates(StatesGroup):
    waiting_for_video = State()


class HashtagStates(StatesGroup):
    waiting_for_topic = State()


class SeoStates(StatesGroup):
    waiting_for_topic = State()


class DownloaderStates(StatesGroup):
    waiting_for_url = State()


class AdminGrantStates(StatesGroup):
    waiting_for_user_id = State()


class AdminRemoveSubscriptionStates(StatesGroup):
    waiting_for_user_id = State()


class AdminSponsorStates(StatesGroup):
    waiting_for_channel = State()


TEXTS = {
    "uz": {
        "choose": "🎄 Content Maker’ning qishki mavsumiga xush kelibsiz!\n🌐 Tilni tanlang:",
        "welcome": "🎄 Xush kelibsiz! Yangi yil kontentini birga tayyorlaymiz.\n✨ Kerakli bo‘limni tanlang.",
        "saved": "❄️ Til saqlandi!\n🎄 Content Maker’ga xush kelibsiz. Yangi yil kontentingizni yaratishni boshlang!",
        "video": "📥 Video havolasini yuboring. Keyin 1080p yoki eng yuqori sifatni tanlaysiz.\n/cancel — bekor qilish",
        "analysis": "🎬 Videoni yuboring — AI uni tahlil qiladi.\n\n📁 Formatlar: MP4, MOV, WEBM\n📦 Hajmi: 20 MB gacha\n\n❌ Bekor qilish: /cancel",
        "analysis_missing_key": "⚠️ AI tahlil hozircha sozlanmagan. Administrator tizim sozlamalarini tekshirishi kerak.",
        "analysis_processing": "❄️ Video qabul qilindi. Tahlil qilinmoqda...",
        "analysis_done": "🎄 Tahlil tayyor! Marhamat:",
        "analysis_failed": "❌ Videoni tahlil qilishda xatolik yuz berdi. Birozdan so‘ng yoki boshqa video bilan qayta urinib ko‘ring.",
        "analysis_format": "📁 Iltimos, MP4, MOV yoki WEBM formatidagi video yuboring.",
        "analysis_size": "📦 Video 20 MB dan katta. Iltimos, kichikroq video yuboring.",
        "analysis_cancel": "🚫 Video tahlili bekor qilindi.",
        "hashtags": "❄️ Hashtag + Description generatori keyingi bosqichda ulanadi.\n🎁 Yangi yil postingiz uchun mos teglar tayyorlash rejalashtirilgan.",
        "seo": "✨ SEO vositalari keyingi bosqichda ulanadi.\n🎄 Kontentingizni bayram mavsumiga mos optimallashtirish rejalashtirilgan.",
        "settings": "⚙️ Sozlamalar\n🌐 Tilni o‘zgartirish: /language\n❄️ Qishki mavsum interfeysi yoqilgan.",
        "help": "❓ Yordam\n/start — botni boshlash\n/language — tilni tanlash\n/cancel — joriy tahlilni bekor qilish\n\n🎬 AI tahlil uchun menyudan «AI video tahlili»ni bosing.",
        "unknown": "❄️ Menyudan kerakli bo‘limni tanlang.",
        "error": "⚠️ Xatolik yuz berdi. Birozdan so‘ng qayta urinib ko‘ring.",
    },
    "en": {
        "choose": "🎄 Welcome to Content Maker’s winter season!\n🌐 Choose your language:",
        "welcome": "🎄 Welcome! Let’s create your New Year content together.\n✨ Choose a section.",
        "saved": "❄️ Language saved!\n🎄 Welcome to Content Maker. Let’s create festive content!",
        "video": "📥 Send a video link. Then choose 1080p or the highest available quality.\n/cancel — cancel",
        "analysis": "🎬 Send a video for AI analysis.\n\n📁 Formats: MP4, MOV, WEBM\n📦 Size: up to 20 MB\n\n❌ Cancel: /cancel",
        "analysis_missing_key": "⚠️ AI analysis is not available yet. Please contact the administrator.",
        "analysis_processing": "❄️ Video received. Analyzing...",
        "analysis_done": "🎄 Your analysis is ready!",
        "analysis_failed": "❌ The video could not be analyzed. Please try again shortly or send another video.",
        "analysis_format": "📁 Please send a video in MP4, MOV or WEBM format.",
        "analysis_size": "📦 The video is larger than 20 MB. Please send a smaller video.",
        "analysis_cancel": "🚫 Video analysis cancelled.",
        "hashtags": "🏷️ The Hashtag + Description generator will be connected in the next step.",
        "seo": "🔎 SEO tools will be connected in the next step.",
        "settings": "⚙️ Send /language to change your language.",
        "help": "❓ Help\n/start — start the bot\n/language — choose a language\n/cancel — cancel current analysis",
        "unknown": "👇 Please choose a section from the menu.",
        "error": "⚠️ Something went wrong. Please try again shortly.",
    },
    "ru": {
        "choose": "🎄 Добро пожаловать в зимний сезон Content Maker!\n🌐 Выберите язык:",
        "welcome": "🎄 Добро пожаловать! Создадим ваш новогодний контент вместе.\n✨ Выберите раздел.",
        "saved": "❄️ Язык сохранён!\n🎄 Добро пожаловать в Content Maker. Начнём создавать праздничный контент!",
        "video": "📥 Отправьте ссылку на видео. Затем выберите 1080p или максимальное качество.\n/cancel — отмена",
        "analysis": "🎬 Отправьте видео для AI-анализа.\n\n📁 Форматы: MP4, MOV, WEBM\n📦 Размер: до 20 МБ\n\n❌ Отмена: /cancel",
        "analysis_missing_key": "⚠️ AI-анализ пока недоступен. Обратитесь к администратору.",
        "analysis_processing": "❄️ Видео получено. Идёт анализ...",
        "analysis_done": "🎄 Ваш анализ готов!",
        "analysis_failed": "❌ Не удалось проанализировать видео. Попробуйте позже или отправьте другое видео.",
        "analysis_format": "📁 Отправьте видео в формате MP4, MOV или WEBM.",
        "analysis_size": "📦 Видео больше 20 МБ. Отправьте файл меньшего размера.",
        "analysis_cancel": "🚫 Анализ видео отменён.",
        "hashtags": "🏷️ Генератор хэштегов и описаний будет подключён на следующем этапе.",
        "seo": "🔎 SEO-инструменты будут подключены на следующем этапе.",
        "settings": "⚙️ Отправьте /language, чтобы изменить язык.",
        "help": "❓ Помощь\n/start — запуск бота\n/language — выбор языка\n/cancel — отмена анализа",
        "unknown": "👇 Выберите раздел из меню.",
        "error": "⚠️ Произошла ошибка. Попробуйте позже.",
    },
}



CONTENT_FLOW_TEXT = {
    "uz": {
        "choose_platform": "📱 Qaysi platforma uchun tayyorlaymiz?",
        "choose_language": "🌐 Natija qaysi tilda bo‘lsin?",
        "send_topic": "✍️ Video mavzusini yoki qisqacha mazmunini yuboring.",
        "working": "⏳ Caption va hashtaglar tayyorlanmoqda...",
        "failed": "❌ Kontent yaratilmadi. Qayta urinib ko‘ring.",
        "result": "📝 Caption\n{caption}\n\n#️⃣ Hashtaglar\n{hashtags}",
        "copy_caption": "📋 Caption nusxalash",
        "copy_tags": "📋 Hashtaglarni nusxalash",
        "again": "🔄 Qayta yaratish",
    },
    "en": {
        "choose_platform": "📱 Which platform is this for?",
        "choose_language": "🌐 Choose the output language:",
        "send_topic": "✍️ Send the video topic or a short summary.",
        "working": "⏳ Creating your caption and hashtags...",
        "failed": "❌ Could not generate the content. Please try again.",
        "result": "📝 Caption\n{caption}\n\n#️⃣ Hashtags\n{hashtags}",
        "copy_caption": "📋 Copy caption",
        "copy_tags": "📋 Copy hashtags",
        "again": "🔄 Regenerate",
    },
    "ru": {
        "choose_platform": "📱 Для какой платформы подготовить текст?",
        "choose_language": "🌐 Выберите язык результата:",
        "send_topic": "✍️ Отправьте тему видео или краткое описание.",
        "working": "⏳ Создаю описание и хэштеги...",
        "failed": "❌ Не удалось создать текст. Попробуйте ещё раз.",
        "result": "📝 Описание\n{caption}\n\n#️⃣ Хэштеги\n{hashtags}",
        "copy_caption": "📋 Копировать описание",
        "copy_tags": "📋 Копировать хэштеги",
        "again": "🔄 Создать ещё раз",
    },
}


def miniapp_launch_row() -> list[InlineKeyboardButton]:
    return [InlineKeyboardButton(
        text="🚀 ContentMaker Studio",
        web_app=WebAppInfo(url=settings.miniapp_url),
    )]


def content_platform_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Instagram Reels", callback_data="content_platform:instagram")],
        [InlineKeyboardButton(text="YouTube Shorts", callback_data="content_platform:youtube")],
        [InlineKeyboardButton(text="TikTok", callback_data="content_platform:tiktok")],
        miniapp_launch_row(),
    ])


def content_language_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🇺🇿 O‘zbekcha", callback_data="content_language:uz"),
            InlineKeyboardButton(text="🇬🇧 English", callback_data="content_language:en"),
            InlineKeyboardButton(text="🇷🇺 Русский", callback_data="content_language:ru"),
        ],
        miniapp_launch_row(),
    ])


def content_result_keyboard(caption: str, hashtags: str, language: str) -> InlineKeyboardMarkup:
    labels = CONTENT_FLOW_TEXT[language]
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text=labels["copy_caption"], copy_text=CopyTextButton(text=caption)),
            InlineKeyboardButton(text=labels["copy_tags"], copy_text=CopyTextButton(text=hashtags)),
        ],
        [InlineKeyboardButton(text=labels["again"], callback_data="content_regen")],
        miniapp_launch_row(),
    ])


async def generate_and_send_content(message: Message, state: FSMContext, language: str) -> None:
    data = await state.get_data()
    topic = str(data.get("content_topic", "")).strip()
    platform = str(data.get("content_platform", ""))
    output_language = str(data.get("content_language", language))
    if not settings.gemini_api_key:
        await message.answer(CONTENT_FLOW_TEXT[language]["failed"])
        return
    if message.from_user and db is not None:
        allowed, quota_reason, quota_bonus = await can_use_ai(message.from_user.id)
        if not allowed:
            await message.answer(quota_reason, reply_markup=studio_launch_keyboard())
            return
    else:
        quota_bonus = False
    status = await message.answer(CONTENT_FLOW_TEXT[language]["working"])
    try:
        caption, hashtags = await asyncio.to_thread(
            generate_caption_and_hashtags,
            topic,
            platform,
            output_language,
            settings.gemini_api_key,
            settings.gemini_model,
        )
        if message.from_user and db is not None:
            await record_ai_use(message.from_user.id, quota_bonus)
            try:
                await db.save_ai_analysis(message.from_user.id, "hashtag_description", platform, output_language, f"{caption}\n\n{hashtags}")
            except Exception:
                logger.exception("Could not save generated content history")
        await state.update_data(content_caption=caption, content_hashtags=hashtags)
        await edit_or_send(status, 
            CONTENT_FLOW_TEXT[language]["result"].format(caption=html.escape(caption), hashtags=html.escape(hashtags)),
            parse_mode="HTML",
            reply_markup=content_result_keyboard(caption, hashtags, language),
        )
        await state.set_state(None)
    except Exception:
        logger.exception("Content generation failed")
        await edit_or_send(status, CONTENT_FLOW_TEXT[language]["failed"])


@router.callback_query(F.data.startswith("content_platform:"))
async def choose_content_platform(callback: CallbackQuery, state: FSMContext) -> None:
    platform = (callback.data or "").split(":", 1)[-1]
    if platform not in {"instagram", "youtube", "tiktok"}:
        await callback.answer("Invalid platform", show_alert=True)
        return
    await state.update_data(content_platform=platform)
    await state.set_state(HashtagStates.waiting_for_topic)
    language = await get_language(callback.from_user.id)
    await callback.message.answer(CONTENT_FLOW_TEXT[language]["choose_language"], reply_markup=content_language_keyboard())
    await callback.answer()


@router.callback_query(F.data.startswith("content_language:"))
async def choose_content_language(callback: CallbackQuery, state: FSMContext) -> None:
    language = (callback.data or "").split(":", 1)[-1]
    if language not in {"uz", "en", "ru"}:
        await callback.answer("Invalid language", show_alert=True)
        return
    await state.update_data(content_language=language)
    user_language = await get_language(callback.from_user.id)
    await callback.message.answer(CONTENT_FLOW_TEXT[user_language]["send_topic"])
    await callback.answer()


@router.message(HashtagStates.waiting_for_topic, F.text)
async def receive_content_topic(message: Message, state: FSMContext) -> None:
    language = await get_language(message.from_user.id) if message.from_user else "uz"
    topic = (message.text or "").strip()
    if not topic or len(topic) > 2000:
        await message.answer("Matn 1–2000 belgi oralig‘ida bo‘lsin." if language == "uz" else "Please send 1–2000 characters.")
        return
    await state.update_data(content_topic=topic)
    await generate_and_send_content(message, state, language)


@router.callback_query(F.data == "content_regen")
async def regenerate_content(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    if not data.get("content_topic"):
        await callback.answer("Session expired. Send the topic again.", show_alert=True)
        return
    await callback.answer()
    if callback.message:
        language = await get_language(callback.from_user.id)
        await generate_and_send_content(callback.message, state, language)




SEO_FLOW_TEXT = {
    "uz": {"platform": "🔎 SEO qaysi platforma uchun?", "language": "🌐 Natija tilini tanlang:", "topic": "✍️ Video mavzusini yuboring.", "working": "⏳ SEO tayyorlanmoqda...", "failed": "❌ SEO yaratilmadi. Qayta urinib ko‘ring.", "again": "🔄 Qayta yaratish"},
    "en": {"platform": "🔎 Which platform do you need SEO for?", "language": "🌐 Choose the output language:", "topic": "✍️ Send the video topic.", "working": "⏳ Creating SEO content...", "failed": "❌ SEO generation failed. Please try again.", "again": "🔄 Regenerate"},
    "ru": {"platform": "🔎 Для какой платформы подготовить SEO?", "language": "🌐 Выберите язык результата:", "topic": "✍️ Отправьте тему видео.", "working": "⏳ Создаю SEO...", "failed": "❌ Не удалось создать SEO. Попробуйте ещё раз.", "again": "🔄 Создать ещё раз"},
}


def seo_platform_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Instagram", callback_data="seo_platform:instagram")],
        [InlineKeyboardButton(text="YouTube", callback_data="seo_platform:youtube")],
        [InlineKeyboardButton(text="TikTok", callback_data="seo_platform:tiktok")],
        [InlineKeyboardButton(text="Pinterest", callback_data="seo_platform:pinterest")],
        miniapp_launch_row(),
    ])


def seo_language_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🇺🇿 O‘zbekcha", callback_data="seo_language:uz"),
        InlineKeyboardButton(text="🇬🇧 English", callback_data="seo_language:en"),
        InlineKeyboardButton(text="🇷🇺 Русский", callback_data="seo_language:ru"),
    ], miniapp_launch_row()])


async def generate_and_send_seo(message: Message, state: FSMContext, language: str) -> None:
    data = await state.get_data()
    topic = str(data.get("seo_topic", "")).strip()
    platform = str(data.get("seo_platform", ""))
    output_language = str(data.get("seo_language", language))
    if not settings.gemini_api_key:
        await message.answer(SEO_FLOW_TEXT[language]["failed"], reply_markup=studio_launch_keyboard())
        return
    if message.from_user and db is not None:
        allowed, quota_reason, quota_bonus = await can_use_ai(message.from_user.id)
        if not allowed:
            await message.answer(quota_reason)
            return
    else:
        quota_bonus = False
    status = await message.answer(SEO_FLOW_TEXT[language]["working"])
    try:
        result = await asyncio.to_thread(
            generate_seo_content, topic, platform, output_language,
            settings.gemini_api_key, settings.gemini_model,
        )
        if message.from_user and db is not None:
            await record_ai_use(message.from_user.id, quota_bonus)
            try:
                await db.save_ai_analysis(message.from_user.id, "seo", platform, output_language, result)
            except Exception:
                logger.exception("Could not save SEO history")
        await state.update_data(seo_result=result)
        keyboard = studio_launch_keyboard([
            InlineKeyboardButton(text=SEO_FLOW_TEXT[language]["again"], callback_data="seo_regen")
        ])
        await edit_or_send(status, html.escape(result), parse_mode="HTML", reply_markup=keyboard)
        await state.set_state(None)
    except Exception:
        logger.exception("SEO generation failed")
        await edit_or_send(status, SEO_FLOW_TEXT[language]["failed"], reply_markup=studio_launch_keyboard())


@router.callback_query(F.data.startswith("seo_platform:"))
async def choose_seo_platform(callback: CallbackQuery, state: FSMContext) -> None:
    platform = (callback.data or "").split(":", 1)[-1]
    if platform not in {"instagram", "youtube", "tiktok", "pinterest"}:
        await callback.answer("Invalid platform", show_alert=True)
        return
    await state.update_data(seo_platform=platform)
    await state.set_state(SeoStates.waiting_for_topic)
    language = await get_language(callback.from_user.id)
    await callback.message.answer(SEO_FLOW_TEXT[language]["language"], reply_markup=seo_language_keyboard())
    await callback.answer()


@router.callback_query(F.data.startswith("seo_language:"))
async def choose_seo_language(callback: CallbackQuery, state: FSMContext) -> None:
    language = (callback.data or "").split(":", 1)[-1]
    if language not in {"uz", "en", "ru"}:
        await callback.answer("Invalid language", show_alert=True)
        return
    await state.update_data(seo_language=language)
    user_language = await get_language(callback.from_user.id)
    await callback.message.answer(SEO_FLOW_TEXT[user_language]["topic"], reply_markup=studio_launch_keyboard())
    await callback.answer()


@router.message(SeoStates.waiting_for_topic, F.text)
async def receive_seo_topic(message: Message, state: FSMContext) -> None:
    language = await get_language(message.from_user.id) if message.from_user else "uz"
    topic = (message.text or "").strip()
    if not topic or len(topic) > 2000:
        await message.answer("Matn 1–2000 belgi oralig‘ida bo‘lsin." if language == "uz" else "Please send 1–2000 characters.")
        return
    await state.update_data(seo_topic=topic)
    await generate_and_send_seo(message, state, language)


@router.callback_query(F.data == "seo_regen")
async def regenerate_seo(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    if not data.get("seo_topic"):
        await callback.answer("Session expired. Send the topic again.", show_alert=True)
        return
    await callback.answer()
    if callback.message:
        language = await get_language(callback.from_user.id)
        await generate_and_send_seo(callback.message, state, language)


async def get_language(user_id: int) -> str:
    if db is None:
        return "uz"
    try:
        return await db.get_language(user_id)
    except Exception:
        logger.exception("Could not read user language")
        return "uz"


async def check_sponsor_membership(user_id: int, bot: Bot, sponsors: list[dict]) -> bool:
    for sponsor in sponsors:
        try:
            member = await bot.get_chat_member(int(sponsor["chat_id"]), user_id)
            status = getattr(member, "status", "")
            if status in {"left", "kicked"}:
                return False
            if status == "restricted" and not bool(getattr(member, "is_member", False)):
                return False
        except Exception:
            logger.exception("Sponsor membership check failed for channel %s", sponsor.get("chat_id"))
            return False
    return True


def sponsor_join_keyboard(sponsors: list[dict]) -> InlineKeyboardMarkup:
    rows = []
    for sponsor in sponsors:
        username = str(sponsor.get("username") or "").lstrip("@")
        if username:
            rows.append([InlineKeyboardButton(
                text=f"📢 {sponsor['title']}", url=f"https://t.me/{username}"
            )])
    rows.append([InlineKeyboardButton(text="✅ Obunani tekshirish", callback_data="sponsor:check")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def send_sponsor_join_prompt(message: Message, sponsors: list[dict]) -> None:
    await message.answer(
        "🎁 3 kunlik bepul Creator obunasini olish uchun quyidagi homiy kanallarga obuna bo‘ling. "
        "Barchasiga obuna bo‘lgach, «Obunani tekshirish» tugmasini bosing.",
        reply_markup=sponsor_join_keyboard(sponsors),
    )


@router.callback_query(F.data == "sponsor:check")
async def check_sponsor_join_callback(callback: CallbackQuery, bot: Bot) -> None:
    if db is None:
        await callback.answer("Xizmat vaqtincha mavjud emas.", show_alert=True)
        return
    sponsors = await db.get_sponsor_channels()
    if not sponsors:
        await db.start_trial_if_new(callback.from_user.id)
        await callback.answer("Tekshiruv talab qilinmaydi.")
        if callback.message:
            await callback.message.answer(TEXTS["uz"]["choose"], reply_markup=LANGUAGE_KEYBOARD)
        return
    if not await check_sponsor_membership(callback.from_user.id, bot, sponsors):
        await callback.answer("Hali barcha homiy kanallarga obuna bo‘lmagansiz.", show_alert=True)
        return
    await db.start_trial_if_new(callback.from_user.id)
    await callback.answer("Obuna tasdiqlandi!")
    if callback.message:
        await callback.message.answer(
            "🎉 Rahmat! 3 kunlik Creator sinov muddati faollashtirildi.\n\n" + TEXTS["uz"]["choose"],
            reply_markup=LANGUAGE_KEYBOARD,
        )


@router.message(CommandStart())
async def start(message: Message, state: FSMContext) -> None:
    await state.clear()
    if db is None or message.from_user is None:
        return
    user = message.from_user
    await db.upsert_user(user.id, user.username, user.first_name)
    args = (message.text or "").split(maxsplit=1)
    if len(args) == 2 and args[1].startswith("ref_") and args[1][4:].isdigit():
        await db.add_referral(int(args[1][4:]), user.id)
    if await db.is_blocked(user.id):
        await message.answer("⛔ Botdan foydalanish cheklangan.")
        return
    sponsors = await db.get_sponsor_channels()
    if sponsors:
        joined = await check_sponsor_membership(user.id, message.bot, sponsors)
        if not joined:
            await send_sponsor_join_prompt(message, sponsors)
            return
    await db.start_trial_if_new(user.id)
    await show_chat_panel(message, user.id, TEXTS["uz"]["choose"], reply_markup=LANGUAGE_KEYBOARD)


@router.message(Command("language"))
async def choose_language(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(TEXTS["uz"]["choose"], reply_markup=LANGUAGE_KEYBOARD)


@router.message(Command("cancel"))
async def cancel_analysis(message: Message, state: FSMContext) -> None:
    await state.clear()
    language = await get_language(message.from_user.id) if message.from_user else "uz"
    await message.answer(TEXTS[language]["analysis_cancel"], reply_markup=main_menu(language))


@router.callback_query(F.data.startswith("lang:"))
async def save_language(callback: CallbackQuery, state: FSMContext) -> None:
    if db is None:
        await callback.answer("Database is not ready", show_alert=True)
        return
    language = (callback.data or "").split(":", 1)[-1]
    if language not in {"uz", "en", "ru"}:
        await callback.answer("Invalid language", show_alert=True)
        return
    user = callback.from_user
    await db.upsert_user(user.id, user.username, user.first_name, language)
    await db.set_language(user.id, language)
    await state.clear()
    if callback.message:
        await edit_or_send(callback.message, TEXTS[language]["saved"], reply_markup=main_menu(language))
    await callback.answer()


@router.message(DownloaderStates.waiting_for_url, F.text)
async def receive_download_url(message: Message, state: FSMContext) -> None:
    language = await get_language(message.from_user.id) if message.from_user else "uz"
    url = (message.text or "").strip()
    if len(url) > 2048:
        await message.answer("Havola juda uzun." if language == "uz" else "The URL is too long.")
        return
    await state.update_data(download_url=url)
    title = "🎞 Sifatni tanlang:" if language == "uz" else "🎞 Choose quality:" if language == "en" else "🎞 Выберите качество:"
    best_label = "🏆 Eng yuqori sifat" if language == "uz" else "🏆 Best available" if language == "en" else "🏆 Максимальное качество"
    await message.answer(title, reply_markup=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="1080p", callback_data="download_quality:1080")],
        [InlineKeyboardButton(text=best_label, callback_data="download_quality:best")],
    ]))


@router.callback_query(F.data.startswith("download_quality:"))
async def process_video_download(callback: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    quality = (callback.data or "").split(":", 1)[-1]
    if quality not in {"1080", "best"}:
        await callback.answer("Invalid quality", show_alert=True)
        return
    data = await state.get_data()
    url = str(data.get("download_url", ""))
    if not url:
        await callback.answer("Havola sessiyasi tugagan. Qayta yuboring.", show_alert=True)
        return
    await callback.answer("Yuklash boshlandi...")
    language = await get_language(callback.from_user.id)
    status = await callback.message.answer("⏳ Video yuklanmoqda..." if language == "uz" else "⏳ Downloading video..." if language == "en" else "⏳ Загружаю видео...")
    file_path = None
    try:
        file_path = await asyncio.to_thread(download_video, url, quality)
        from aiogram.types import FSInputFile
        await bot.send_video(chat_id=callback.from_user.id, video=FSInputFile(file_path), supports_streaming=True, caption="📥 Content Maker orqali yuklandi")
        await status.delete()
    except ValueError as exc:
        await edit_or_send(status, f"⚠️ {html.escape(str(exc))}", parse_mode="HTML")
    except Exception:
        logger.exception("Video link download failed")
        await edit_or_send(status, "❌ Video yuklanmadi. Havola ochiq ekanini tekshiring yoki boshqa havola yuboring." if language == "uz" else "❌ Download failed. Check that the link is public, or try another link." if language == "en" else "❌ Не удалось скачать видео. Проверьте публичный доступ к ссылке.")
    finally:
        if file_path:
            await asyncio.to_thread(cleanup_download, file_path)
        await state.clear()


@router.message(DownloaderStates.waiting_for_url)
async def reject_invalid_download_input(message: Message) -> None:
    language = await get_language(message.from_user.id) if message.from_user else "uz"
    await message.answer("Iltimos, video havolasini matn ko‘rinishida yuboring." if language == "uz" else "Please send a video URL as text.")


@router.message(AnalysisStates.waiting_for_video, F.video | F.document)
async def receive_analysis_video(message: Message, state: FSMContext, bot: Bot) -> None:
    language = await get_language(message.from_user.id) if message.from_user else "uz"
    video = message.video
    if video:
        file_id = video.file_id
        file_size = video.file_size or 0
        mime_type = video.mime_type or "video/mp4"
        suffix = Path(video.file_name or "upload.mp4").suffix or ".mp4"
    elif message.document:
        document = message.document
        file_id = document.file_id
        file_size = document.file_size or 0
        mime_type = document.mime_type or ""
        suffix = Path(document.file_name or "upload.mp4").suffix or ".mp4"
        if not mime_type.startswith("video/") and suffix.lower() not in {".mp4", ".mov", ".webm"}:
            await message.answer(TEXTS[language]["analysis_format"])
            return
    else:
        return

    if suffix.lower() not in {".mp4", ".mov", ".webm"} and mime_type not in {"video/mp4", "video/quicktime", "video/webm"}:
        await message.answer(TEXTS[language]["analysis_format"])
        return
    if file_size > 20 * 1024 * 1024:
        await message.answer(TEXTS[language]["analysis_size"])
        return
    if not settings.gemini_api_key:
        await state.clear()
        await message.answer(TEXTS[language]["analysis_missing_key"], reply_markup=main_menu(language))
        return
    allowed, quota_reason, quota_bonus = await can_use_ai(message.from_user.id) if message.from_user and db is not None else (True, "", False)
    if not allowed:
        await state.clear()
        await message.answer(quota_reason)
        return

    status = await message.answer(TEXTS[language]["analysis_processing"])
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(prefix="contentmaker_", suffix=suffix, delete=False) as temp:
            temp_path = temp.name
        await bot.download(file_id, destination=temp_path)
        report = await asyncio.to_thread(analyze_video, temp_path, mime_type or "video/mp4", language, settings.gemini_api_key, settings.gemini_model, settings.gemini_fallback_model)
        if message.from_user and db is not None:
            await record_ai_use(message.from_user.id, quota_bonus)
            score_match = re.search(r"(?:score|ball|оценка)[^0-9]{0,20}(\d{1,3})\s*/\s*100", report, re.IGNORECASE)
            try:
                await db.save_ai_analysis(
                    message.from_user.id, "video_analysis", "video", language,
                    report, score=int(score_match.group(1)) if score_match else None,
                )
            except Exception:
                logger.exception("Could not save video analysis history")
        full_report = f"{TEXTS[language]['analysis_done']}\n\n{report}"
        chunks = [full_report[i:i + 3900] for i in range(0, len(full_report), 3900)]
        token = uuid.uuid4().hex
        REPORT_AUDIO_CACHE[token] = {
            "text": full_report,
            "language": language,
            "audio_file_id": None,
            "document_file_id": None,
            "generating": False,
        }
        if len(REPORT_AUDIO_CACHE) > 2000:
            REPORT_AUDIO_CACHE.pop(next(iter(REPORT_AUDIO_CACHE)), None)
        await edit_or_send(status, 
            format_report_for_telegram(chunks[0]),
            parse_mode="HTML",
            reply_markup=audio_button(token, language),
        )
        for chunk in chunks[1:]:
            await message.answer(format_report_for_telegram(chunk), parse_mode="HTML")
        await state.clear()
    except Exception:
        logger.exception("Gemini video analysis failed")
        await edit_or_send(status, TEXTS[language]["analysis_failed"])
    finally:
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)


@router.callback_query(F.data.startswith("tts:"))
async def play_report_audio(callback: CallbackQuery, bot: Bot) -> None:
    token = (callback.data or "").split(":", 1)[-1]
    item = REPORT_AUDIO_CACHE.get(token)
    if item is None:
        await callback.answer("Hisobot sessiyasi tugagan. Videoni qayta tahlil qiling.", show_alert=True)
        return
    if item.get('generating'):
        await callback.answer("Audio tayyorlanmoqda. Biroz kuting.")
        return
    chat_id = callback.message.chat.id if callback.message else callback.from_user.id
    cached_file_id = item.get('audio_file_id')
    cached_document_id = item.get('document_file_id')
    if isinstance(cached_file_id, str) and cached_file_id:
        await callback.answer("Audio qayta yuborilmoqda.")
        await bot.send_audio(chat_id=chat_id, audio=cached_file_id)
        return
    if isinstance(cached_document_id, str) and cached_document_id:
        await callback.answer('Audio fayli qayta yuborilmoqda.')
        await bot.send_document(chat_id=chat_id, document=cached_document_id)
        return
    item['generating'] = True
    await callback.answer("Audio tayyorlanmoqda...")
    status = None
    try:
        if callback.message:
            status = await callback.message.answer("🎙️ Hisobot ovozga aylantirilmoqda. Biroz kuting...")
        audio_bytes = await asyncio.to_thread(
            synthesize_speech,
            str(item['text']),
            str(item['language']),
            settings.gemini_api_key,
        )
        audio_file = BufferedInputFile(audio_bytes, filename="contentmaker-analysis.mp3")
        try:
            sent = await bot.send_audio(
                chat_id=chat_id,
                audio=audio_file,
                title="Content Maker — video tahlili",
                performer="Content Maker AI",
            )
        except TelegramBadRequest:
            sent = await bot.send_document(chat_id=chat_id, document=BufferedInputFile(audio_bytes, filename="contentmaker-analysis.mp3"), caption="🎧 Video tahlili audio hisoboti")
        if sent.audio:
            item['audio_file_id'] = sent.audio.file_id
        elif sent.document:
            item['document_file_id'] = sent.document.file_id
        if status:
            await status.delete()
    except Exception:
        logger.exception("Gemini TTS generation failed")
        if status:
            await edit_or_send(status, "❌ Audio yaratilmadi. Birozdan so‘ng qayta urinib ko‘ring.")
        else:
            await bot.send_message(chat_id, "❌ Audio yaratilmadi. Birozdan so‘ng qayta urinib ko‘ring.")
    finally:
        item['generating'] = False


@router.message(AnalysisStates.waiting_for_video)
async def reject_non_video(message: Message) -> None:
    language = await get_language(message.from_user.id) if message.from_user else "uz"
    await message.answer(TEXTS[language]["analysis_format"])



def settings_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🌐 Til / Language", callback_data="settings:language")],
        [InlineKeyboardButton(text="📱 Default platform", callback_data="settings:platform")],
        [InlineKeyboardButton(text="🔔 Notifications", callback_data="settings:notifications")],
        [InlineKeyboardButton(text="📊 Usage stats", callback_data="settings:stats")],
        [InlineKeyboardButton(text="🕘 History", callback_data="settings:history")],
    ])




PLAN_LIMITS = {"starter": 3, "creator": 10, "ultimate": 30}
PLAN_CATALOG = {
    "starter": {"stars": 89, "uzs": "8 999", "label": "Starter"},
    "creator": {"stars": 199, "uzs": "19 999", "label": "Creator"},
    "ultimate": {"stars": 359, "uzs": "35 999", "label": "Ultimate"},
}


async def get_ai_entitlement(user_id: int) -> tuple[str, int, int, int]:
    if db is None:
        return "free", 0, 1, 0
    subscription = await db.get_active_subscription(user_id)
    if subscription:
        plan = str(subscription.get("plan", "free")).lower()
        return plan, PLAN_LIMITS.get(plan, 1), 0, 0
    trial = await db.get_trial_info(user_id)
    trial_end = trial.get("trial_ends_at")
    if trial_end:
        from datetime import datetime, timezone
        try:
            expiry = datetime.fromisoformat(str(trial_end).replace("Z", "+00:00"))
            if expiry > datetime.now(timezone.utc):
                return "creator_trial", 10, 0, 0
        except ValueError:
            logger.warning("Invalid trial expiry for user %s", user_id)
    return "free", 1, 0, 0


async def can_use_advisor(user_id: int) -> bool:
    if db is None:
        return False
    subscription = await db.get_active_subscription(user_id)
    if not subscription:
        return False
    return str(subscription.get("plan", "")).lower() in {"creator", "ultimate"}


def advisor_system_prompt(language: str) -> str:
    language_name = {"uz": "o‘zbek", "en": "English", "ru": "русский"}.get(language, "o‘zbek")
    return (
        "Sening isming ContentMaker AI. O‘zingni doimo ContentMaker AI deb tanishtir. "
        "Sen faqat ijtimoiy tarmoqlarda videolar tavsiyalarga (rekomendatsiyalarga) chiqish "
        "imkoniyatini oshirish strategiyalari va hashtaglarni to‘g‘ri tanlash bo‘yicha maslahatchisan. "
        "Video mavzusi, auditoriya, platforma, post vaqti, caption, trendga moslik va hashtag "
        "tanlash bo‘yicha amaliy, halol maslahat ber. Hech qachon viral bo‘lishni kafolatlama. "
        "Boshqa mavzulardagi savollarga muloyimlik bilan faqat shu yo‘nalishda yordam bera olishingni ayt. "
        f"Foydalanuvchiga {language_name} tilida javob ber."
    )


async def answer_advisor(message: Message, state: FSMContext, language: str) -> None:
    if not settings.gemini_api_key:
        await message.answer("⚠️ AI hozircha sozlanmagan.", reply_markup=studio_launch_keyboard())
        return
    data = await state.get_data()
    history = list(data.get("advisor_history", []))
    history.append({"role": "user", "parts": [{"text": (message.text or "")[:3000]}]})
    try:
        def generate():
            client = genai.Client(api_key=settings.gemini_api_key, http_options=types.HttpOptions(api_version="v1beta"))
            try:
                chat = client.chats.create(
                    model=settings.gemini_model,
                    config={"system_instruction": advisor_system_prompt(language)},
                    history=history[:-1],
                )
                return chat.send_message(history[-1]["parts"][0]["text"]).text or ""
            finally:
                client.close()
        reply = await asyncio.to_thread(generate)
        if not reply.strip():
            reply = "Savolingizni biroz boshqacha yozib ko‘ring."
        history.append({"role": "model", "parts": [{"text": reply}]})
        await state.update_data(advisor_history=history[-12:])
        await message.answer(reply[:4000], reply_markup=studio_launch_keyboard())
    except Exception:
        logger.exception("ContentMaker AI advisor request failed")
        await message.answer("⚠️ Javob tayyorlashda xatolik yuz berdi. Qayta urinib ko‘ring.", reply_markup=studio_launch_keyboard())


@router.message(AdvisorStates.active, F.text)
async def advisor_chat_message(message: Message, state: FSMContext) -> None:
    if message.from_user is None:
        return
    if message.text in {label for labels in MENU_LABELS.values() for label in labels}:
        await state.clear()
        await menu_router(message, state)
        return
    data = await state.get_data()
    expires_at = float(data.get("advisor_expires_at", 0))
    if time.time() >= expires_at:
        await state.clear()
        language = await get_language(message.from_user.id)
        await message.answer(
            "⏰ 15 daqiqalik maslahat vaqti tugadi. Suhbatni qayta boshlash uchun «🤖 AI bilan maslahat» tugmasini bosing.",
            reply_markup=studio_launch_keyboard(),
        )
        return
    language = await get_language(message.from_user.id)
    await answer_advisor(message, state, language)


async def can_use_ai(user_id: int) -> tuple[bool, str, bool]:
    if db is None:
        return False, "Database unavailable.", False
    plan, limit, _, _ = await get_ai_entitlement(user_id)
    usage = await db.get_usage(user_id)
    used = int(usage.get("analyses_used", 0))
    if used < limit:
        return True, "", False
    referrals = await db.get_referral_counts(user_id)
    bonus_used = await db.get_total_bonus_used(user_id)
    if referrals["qualified"] > bonus_used:
        return True, "", True
    return False, f"⛔ Bugungi AI limitingiz tugadi ({limit} ta). Qo‘shimcha imkoniyat uchun /subscribe yoki /referral buyrug‘idan foydalaning.", False


async def record_ai_use(user_id: int, use_bonus: bool) -> None:
    if db is None:
        return
    if use_bonus:
        await db.record_bonus_use(user_id)
    else:
        await db.record_analysis(user_id)
    inviter = await db.qualify_referral(user_id)
    if inviter:
        try:
            await bot_send_referral_notice(inviter)
        except Exception:
            logger.exception("Could not notify referral inviter")


async def bot_send_referral_notice(inviter_id: int) -> None:
    # Uses the active polling bot instance assigned at startup.
    if ACTIVE_BOT is not None:
        await ACTIVE_BOT.send_message(inviter_id, "🎉 Taklif qilgan do‘stingiz birinchi AI amalini bajardi. Sizga +1 bonus AI imkoniyati berildi!")


ACTIVE_BOT: Bot | None = None


def subscription_keyboard() -> InlineKeyboardMarkup:
    rows = []
    for plan, info in PLAN_CATALOG.items():
        rows.append([InlineKeyboardButton(
            text=f"{info['label']} — {info['stars']} Stars / 30 kun",
            callback_data=f"buy_plan:{plan}",
        )])
    rows.append([InlineKeyboardButton(text="📌 Tarifimni ko‘rish", callback_data="plan:current")])
    rows.append([
        InlineKeyboardButton(text="📜 Shartlar", callback_data="open:terms"),
        InlineKeyboardButton(text="💬 To‘lov yordami", callback_data="open:paysupport"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


PAYMENT_TERMS_VERSION = "v1"


def payment_terms_text(language: str) -> str:
    texts = {
        "uz": (
            "📜 OBUNA VA TO‘LOV SHARTLARI\n\n"
            "• Obuna to‘lov tasdiqlangach faollashadi va 30 kun amal qiladi.\n"
            "• To‘lov Telegram Stars (XTR) orqali bir martalik amalga oshiriladi; avtomatik yangilanish yo‘q.\n"
            "• Tarifdagi AI amallari kunlik limit bilan cheklangan; foydalanilmagan limit keyingi kunga o‘tmaydi.\n"
            "• Video yuklab olish bepul, AI funksiyalari tanlangan tarif limitiga bog‘liq.\n"
            "• AI natijalari xato qilishi mumkin. Ko‘rishlar, obunachilar yoki viral natija kafolatlanmaydi.\n"
            "• Xaridni tasdiqlashdan oldin tarif va Stars miqdorini tekshiring. To‘lov muammosida yordam xizmatiga yozing.\n\n"
            "«Roziman» tugmasini bosish orqali ushbu shartlarni o‘qiganingizni va qabul qilganingizni tasdiqlaysiz."
        ),
        "en": (
            "📜 SUBSCRIPTION & PAYMENT TERMS\n\n"
            "• The subscription activates after confirmed payment and lasts 30 days.\n"
            "• Payment is a one-time Telegram Stars (XTR) charge; there is no automatic renewal.\n"
            "• AI actions are subject to the plan's daily limit; unused quota does not roll over.\n"
            "• Video downloading is free; AI features are subject to the selected plan.\n"
            "• AI results may be inaccurate. Views, followers, and viral performance are not guaranteed.\n"
            "• Check the plan and Stars amount before confirming. Contact support if you have a payment issue.\n\n"
            "Pressing “I agree” confirms that you have read and accepted these terms."
        ),
        "ru": (
            "📜 УСЛОВИЯ ПОДПИСКИ И ОПЛАТЫ\n\n"
            "• Подписка активируется после подтверждения оплаты и действует 30 дней.\n"
            "• Оплата — разовое списание Telegram Stars (XTR); автоматического продления нет.\n"
            "• AI-действия ограничены дневным лимитом тарифа; остаток не переносится.\n"
            "• Загрузка видео бесплатна; AI-функции зависят от выбранного тарифа.\n"
            "• Результаты AI могут быть неточными. Просмотры, подписчики и вирусный охват не гарантируются.\n"
            "• Перед оплатой проверьте тариф и сумму Stars. При проблемах обратитесь в поддержку.\n\n"
            "Нажимая «Согласен», вы подтверждаете, что прочитали и принимаете условия."
        ),
    }
    return texts.get(language, texts["uz"])


def consent_keyboard(plan: str, language: str) -> InlineKeyboardMarkup:
    labels = {
        "uz": ("✅ Roziman va davom etish", "❌ Bekor qilish"),
        "en": ("✅ I agree and continue", "❌ Cancel"),
        "ru": ("✅ Согласен и продолжить", "❌ Отмена"),
    }
    accept, cancel = labels.get(language, labels["uz"])
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=accept, callback_data=f"consent_accept:{plan}")],
        [InlineKeyboardButton(text=cancel, callback_data="consent_cancel")],
    ])


@router.callback_query(F.data.startswith("open:"))
async def open_bot_section(callback: CallbackQuery, bot: Bot) -> None:
    section = (callback.data or "").split(":", 1)[1]
    if section == "plans" and callback.message:
        await show_subscriptions(callback.message)
    elif section == "terms" and callback.message:
        language = await get_language(callback.from_user.id)
        await edit_or_send(callback.message, payment_terms_text(language))
    elif section == "paysupport" and callback.message:
        await edit_or_send(callback.message, "💬 To‘lov muammosini yuborish uchun /paysupport buyrug‘idan foydalaning.")
    await callback.answer()


@router.message(Command("subscribe"))
async def show_subscriptions(message: Message) -> None:
    if db is None or message.from_user is None:
        return
    user_id = message.from_user.id
    subscription = await db.get_active_subscription(user_id)
    plan, limit, _, _ = await get_ai_entitlement(user_id)
    trial_info = await db.get_trial_info(user_id)
    usage = await db.get_usage(user_id)
    used = int(usage.get("analyses_used", 0))
    bonus_total = await db.get_total_bonus_used(user_id)
    referral_counts = await db.get_referral_counts(user_id)
    remaining = max(0, limit - used) if plan != "free" else max(0, 1 - used)
    if plan == "creator_trial":
        plan_label = "Creator sinov muddati"
    else:
        plan_label = {"starter": "Starter", "creator": "Creator", "ultimate": "Ultimate", "free": "Bepul"} .get(plan, plan.title())
    text = (
        "💎 OBUNA TARIFLARI · 30 KUN\n\n"
        "🥉 Starter — 89 ⭐\n   8 999 so‘m · 3 AI/kun\n\n"
        "🥈 Creator — 199 ⭐\n   19 999 so‘m · 10 AI/kun\n\n"
        "🥇 Ultimate — 359 ⭐\n   35 999 so‘m · 30 AI/kun\n\n"
        f"📌 Joriy tarif: {plan_label}\n"
        f"⚡ Bugun ishlatilgan: {used}\n"
        f"🎯 Bugun qolgan: {remaining}\n"
        f"👥 Takliflar: {referral_counts['qualified']} ta muvaffaqiyatli\n"
        "💳 To‘lov faqat Telegram Stars orqali amalga oshadi."
    )
    if subscription:
        text += f"\n📅 Tugash sanasi: {str(subscription.get('expires_at', ''))[:10]}"
    elif plan == "creator_trial" and trial_info.get("trial_ends_at"):
        text += f"\n🎁 Sinov muddati tugaydi: {str(trial_info['trial_ends_at'])[:10]}"
    await show_chat_panel(message, user_id, text, reply_markup=subscription_keyboard())


async def build_my_plan_text(user_id: int) -> str:
    if db is None:
        return "Ma’lumotlar bazasi vaqtincha mavjud emas."
    subscription = await db.get_active_subscription(user_id)
    plan, limit, _, _ = await get_ai_entitlement(user_id)
    usage = await db.get_usage(user_id)
    used = int(usage.get("analyses_used", 0))
    remaining = max(0, limit - used) if plan != "free" else max(0, 1 - used)
    labels = {"starter": "Starter", "creator": "Creator", "ultimate": "Ultimate",
              "creator_trial": "Creator — 3 kunlik sinov", "free": "Bepul"}
    body = (
        "📌 SIZNING TARIFINGIZ\n\n"
        f"💎 Tarif: {labels.get(plan, plan.title())}\n"
        f"⚡ Bugun ishlatilgan: {used} ta\n"
        f"🎯 Bugun qolgan: {remaining} ta"
    )
    if subscription:
        body += f"\n📅 Tugash sanasi: {str(subscription.get('expires_at', ''))[:10]}"
    elif plan == "creator_trial":
        trial = await db.get_trial_info(user_id)
        if trial.get("trial_ends_at"):
            body += f"\n🎁 Sinov tugaydi: {str(trial['trial_ends_at'])[:10]}"
    return body


@router.message(Command("tarifim"))
async def show_my_plan(message: Message) -> None:
    if message.from_user is None:
        return
    body = await build_my_plan_text(message.from_user.id)
    await show_chat_panel(message, message.from_user.id, body, reply_markup=subscription_keyboard())


@router.callback_query(F.data == "plan:current")
async def show_my_plan_callback(callback: CallbackQuery) -> None:
    if callback.message is None:
        await callback.answer()
        return
    body = await build_my_plan_text(callback.from_user.id)
    await edit_or_send(callback.message, body, reply_markup=subscription_keyboard())
    await callback.answer()


@router.callback_query(F.data.startswith("buy_plan:"))
async def create_subscription_invoice(callback: CallbackQuery) -> None:
    plan = (callback.data or "").split(":", 1)[1]
    if plan not in PLAN_CATALOG:
        await callback.answer("Noto‘g‘ri tarif.", show_alert=True)
        return
    language = await get_language(callback.from_user.id)
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            payment_terms_text(language),
            reply_markup=consent_keyboard(plan, language),
        )


@router.callback_query(F.data.startswith("consent_accept:"))
async def accept_payment_terms(callback: CallbackQuery, bot: Bot) -> None:
    plan = (callback.data or "").split(":", 1)[1]
    if plan not in PLAN_CATALOG:
        await callback.answer("Noto‘g‘ri tarif.", show_alert=True)
        return
    info = PLAN_CATALOG[plan]
    await callback.answer()
    await bot.send_invoice(
        chat_id=callback.from_user.id,
        title=f"Content Maker — {info['label']}",
        description=f"{info['label']} obunasi, 30 kun. Kunlik AI limiti: {PLAN_LIMITS[plan]}. Shartlar: {PAYMENT_TERMS_VERSION}.",
        payload=f"subscription:{plan}:{callback.from_user.id}:{PAYMENT_TERMS_VERSION}",
        provider_token="",
        currency="XTR",
        prices=[LabeledPrice(label=f"{info['label']} — 30 kun", amount=info["stars"])],
    )


@router.callback_query(F.data == "consent_cancel")
async def cancel_payment_terms(callback: CallbackQuery) -> None:
    language = await get_language(callback.from_user.id)
    messages = {"uz": "To‘lov bekor qilindi. Hech qanday mablag‘ yechilmadi.", "en": "Checkout cancelled. No payment was made.", "ru": "Оплата отменена. Средства не списаны."}
    await callback.answer(messages.get(language, messages["uz"]), show_alert=True)


@router.pre_checkout_query()
async def confirm_stars_checkout(query: PreCheckoutQuery) -> None:
    try:
        parts = query.invoice_payload.split(":")
        if len(parts) != 4 or parts[0] != "subscription" or parts[1] not in PLAN_CATALOG or int(parts[2]) != query.from_user.id or parts[3] != PAYMENT_TERMS_VERSION:
            await query.answer(ok=False, error_message="Invoice ma’lumotlari noto‘g‘ri.")
            return
        expected = PLAN_CATALOG[parts[1]]["stars"]
        if query.currency != "XTR" or query.total_amount != expected:
            await query.answer(ok=False, error_message="To‘lov summasi mos kelmaydi.")
            return
        await query.answer(ok=True)
    except Exception:
        logger.exception("Pre-checkout validation failed")
        await query.answer(ok=False, error_message="To‘lovni tekshirib bo‘lmadi.")


@router.message(F.successful_payment)
async def receive_successful_payment(message: Message) -> None:
    if db is None or message.from_user is None or message.successful_payment is None:
        return
    payment = message.successful_payment
    try:
        parts = payment.invoice_payload.split(":")
        if len(parts) != 4 or parts[0] != "subscription" or int(parts[2]) != message.from_user.id or parts[3] != PAYMENT_TERMS_VERSION:
            logger.error("Invalid successful payment payload from %s", message.from_user.id)
            return
        plan = parts[1]
        if plan not in PLAN_CATALOG or payment.currency != "XTR" or payment.total_amount != PLAN_CATALOG[plan]["stars"]:
            logger.error("Successful payment amount/currency mismatch for %s", message.from_user.id)
            return
        is_new_payment = await db.save_star_payment(message.from_user.id, plan, payment.total_amount, payment.telegram_payment_charge_id)
        if is_new_payment:
            await db.activate_subscription(message.from_user.id, plan, 30)
        await message.answer(f"✅ To‘lov qabul qilindi! {PLAN_CATALOG[plan]['label']} obunasi 30 kunga faollashtirildi.\\nKunlik AI limiti: {PLAN_LIMITS[plan]}.")
    except Exception:
        logger.exception("Could not activate paid subscription")
        await message.answer("To‘lov qabul qilindi, lekin obunani faollashtirishda muammo bo‘ldi. /paysupport orqali murojaat qiling.")


@router.message(Command("referral"))
async def referral_info(message: Message, bot: Bot) -> None:
    if db is None or message.from_user is None:
        return
    me = await bot.get_me()
    counts = await db.get_referral_counts(message.from_user.id)
    link = f"https://t.me/{me.username}?start=ref_{message.from_user.id}"
    text = (
        "👥 DO‘STLARINGIZNI TAKLIF QILING\n\n"
        f"🔗 Shaxsiy havola:\n{link}\n\n"
        f"✅ Muvaffaqiyatli: {counts['qualified']}\n"
        f"⏳ Kutilmoqda: {counts['pending']}\n\n"
        "Do‘stingiz havola orqali kirib, birinchi AI natijasini olsa, sizga +1 bonus AI imkoniyati beriladi."
    )
    await message.answer(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔗 Havolani nusxalash", copy_text=CopyTextButton(text=link))],
        [InlineKeyboardButton(text="💎 Obunalarni ko‘rish", callback_data="open:plans")],
    ]))


@router.message(Command("terms"))
async def terms_command(message: Message) -> None:
    await message.answer(
        "📜 Foydalanish shartlari\\n"
        "Obuna 30 kun amal qiladi. Raqamli xizmatlar Telegram Stars orqali to‘lanadi. "
        "AI natijalari xatolarga ega bo‘lishi mumkin va ko‘rishlar/viral natijalarni kafolatlamaydi. "
        "To‘lov yoki obuna bo‘yicha yordam: /paysupport. Maxfiy ma’lumotlar va akkaunt sessiyalarini botga yubormang."
    )


@router.message(Command("paysupport"))
async def payment_support(message: Message, bot: Bot) -> None:
    await message.answer("💳 To‘lov bo‘yicha murojaatingiz qabul qilindi. Administratorlar ko‘rib chiqadi.")
    if message.from_user is None:
        return
    details = (message.text or "").partition(" ")[2].strip() or "To‘lov bo‘yicha yordam so‘radi."
    for admin_id in settings.admin_ids:
        try:
            await bot.send_message(
                admin_id,
                f"💳 Paysupport murojaati\nUser ID: {message.from_user.id}\n"
                f"Username: @{message.from_user.username or 'yo‘q'}\n"
                f"Xabar: {details}",
            )
        except Exception:
            logger.exception("Could not forward paysupport request to admin %s", admin_id)


@router.message(Command("grant"))
async def admin_grant_subscription(message: Message) -> None:
    if message.from_user is None or message.from_user.id not in settings.admin_ids or db is None:
        await message.answer("⛔ Ruxsat yo‘q.")
        return
    parts = (message.text or "").split()
    if len(parts) not in {3, 4} or not parts[1].isdigit() or parts[2].lower() not in PLAN_CATALOG:
        await message.answer("Foydalanish: /grant TELEGRAM_ID starter|creator|ultimate [kun]")
        return
    days = int(parts[3]) if len(parts) == 4 and parts[3].isdigit() else 30
    if days < 1 or days > 365:
        await message.answer("Kun 1–365 oralig‘ida bo‘lishi kerak.")
        return
    await db.grant_subscription(int(parts[1]), parts[2].lower(), days, message.from_user.id)
    await message.answer("✅ Obuna berildi.")



@router.message(Command("stats"))
async def user_stats(message: Message) -> None:
    if db is None or message.from_user is None:
        return
    language = await get_language(message.from_user.id)
    try:
        usage = await db.get_usage(message.from_user.id)
        settings_row = await db.get_user_settings(message.from_user.id)
        analyses = int(usage.get("analyses_used", 0))
        bonus = int(usage.get("bonus_credits_used", 0))
        platform = settings_row.get("default_platform") or "Instagram"
        await message.answer(f"📊 Bugungi statistika\nAI tahlillar: {analyses}\nBonus kreditlar: {bonus}\nStandart platforma: {platform}", reply_markup=main_menu(language))
    except Exception:
        logger.exception("Could not load user stats")
        await message.answer(TEXTS[language]["error"])


@router.message(Command("history"))
async def user_history(message: Message) -> None:
    if db is None or message.from_user is None:
        return
    language = await get_language(message.from_user.id)
    try:
        rows = await db.get_recent_analyses(message.from_user.id, 5)
        if not rows:
            await message.answer("🕘 Hozircha tarix bo‘sh.")
            return
        lines = ["🕘 So‘nggi AI tahlillar:"]
        for row in rows:
            date = str(row.get("created_at", ""))[:16].replace("T", " ")
            platform = row.get("source_platform") or "video"
            score = row.get("score")
            score_text = f" · {score}/100" if score is not None else ""
            lines.append(f"• {date} · {platform}{score_text}")
        await message.answer("\n".join(lines))
    except Exception:
        logger.exception("Could not load history")
        await message.answer(TEXTS[language]["error"])


@router.message(Command("admin"))
async def admin_panel(message: Message) -> None:
    if message.from_user is None or message.from_user.id not in settings.admin_ids:
        await message.answer("⛔ Ruxsat yo‘q.")
        return
    if db is None:
        await message.answer("Database unavailable.")
        return
    try:
        users = await db.get_user_count()
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="➕ Obuna berish", callback_data="admin_grant:start")],
            [InlineKeyboardButton(text="➖ Obuna olib tashlash", callback_data="admin_sub_remove:start")],
            [InlineKeyboardButton(text="➕ Homiy qo‘shish", callback_data="admin_sponsor:add")],
            [InlineKeyboardButton(text="➖ Homiy olib tashlash", callback_data="admin_sponsor:remove")],
            [InlineKeyboardButton(text="📊 Statistika", callback_data="admin_grant:stats")],
        ])
        await message.answer(
            f"🛠 Admin panel\n👥 Foydalanuvchilar: {users}\n\nKerakli amalni tanlang:",
            reply_markup=keyboard,
        )
    except Exception:
        logger.exception("Admin panel failed")
        await message.answer("Admin statistikasi olinmadi.")


def admin_grant_plan_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"{info['label']}", callback_data=f"admin_grant:plan:{plan}")]
        for plan, info in PLAN_CATALOG.items()
    ] + [[InlineKeyboardButton(text="❌ Bekor qilish", callback_data="admin_grant:cancel")]])


def admin_grant_days_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="7 kun", callback_data="admin_grant:days:7"),
            InlineKeyboardButton(text="30 kun", callback_data="admin_grant:days:30"),
        ],
        [
            InlineKeyboardButton(text="90 kun", callback_data="admin_grant:days:90"),
            InlineKeyboardButton(text="180 kun", callback_data="admin_grant:days:180"),
        ],
        [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="admin_grant:cancel")],
    ])


@router.callback_query(F.data.startswith("admin_grant:"))
async def admin_grant_buttons(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.from_user.id not in settings.admin_ids:
        await callback.answer("⛔ Ruxsat yo‘q.", show_alert=True)
        return
    if db is None:
        await callback.answer("Database unavailable.", show_alert=True)
        return
    action = (callback.data or "").split(":")
    if action[1] == "start":
        await state.clear()
        await state.set_state(AdminGrantStates.waiting_for_user_id)
        if callback.message:
            await callback.message.answer("Obuna beriladigan foydalanuvchining Telegram ID raqamini yuboring:")
        await callback.answer()
        return
    if action[1] == "stats":
        try:
            users = await db.get_user_count()
            if callback.message:
                await callback.message.answer(f"📊 Bot statistikasi\n👥 Foydalanuvchilar: {users}")
        except Exception:
            logger.exception("Admin stats button failed")
            await callback.answer("Statistika olinmadi.", show_alert=True)
            return
        await callback.answer()
        return
    if action[1] == "cancel":
        await state.clear()
        if callback.message:
            await callback.message.answer("❌ Obuna berish bekor qilindi.")
        await callback.answer()
        return
    if action[1] == "plan" and len(action) == 3:
        plan = action[2].lower()
        if plan not in PLAN_CATALOG:
            await callback.answer("Noto‘g‘ri tarif.", show_alert=True)
            return
        data = await state.get_data()
        target_id = data.get("admin_grant_user_id")
        if not target_id:
            await callback.answer("Avval foydalanuvchi ID sini kiriting.", show_alert=True)
            return
        await state.update_data(admin_grant_plan=plan)
        if callback.message:
            await callback.message.answer(
                f"👤 User ID: {target_id}\n💎 Tarif: {PLAN_CATALOG[plan]['label']}\n\nObuna muddatini tanlang:",
                reply_markup=admin_grant_days_keyboard(),
            )
        await callback.answer()
        return
    if action[1] == "days" and len(action) == 3:
        try:
            days = int(action[2])
        except ValueError:
            await callback.answer("Noto‘g‘ri muddat.", show_alert=True)
            return
        if days not in {7, 30, 90, 180}:
            await callback.answer("Noto‘g‘ri muddat.", show_alert=True)
            return
        data = await state.get_data()
        target_id = data.get("admin_grant_user_id")
        plan = data.get("admin_grant_plan")
        if not target_id or plan not in PLAN_CATALOG:
            await callback.answer("Jarayon muddati tugagan. Qaytadan boshlang.", show_alert=True)
            await state.clear()
            return
        try:
            await db.grant_subscription(int(target_id), str(plan), days, callback.from_user.id)
            await state.clear()
            if callback.message:
                await callback.message.answer(
                    f"✅ Obuna berildi!\n👤 User ID: {target_id}\n"
                    f"💎 Tarif: {PLAN_CATALOG[plan]['label']}\n📅 Muddat: {days} kun"
                )
        except Exception:
            logger.exception("Admin grant button failed")
            await callback.answer("Obuna berishda xatolik yuz berdi.", show_alert=True)
            return
        await callback.answer("Muvaffaqiyatli!")
        return
    await callback.answer("Noma’lum amal.", show_alert=True)


@router.message(AdminGrantStates.waiting_for_user_id, F.text)
async def admin_grant_receive_user_id(message: Message, state: FSMContext) -> None:
    if message.from_user is None or message.from_user.id not in settings.admin_ids:
        await state.clear()
        await message.answer("⛔ Ruxsat yo‘q.")
        return
    raw_id = (message.text or "").strip()
    if not raw_id.isdigit() or int(raw_id) <= 0:
        await message.answer("Telegram ID faqat musbat raqam bo‘lishi kerak. Qayta yuboring yoki bekor qiling.")
        return
    await state.update_data(admin_grant_user_id=int(raw_id))
    await state.set_state(None)
    await message.answer(
        f"👤 Foydalanuvchi ID: {raw_id}\nEndi tarifni tanlang:",
        reply_markup=admin_grant_plan_keyboard(),
    )


@router.callback_query(F.data.startswith("admin_sponsor:"))
async def admin_sponsor_actions(callback: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    if callback.from_user.id not in settings.admin_ids:
        await callback.answer("⛔ Ruxsat yo‘q.", show_alert=True)
        return
    if db is None:
        await callback.answer("Database unavailable.", show_alert=True)
        return
    action = (callback.data or "").split(":")
    if action[1] == "add":
        await state.clear()
        await state.set_state(AdminSponsorStates.waiting_for_channel)
        if callback.message:
            await callback.message.answer(
                "Homiy kanalining @username yoki t.me havolasini yuboring. "
                "Bot o‘sha kanalda administrator bo‘lishi shart."
            )
        await callback.answer()
        return
    if action[1] == "remove":
        sponsors = await db.get_sponsor_channels()
        if not sponsors:
            await callback.answer("Olib tashlash uchun homiy kanal yo‘q.", show_alert=True)
            return
        rows = [[InlineKeyboardButton(
            text=f"📢 {item['title']}",
            callback_data=f"admin_sponsor:select_remove:{item['id']}",
        )] for item in sponsors]
        rows.append([InlineKeyboardButton(text="❌ Bekor qilish", callback_data="admin_sponsor:cancel")])
        if callback.message:
            await callback.message.answer("Olib tashlanadigan homiy kanalni tanlang:", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
        await callback.answer()
        return
    if action[1] == "select_remove" and len(action) == 3:
        sponsors = await db.get_sponsor_channels()
        selected = next((item for item in sponsors if str(item["id"]) == action[2]), None)
        if not selected:
            await callback.answer("Kanal topilmadi.", show_alert=True)
            return
        await state.update_data(sponsor_remove_id=action[2], sponsor_remove_title=selected["title"])
        keyboard = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ Ha, olib tashlash", callback_data="admin_sponsor:confirm_remove"),
            InlineKeyboardButton(text="❌ Yo‘q", callback_data="admin_sponsor:cancel"),
        ]])
        if callback.message:
            await callback.message.answer(
                f"⚠️ «{selected['title']}» kanalini homiylar ro‘yxatidan olib tashlaysizmi?",
                reply_markup=keyboard,
            )
        await callback.answer()
        return
    if action[1] == "confirm_remove":
        data = await state.get_data()
        sponsor_id = data.get("sponsor_remove_id")
        if not sponsor_id:
            await callback.answer("Tanlov muddati tugagan. Qaytadan urinib ko‘ring.", show_alert=True)
            return
        try:
            await db.remove_sponsor_channel(str(sponsor_id))
            title = data.get("sponsor_remove_title", "Kanal")
            await state.clear()
            if callback.message:
                await callback.message.answer(f"✅ «{title}» homiylar ro‘yxatidan olib tashlandi.")
        except Exception:
            logger.exception("Could not remove sponsor channel")
            await callback.answer("Kanalni olib tashlab bo‘lmadi.", show_alert=True)
            return
        await callback.answer("Olib tashlandi.")
        return
    if action[1] == "confirm_add":
        data = await state.get_data()
        pending = data.get("sponsor_pending")
        if not pending:
            await callback.answer("Kanal ma’lumoti topilmadi. Qaytadan boshlang.", show_alert=True)
            return
        try:
            await db.add_sponsor_channel(
                int(pending["chat_id"]), str(pending["title"]), str(pending["username"])
            )
            await state.clear()
            if callback.message:
                await callback.message.answer(f"✅ «{pending['title']}» homiy kanali qo‘shildi.")
        except Exception:
            logger.exception("Could not add sponsor channel")
            await callback.answer("Homiy kanalni saqlab bo‘lmadi.", show_alert=True)
            return
        await callback.answer("Qo‘shildi.")
        return
    if action[1] == "cancel":
        await state.clear()
        if callback.message:
            await callback.message.answer("Amal bekor qilindi.")
        await callback.answer()
        return
    await callback.answer("Noma’lum amal.", show_alert=True)


@router.message(AdminSponsorStates.waiting_for_channel, F.text)
async def admin_receive_sponsor_channel(message: Message, state: FSMContext, bot: Bot) -> None:
    if message.from_user is None or message.from_user.id not in settings.admin_ids:
        await state.clear()
        await message.answer("⛔ Ruxsat yo‘q.")
        return
    raw = (message.text or "").strip()
    if raw.startswith("https://t.me/"):
        raw = "@" + raw.rstrip("/").split("/")[-1].split("?")[0]
    if not raw.startswith("@") or len(raw) < 3 or " " in raw:
        await message.answer("Iltimos, ommaviy kanal @username yoki https://t.me/username ko‘rinishida yuboring.")
        return
    try:
        chat = await bot.get_chat(raw)
        if getattr(chat, "type", None) != "channel":
            await message.answer("Faqat Telegram kanalini qo‘shish mumkin, guruh yoki bot emas.")
            return
        username = getattr(chat, "username", None)
        if not username:
            await message.answer("Bu kanalning ochiq username'i yo‘q. Iltimos, ommaviy kanal yuboring.")
            return
        bot_member = await bot.get_chat_member(chat.id, bot.id)
        if getattr(bot_member, "status", "") not in {"administrator", "creator"}:
            await message.answer("Bot bu kanalda administrator emas. Avval botni kanalga admin qiling.")
            return
        pending = {"chat_id": int(chat.id), "title": str(chat.title or username), "username": username}
        await state.update_data(sponsor_pending=pending)
        keyboard = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ Tasdiqlash", callback_data="admin_sponsor:confirm_add"),
            InlineKeyboardButton(text="❌ Bekor qilish", callback_data="admin_sponsor:cancel"),
        ]])
        await message.answer(
            f"Quyidagi homiy kanalni qo‘shishni tasdiqlaysizmi?\n\n"
            f"📢 Nomi: {pending['title']}\n🔗 @{username}\n\n"
            "Eslatma: foydalanuvchilar 3 kunlik bepul sinov obunasini olish uchun shu kanalga ham a’zo bo‘lishi kerak.",
            reply_markup=keyboard,
        )
    except Exception:
        logger.exception("Could not resolve sponsor channel %s", raw)
        await message.answer("Kanal topilmadi yoki bot uni tekshira olmadi. Username va botning admin huquqini tekshiring.")


@router.callback_query(F.data.startswith("admin_sub_remove:"))
async def admin_remove_subscription_actions(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.from_user.id not in settings.admin_ids:
        await callback.answer("⛔ Ruxsat yo‘q.", show_alert=True)
        return
    if db is None:
        await callback.answer("Database unavailable.", show_alert=True)
        return
    action = (callback.data or "").split(":")
    if action[1] == "start":
        await state.clear()
        await state.set_state(AdminRemoveSubscriptionStates.waiting_for_user_id)
        if callback.message:
            await callback.message.answer("Obunasi olib tashlanadigan foydalanuvchining Telegram ID raqamini yuboring:")
        await callback.answer()
        return
    if action[1] == "confirm":
        data = await state.get_data()
        target_id = data.get("remove_subscription_user_id")
        if not target_id:
            await callback.answer("Jarayon muddati tugagan. Qaytadan boshlang.", show_alert=True)
            await state.clear()
            return
        try:
            count = await db.cancel_active_subscriptions(int(target_id))
            await state.clear()
            if callback.message:
                if count:
                    await callback.message.answer(f"✅ {target_id} foydalanuvchisining {count} ta faol obunasi bekor qilindi.")
                else:
                    await callback.message.answer("Bu foydalanuvchida faol pullik/admin obunasi topilmadi.")
        except Exception:
            logger.exception("Admin subscription removal failed for user %s", target_id)
            await callback.answer("Obunani bekor qilishda xatolik yuz berdi.", show_alert=True)
            return
        await callback.answer("Bajarildi.")
        return
    if action[1] == "cancel":
        await state.clear()
        if callback.message:
            await callback.message.answer("Obunani olib tashlash bekor qilindi.")
        await callback.answer()
        return
    await callback.answer("Noma’lum amal.", show_alert=True)


@router.message(AdminRemoveSubscriptionStates.waiting_for_user_id, F.text)
async def admin_remove_subscription_receive_user_id(message: Message, state: FSMContext) -> None:
    if message.from_user is None or message.from_user.id not in settings.admin_ids:
        await state.clear()
        await message.answer("⛔ Ruxsat yo‘q.")
        return
    raw_id = (message.text or "").strip()
    if not raw_id.isdigit() or int(raw_id) <= 0:
        await message.answer("Telegram ID faqat musbat raqam bo‘lishi kerak. Qayta yuboring.")
        return
    target_id = int(raw_id)
    if db is None:
        await message.answer("Database unavailable.")
        await state.clear()
        return
    try:
        subscription = await db.get_active_subscription(target_id)
    except Exception:
        logger.exception("Could not load subscription for user %s", target_id)
        await message.answer("Obuna ma’lumotini olishda xatolik yuz berdi.")
        await state.clear()
        return
    if not subscription:
        await message.answer("Bu foydalanuvchida faol pullik yoki admin tomonidan berilgan obuna topilmadi.")
        await state.clear()
        return
    await state.update_data(remove_subscription_user_id=target_id)
    await state.set_state(None)
    plan = str(subscription.get("plan", "unknown")).title()
    expires = str(subscription.get("expires_at", ""))[:10]
    keyboard = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Ha, obunani olib tashlash", callback_data="admin_sub_remove:confirm"),
        InlineKeyboardButton(text="❌ Bekor qilish", callback_data="admin_sub_remove:cancel"),
    ]])
    await message.answer(
        f"⚠️ Obunani bekor qilishni tasdiqlaysizmi?\n\n"
        f"👤 User ID: {target_id}\n💎 Tarif: {plan}\n📅 Tugash sanasi: {expires}",
        reply_markup=keyboard,
    )


@router.message(Command("block"))
async def admin_block_user(message: Message) -> None:
    if message.from_user is None or message.from_user.id not in settings.admin_ids or db is None:
        await message.answer("⛔ Ruxsat yo‘q.")
        return
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("Foydalanish: /block TELEGRAM_ID")
        return
    await db.set_blocked(int(parts[1]), True)
    await message.answer("Foydalanuvchi bloklandi.")


@router.message(Command("unblock"))
async def admin_unblock_user(message: Message) -> None:
    if message.from_user is None or message.from_user.id not in settings.admin_ids or db is None:
        await message.answer("⛔ Ruxsat yo‘q.")
        return
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("Foydalanish: /unblock TELEGRAM_ID")
        return
    await db.set_blocked(int(parts[1]), False)
    await message.answer("Foydalanuvchi blokdan chiqarildi.")


@router.message(Command("broadcast"))
async def admin_broadcast(message: Message, bot: Bot) -> None:
    if message.from_user is None or message.from_user.id not in settings.admin_ids or db is None:
        await message.answer("⛔ Ruxsat yo‘q.")
        return
    announcement = (message.text or "").partition(" ")[2].strip()
    if not announcement:
        await message.answer("Foydalanish: /broadcast XABAR")
        return
    user_ids = await db.get_all_user_ids()
    sent = failed = 0
    for user_id in user_ids:
        try:
            await bot.send_message(user_id, announcement)
            sent += 1
        except Exception:
            failed += 1
        await asyncio.sleep(0.04)
    await message.answer(f"📣 Yuborildi: {sent}\nXatolik: {failed}")


@router.callback_query(F.data.startswith("settings:"))
async def settings_actions(callback: CallbackQuery) -> None:
    if db is None or callback.message is None:
        await callback.answer()
        return
    action = (callback.data or "").split(":", 1)[1]
    user_id = callback.from_user.id
    try:
        if action == "language":
            language = await get_language(user_id)
            await edit_or_send(callback.message, TEXTS[language]["choose"], reply_markup=LANGUAGE_KEYBOARD)
        elif action == "platform":
            keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="Instagram", callback_data="set_platform:instagram")],
                [InlineKeyboardButton(text="YouTube", callback_data="set_platform:youtube")],
                [InlineKeyboardButton(text="TikTok", callback_data="set_platform:tiktok")],
                [InlineKeyboardButton(text="Pinterest", callback_data="set_platform:pinterest")],
            ])
            await edit_or_send(callback.message, "Standart platformani tanlang:", reply_markup=keyboard)
        elif action == "notifications":
            current = await db.get_user_settings(user_id)
            enabled = not bool(current.get("notifications_enabled", True))
            await db.update_user_settings(user_id, notifications_enabled=enabled)
            await edit_or_send(callback.message, "🔔 Bildirishnomalar yoqildi." if enabled else "🔕 Bildirishnomalar o‘chirildi.")
        elif action == "stats":
            usage = await db.get_usage(user_id)
            await edit_or_send(callback.message, f"📊 Bugungi AI tahlillar: {usage.get('analyses_used', 0)}")
        elif action == "history":
            rows = await db.get_recent_analyses(user_id, 5)
            await edit_or_send(callback.message, "\n".join(f"• {str(row.get('created_at', ''))[:16]} — {row.get('source_platform') or 'video'}" for row in rows) or "🕘 Tarix hozircha bo‘sh.")
        await callback.answer()
    except Exception:
        logger.exception("Settings action failed")
        await callback.answer("Xatolik yuz berdi", show_alert=True)


@router.callback_query(F.data.startswith("set_platform:"))
async def set_default_platform(callback: CallbackQuery) -> None:
    if db is None:
        await callback.answer("Database unavailable", show_alert=True)
        return
    platform = (callback.data or "").split(":", 1)[1]
    if platform not in {"instagram", "youtube", "tiktok", "pinterest"}:
        await callback.answer("Invalid platform", show_alert=True)
        return
    await db.update_user_settings(callback.from_user.id, default_platform=platform)
    await callback.answer("Saqlandi")
    if callback.message:
        await callback.message.answer(f"✅ Standart platforma: {platform}")


def studio_redirect_text(language: str, feature: str) -> str:
    messages = {
        "uz": {
            "analysis": "🎬 AI video tahlili\n\nBu funksiyani Telegram ichida bajara olmaysiz. Siz uchun ContentMaker Studio tayyorladik.\n\nStudio'ga kirish uchun quyidagi tugmani bosing.",
            "advisor": "🤖 AI bilan suhbat\n\nBu funksiyani Telegram ichida bajara olmaysiz. Siz uchun ContentMaker Studio tayyorladik.\n\nAI bilan suhbatlashish uchun Studio'ga quyidagi tugma orqali kiring.",
            "seo": "✨ SEO Studio\n\nSEO funksiyasini Telegram ichida bajara olmaysiz. Siz uchun ContentMaker Studio tayyorladik.\n\nSEO yaratish uchun quyidagi tugmani bosing.",
            "hashtags": "🏷️ Hashtag + Description\n\nBu funksiyani Telegram ichida bajara olmaysiz. Siz uchun ContentMaker Studio tayyorladik.\n\nKontent yaratish uchun quyidagi tugmani bosing.",
        },
        "en": {
            "analysis": "🎬 AI Video Analysis\n\nThis feature is not available inside Telegram chat. We prepared ContentMaker Studio for you.\n\nTap the button below to open Studio.",
            "advisor": "🤖 AI Chat\n\nThis feature is not available inside Telegram chat. We prepared ContentMaker Studio for you.\n\nTap the button below to chat with AI in Studio.",
            "seo": "✨ SEO Studio\n\nSEO tools are not available inside Telegram chat. We prepared ContentMaker Studio for you.\n\nTap the button below to create SEO content.",
            "hashtags": "🏷️ Hashtag + Description\n\nThis feature is not available inside Telegram chat. We prepared ContentMaker Studio for you.\n\nTap the button below to create content.",
        },
        "ru": {
            "analysis": "🎬 AI-анализ видео\n\nЭта функция недоступна в чате Telegram. Мы подготовили для вас ContentMaker Studio.\n\nНажмите кнопку ниже, чтобы открыть Studio.",
            "advisor": "🤖 AI-чат\n\nЭта функция недоступна в чате Telegram. Мы подготовили для вас ContentMaker Studio.\n\nНажмите кнопку ниже, чтобы общаться с ИИ в Studio.",
            "seo": "✨ SEO Studio\n\nSEO-инструменты недоступны в чате Telegram. Мы подготовили для вас ContentMaker Studio.\n\nНажмите кнопку ниже, чтобы создать SEO-контент.",
            "hashtags": "🏷️ Хэштеги + описание\n\nЭта функция недоступна в чате Telegram. Мы подготовили для вас ContentMaker Studio.\n\nНажмите кнопку ниже, чтобы создать контент.",
        },
    }
    return messages.get(language, messages["uz"])[feature]


@router.message(F.text)
async def menu_router(message: Message, state: FSMContext) -> None:
    if db is None or message.from_user is None or message.text is None:
        return
    language = await get_language(message.from_user.id)
    labels = MENU_LABELS[language]
    actions = dict(zip(labels, ("video", "analysis", "hashtags", "seo", "plans", "referral", "settings", "help", "advisor")))
    action = actions.get(message.text)
    if action is None:
        await show_chat_panel(message, message.from_user.id, TEXTS[language]["unknown"], reply_markup=main_menu(language))
        return
    if action in {"hashtags", "seo", "analysis", "advisor"}:
        await state.clear()
        await show_chat_panel(
            message,
            message.from_user.id,
            studio_redirect_text(language, action),
            reply_markup=studio_launch_keyboard(),
        )
        return
    if action == "video":
        await state.set_state(DownloaderStates.waiting_for_url)
        await show_chat_panel(message, message.from_user.id, TEXTS[language]["video"], reply_markup=main_menu(language))
        return
    if action == "analysis":
        await state.set_state(AnalysisStates.waiting_for_video)
        await show_chat_panel(message, message.from_user.id, TEXTS[language]["analysis"], reply_markup=studio_launch_keyboard())
        return
    if action == "plans":
        await show_subscriptions(message)
        return
    if action == "referral":
        await referral_info(message, message.bot)
        return
    if action == "advisor":
        await state.clear()
        if not await can_use_advisor(message.from_user.id):
            await show_chat_panel(
                message, message.from_user.id,
                "🔒 «AI bilan maslahat» faqat faol Creator va Ultimate obunachilari uchun mavjud. Tarifni ko‘rish: /subscribe",
                reply_markup=studio_launch_keyboard(),
            )
            return
        await state.set_state(AdvisorStates.active)
        await state.update_data(advisor_expires_at=time.time() + 15 * 60, advisor_history=[])
        await show_chat_panel(
            message, message.from_user.id,
            "🤖 ContentMaker AI bilan suhbat boshlandi!\n\n"
            "Savolingizni bering. Men tavsiyalarga chiqish imkoniyatini oshirish "
            "va hashtaglarni to‘g‘ri tanlash bo‘yicha maslahat beraman.\n\n"
            "⏳ Suhbat vaqti: 15 daqiqa.",
            reply_markup=studio_launch_keyboard(),
        )
        return
    if action == "settings":
        await show_chat_panel(message, message.from_user.id, "⚙️ Sozlamalar:", reply_markup=settings_keyboard())
        return
    await show_chat_panel(message, message.from_user.id, TEXTS[language][action], reply_markup=main_menu(language))


@router.message()
async def other_messages(message: Message) -> None:
    language = await get_language(message.from_user.id) if message.from_user else "uz"
    if message.video or message.document:
        await message.answer(TEXTS[language]["video"])
    else:
        await message.answer(TEXTS[language]["unknown"], reply_markup=main_menu(language))


async def main() -> None:
    global db
    settings.validate_for_bot()
    logging.basicConfig(
        level=getattr(logging, settings.log_level, logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    global ACTIVE_BOT
    db = Database(settings.supabase_url, settings.supabase_service_role_key)
    bot = Bot(token=settings.bot_token)
    ACTIVE_BOT = bot
    await bot.set_chat_menu_button(
        menu_button=MenuButtonWebApp(
            text="ContentMaker Studio",
            web_app=WebAppInfo(url=settings.miniapp_url),
        )
    )
    await bot.set_my_commands([
        BotCommand(command="start", description="Botni ishga tushirish"),
        BotCommand(command="subscribe", description="Obuna tariflarini ko‘rish"),
        BotCommand(command="tarifim", description="Tarifimni ko‘rish"),
        BotCommand(command="language", description="Tilni o‘zgartirish"),
        BotCommand(command="cancel", description="Joriy amalni bekor qilish"),
        BotCommand(command="paysupport", description="To‘lov bo‘yicha yordam"),
        BotCommand(command="terms", description="Obuna va to‘lov shartlari"),
    ])
    dispatcher = Dispatcher(storage=MemoryStorage())
    dispatcher.include_router(router)

    # Run the Mini App HTTP API beside the existing polling bot in one host process.
    import uvicorn
    from bot.api import create_app

    api_port = int(os.getenv("PORT", "8000"))
    api_host = os.getenv("API_HOST", "0.0.0.0")
    api_app = create_app(
        db,
        settings,
        advisor_system_prompt=advisor_system_prompt,
        can_use_advisor=can_use_advisor,
        can_use_ai=can_use_ai,
        get_ai_entitlement=get_ai_entitlement,
        record_ai_use=record_ai_use,
    )
    api_server = uvicorn.Server(
        uvicorn.Config(
            api_app,
            host=api_host,
            port=api_port,
            log_level=settings.log_level.lower(),
            access_log=False,
        )
    )
    api_task = asyncio.create_task(api_server.serve(), name="contentmaker-api")
    logger.info("Content Maker bot and API are starting (API port %s)", api_port)
    try:
        await dispatcher.start_polling(bot)
    finally:
        api_server.should_exit = True
        await api_task
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
