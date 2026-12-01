import os

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    WebAppInfo,
)

MINIAPP_URL = os.getenv(
    "MINIAPP_URL", "https://content-maker-bot-steel.vercel.app"
).strip()

LANGUAGE_KEYBOARD = InlineKeyboardMarkup(inline_keyboard=[
    [
        InlineKeyboardButton(text="🇺🇿 O‘zbekcha", callback_data="lang:uz"),
        InlineKeyboardButton(text="🇬🇧 English", callback_data="lang:en"),
        InlineKeyboardButton(text="🇷🇺 Русский", callback_data="lang:ru"),
    ],
    [
        InlineKeyboardButton(
            text="🚀 ContentMaker Studio",
            web_app=WebAppInfo(url=MINIAPP_URL),
        )
    ],
])

MENU_LABELS = {
    "uz": ["🎁 Video yuklash", "🎬 AI video tahlili", "❄️ Hashtag + Description", "✨ SEO", "💎 Obunalar", "👥 Referral", "⚙️ Sozlamalar", "🧤 Yordam", "🤖 AI bilan maslahat"],
    "en": ["🎁 Download video", "🎬 AI video analysis", "❄️ Hashtag + Description", "✨ SEO", "💎 Plans", "👥 Referral", "⚙️ Settings", "🧤 Help", "🤖 AI Advisor"],
    "ru": ["🎁 Скачать видео", "🎬 AI-анализ видео", "❄️ Хэштеги + описание", "✨ SEO", "💎 Подписка", "👥 Рефералы", "⚙️ Настройки", "🧤 Помощь", "🤖 AI-консультант"],
}


def main_menu(language: str) -> ReplyKeyboardMarkup:
    labels = MENU_LABELS.get(language, MENU_LABELS["uz"])
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=labels[0]), KeyboardButton(text=labels[1])],
            [KeyboardButton(text=labels[2]), KeyboardButton(text=labels[3])],
            [KeyboardButton(text=labels[4]), KeyboardButton(text=labels[5])],
            [KeyboardButton(text=labels[6]), KeyboardButton(text=labels[7])],
            [KeyboardButton(text=labels[8])],
            [KeyboardButton(text="🚀 ContentMaker Studio", web_app=WebAppInfo(url=MINIAPP_URL))],
        ],
        resize_keyboard=True,
        input_field_placeholder={
            "uz": "🎄 Bayramona kontent uchun bo‘limni tanlang",
            "en": "🎄 Choose your festive content tool",
            "ru": "🎄 Выберите праздничный раздел",
        }.get(language, "👇 Kerakli bo‘limni tanlang"),
    )
