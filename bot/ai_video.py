from __future__ import annotations

import time

from google import genai


PROMPTS = {
    "uz": """Sen ContentMaker'ning qisqa video tahlilchisisan. Videoni sinchiklab ko‘r va faqat eng muhim, amaliy xulosalarni yoz.
Javob o‘zbek tilida, telefon ekranida o‘qishga qulay bo‘lsin: 100–150 so‘zdan oshirma, qisqa satrlar va ixcham punktlardan foydalan. Uzun kirish, ortiqcha izoh, takror va jadval yozma.

🎬 VIDEO
Videoning mavzusini 1 jumlada ayt.

🎯 HOOK
Birinchi 3 soniya kuchlimi? 1 qisqa sabab.

✅ YAXSHI TOMONI
Eng kuchli 1–2 jihat.

⚠️ TUZATISH
Eng muhim 1–2 kamchilik.

💡 TAVSIYA
Natijani yaxshilaydigan eng muhim 2–3 aniq qadam.

📊 BAHO
Hook, tasvir, montaj, ritm va auditoriyaga moslik — har biri 20 balldan. Har birini bitta qisqa qatorda ko‘rsat va jami /100 ni hisobla. Vizual progress-bar yoki uzun izoh kerak emas.

Qoidalar: videoda ko‘rinmagan narsani to‘qima. Noaniq bo‘lsa, taxmin ekanini ayt. Ovoz bo‘lmasa, qayd et. Ko‘rishlar yoki viral bo‘lishni kafolatlama. Bir fikrni takrorlama.""",
    "en": """You are ContentMaker's short-form video analyst. Inspect the video and give only the most useful, actionable findings.
Write in concise English, optimized for a phone screen. Maximum 100–150 words. Use short lines and compact bullets. No long intro, filler, repetition, or tables.

🎬 VIDEO
Describe the topic in one sentence.

🎯 HOOK
Is the first 3 seconds effective? Give one brief reason.

✅ STRENGTH
Name the 1–2 strongest points.

⚠️ FIX
Name the 1–2 most important weaknesses.

💡 NEXT STEPS
Give 2–3 specific improvements.

📊 SCORE
Rate Hook, visuals, editing, pacing, and audience fit out of 20 each. Show each on one short line and calculate the total /100. No progress bars or lengthy explanations.

Rules: never invent unseen details. Mark uncertain observations as assumptions. Mention missing audio. Never guarantee views or virality. Do not repeat ideas.""",
    "ru": """Ты — аналитик коротких видео ContentMaker. Внимательно изучи ролик и дай только самые важные и полезные выводы.
Пиши кратко, удобно для чтения с телефона. Не более 100–150 слов. Короткие строки и компактные пункты. Без длинного вступления, воды, повторов и таблиц.

🎬 ВИДЕО
Опиши тему одним предложением.

🎯 HOOK
Удерживают ли первые 3 секунды? Одна короткая причина.

✅ СИЛЬНОЕ
Назови 1–2 лучших стороны.

⚠️ ИСПРАВИТЬ
Назови 1–2 главных недостатка.

💡 СОВЕТЫ
Дай 2–3 конкретных шага для улучшения.

📊 ОЦЕНКА
Оцени Hook, картинку, монтаж, темп и соответствие аудитории — каждый критерий из 20. Каждый покажи одной короткой строкой, затем посчитай итог из 100. Без шкал-прогрессбаров и длинных пояснений.

Правила: не выдумывай невидимые детали. Неуверенные выводы помечай как предположения. Укажи, если нет звука. Не обещай просмотры или вирусность. Не повторяй мысли."""
}


def _is_temporary_model_error(error: Exception) -> bool:
    """Return True only for transient Gemini/API availability or quota errors."""
    code = getattr(error, "code", None)
    if code is None:
        code = getattr(error, "status_code", None)
    try:
        if int(code) in {429, 500, 502, 503, 504}:
            return True
    except (TypeError, ValueError):
        pass

    message = str(error).upper()
    return any(marker in message for marker in (
        "UNAVAILABLE", "RESOURCE_EXHAUSTED", "TOO MANY REQUESTS",
        "HIGH DEMAND", "INTERNAL SERVER ERROR", "BAD GATEWAY",
        "GATEWAY TIMEOUT", "SERVICE UNAVAILABLE",
    ))


def _generate_with_fallback(
    client: genai.Client,
    uploaded: object,
    prompt: str,
    primary_model: str,
    fallback_model: str,
) -> str:
    """Retry the primary once, then use the configured fallback for transient failures."""
    models = [primary_model]
    if fallback_model and fallback_model != primary_model:
        models.append(fallback_model)

    for index, model_name in enumerate(models):
        attempts = 2 if index == 0 else 1
        for attempt in range(attempts):
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=[uploaded, prompt],
                )
                result = (response.text or "").strip()
                if not result:
                    raise RuntimeError("Gemini returned an empty analysis")
                return result
            except Exception as exc:
                if not _is_temporary_model_error(exc):
                    raise
                if attempt + 1 < attempts:
                    time.sleep(5)
                    continue
                if index + 1 >= len(models):
                    raise
    raise RuntimeError("No Gemini model was configured")


def analyze_video(
    path: str,
    mime_type: str,
    language: str,
    api_key: str,
    model: str,
    fallback_model: str = "gemini-2.5-flash-lite",
) -> str:
    """Upload a Telegram video to Gemini, wait for processing, then analyze it."""
    client = genai.Client(api_key=api_key)
    uploaded = None
    try:
        uploaded = client.files.upload(file=path, config={"mime_type": mime_type})
        deadline = time.monotonic() + 180
        while True:
            state = getattr(uploaded, "state", None)
            state_name = getattr(state, "name", str(state)).upper() if state else ""
            if state_name == "ACTIVE":
                break
            if state_name == "FAILED":
                raise RuntimeError("Gemini could not process the uploaded video")
            if time.monotonic() >= deadline:
                raise TimeoutError("Gemini video processing timed out")
            time.sleep(5)
            uploaded = client.files.get(name=uploaded.name)

        return _generate_with_fallback(
            client=client,
            uploaded=uploaded,
            prompt=PROMPTS.get(language, PROMPTS["uz"]),
            primary_model=model,
            fallback_model=fallback_model,
        )
    finally:
        if uploaded is not None:
            try:
                client.files.delete(name=uploaded.name)
            except Exception:
                # Gemini automatically expires uploaded files; cleanup failure is non-fatal.
                pass
        client.close()
