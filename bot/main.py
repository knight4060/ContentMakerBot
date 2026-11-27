from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, Message

from bot.config import settings
from bot.database import Database
from bot.keyboards import LANGUAGE_KEYBOARD, MENU_LABELS, main_menu

router = Router()
db: Database | None = None

TEXTS = {
    "uz": {
        "choose": "Tilni tanlang:",
        "welcome": "Content Maker botiga xush kelibsiz! Kerakli bo‘limni tanlang.",
        "saved": "Til saqlandi. Kerakli bo‘limni tanlang.",
        "video": "Video yuklash bo‘limi keyingi bosqichda ulanadi. Hozircha video yoki havola yuborishingiz mumkin.",
        "analysis": "AI video tahlili Gemini orqali keyingi bosqichda ulanadi.",
        "hashtags": "Hashtag + Description generatori keyingi bosqichda ulanadi.",
        "seo": "SEO vositalari keyingi bosqichda ulanadi.",
        "settings": "Tilni o‘zgartirish uchun /language buyrug‘ini yuboring.",
        "help": "Yordam: /start — boshlash, /language — tilni tanlash.",
        "unknown": "Menyudagi bo‘limlardan birini tanlang.",
        "error": "Xatolik yuz berdi. Birozdan so‘ng qayta urinib ko‘ring.",
    },
    "en": {
        "choose": "Choose your language:",
        "welcome": "Welcome to Content Maker! Choose a section.",
        "saved": "Language saved. Choose a section.",
        "video": "The video downloader will be connected in the next step. You can send a video or link for now.",
        "analysis": "Gemini-powered video analysis will be connected in the next step.",
        "hashtags": "The Hashtag + Description generator will be connected in the next step.",
        "seo": "SEO tools will be connected in the next step.",
        "settings": "Send /language to change your language.",
        "help": "Help: /start — start, /language — choose a language.",
        "unknown": "Please choose a section from the menu.",
        "error": "Something went wrong. Please try again shortly.",
    },
    "ru": {
        "choose": "Выберите язык:",
        "welcome": "Добро пожаловать в Content Maker! Выберите раздел.",
        "saved": "Язык сохранён. Выберите раздел.",
        "video": "Загрузчик видео будет подключён на следующем этапе. Пока отправьте видео или ссылку.",
        "analysis": "AI-анализ видео с Gemini будет подключён на следующем этапе.",
        "hashtags": "Генератор хэштегов и описаний будет подключён на следующем этапе.",
        "seo": "SEO-инструменты будут подключены на следующем этапе.",
        "settings": "Отправьте /language, чтобы изменить язык.",
        "help": "Помощь: /start — запуск, /language — выбор языка.",
        "unknown": "Выберите раздел из меню.",
        "error": "Произошла ошибка. Попробуйте позже.",
    },
}


@router.message(CommandStart())
async def start(message: Message) -> None:
    if db is None or message.from_user is None:
        return
    user = message.from_user
    await db.upsert_user(user.id, user.username, user.first_name)
    await message.answer(TEXTS["uz"]["choose"], reply_markup=LANGUAGE_KEYBOARD)


@router.message(Command("language"))
async def choose_language(message: Message) -> None:
    await message.answer(TEXTS["uz"]["choose"], reply_markup=LANGUAGE_KEYBOARD)


@router.callback_query(F.data.startswith("lang:"))
async def save_language(callback: CallbackQuery) -> None:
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
    if callback.message:
        await callback.message.answer(TEXTS[language]["saved"], reply_markup=main_menu(language))
    await callback.answer()


@router.message(F.text)
async def menu_router(message: Message) -> None:
    if db is None or message.from_user is None or message.text is None:
        return
    language = await db.get_language(message.from_user.id)
    labels = MENU_LABELS[language]
    actions = dict(zip(labels, ("video", "analysis", "hashtags", "seo", "settings", "help")))
    action = actions.get(message.text)
    if action is None:
        await message.answer(TEXTS[language]["unknown"], reply_markup=main_menu(language))
        return
    await message.answer(TEXTS[language][action], reply_markup=main_menu(language))


@router.message()
async def other_messages(message: Message) -> None:
    if db is None:
        return
    language = await db.get_language(message.from_user.id) if message.from_user else "uz"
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
    db = Database(settings.supabase_url, settings.supabase_service_role_key)
    bot = Bot(token=settings.bot_token)
    dispatcher = Dispatcher()
    dispatcher.include_router(router)
    logging.info("Content Maker bot is starting")
    try:
        await dispatcher.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
