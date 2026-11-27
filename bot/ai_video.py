from __future__ import annotations

import time

from google import genai


PROMPTS = {
    "uz": (
        "Sen professional short-form video strategisan. Videoni diqqat bilan tahlil qil va "
        "hisobotni sodda, ravon, tushunarli o‘zbek tilida yoz. Javobni aynan quyidagi tartibda "
        "ber va har bo‘limni mos emoji bilan boshlagin. Telegram uchun qulay format ishlat: "
        "qisqa sarlavhalar, ixcham paragraflar va punktlar. Markdown bold ishlatishing mumkin, "
        "ammo jadval ishlatma. Kirish qismi yoki sarlavhani hech qachon tashlab ketma.

"
        "🎬 VIDEO TAHLILI
"
        "📌 1. Video haqida — mazmuni va asosiy g‘oyasini 2-3 gapda tushuntir.
"
        "🎯 2. Boshlanish (Hook) — dastlabki 3 soniya tomoshabinni ushlab qoladimi?
"
        "🎞️ 3. Sahna va ritm — muhim sahnalar, davomiylik va temp.
"
        "🎨 4. Tasvir va montaj — yorug‘lik, aniqlik, kompozitsiya, kesishlar va dinamika.
"
        "💪 5. Kuchli tomonlar — eng yaxshi 2-4 jihat.
"
        "⚠️ 6. Yaxshilash kerak — eng muhim kamchiliklar, muloyim va aniq izoh bilan.
"
        "💡 7. Amaliy tavsiyalar — bajarish oson bo‘lgan eng muhim 3-5 qadam.
"
        "📱 8. Platformalar — Instagram Reels, YouTube Shorts va TikTok uchun alohida, "
        "qisqa tavsiya.
"
        "📊 9. Yakuniy baho — Hook, video sifati, montaj, tomoshabin qiziqishi va auditoriyaga "
        "moslik mezonlarini har birini 20 balldan bahola. Jami 100 ball bo‘lsin. Har bir ballga "
        "bir jumladan izoh ber.
"
        "✅ 10. Xulosa — videoning holati va eng muhim keyingi qadamni 1-2 gapda ayt.

"
        "Muhim qoidalar: jami ball mezonlar yig‘indisiga teng bo‘lsin. Videoda ko‘rinmagan "
        "narsalarni bor deb aytma; noaniq fikrni taxmin deb belgilagin. Ovoz yo‘q bo‘lsa, "
        "shuni aniq ayt. Hashtaglarni faqat video mazmuniga mos bo‘lsa tavsiya qil. "
        "Viral bo‘lishni yoki ko‘rishlar sonini kafolatlama. Bir xil fikrni takrorlama."
    ),
    "en": (
        "You are a professional short-form video strategist. Analyze the video and write a "
        "simple, clear, practical report in English. Use this exact order, with a relevant emoji "
        "at each heading. Format for Telegram with short paragraphs and bullet points; do not "
        "use tables. Never omit the report title.

"
        "🎬 VIDEO ANALYSIS
"
        "📌 1. Video overview — explain the topic and main idea in 2-3 sentences.
"
        "🎯 2. Hook — does the first 3 seconds hold attention?
"
        "🎞️ 3. Scenes and pacing — key scenes, duration and rhythm.
"
        "🎨 4. Visuals and editing — clarity, lighting, composition, cuts and motion.
"
        "💪 5. Strengths — list 2-4 strong points.
"
        "⚠️ 6. Areas to improve — explain the main weaknesses clearly and constructively.
"
        "💡 7. Actionable tips — give 3-5 practical steps.
"
        "📱 8. Platform tips — separate concise advice for Instagram Reels, YouTube Shorts "
        "and TikTok.
"
        "📊 9. Final score — score Hook, video quality, editing, engagement potential and "
        "audience fit out of 20 each. Total must equal 100. Briefly explain each score.
"
        "✅ 10. Summary — give the overall verdict and the single most important next step.

"
        "Rules: the total must equal the category scores. Do not invent unseen details; label "
        "uncertain observations as assumptions. If the video has no audio, say so. Suggest "
        "hashtags only when relevant. Never guarantee virality or views. Avoid repetition."
    ),
    "ru": (
        "Ты профессиональный стратег коротких видео. Проанализируй видео и составь простой, "
        "понятный и полезный отчёт на русском языке. Соблюдай порядок ниже, добавляй подходящий "
        "эмодзи к каждому заголовку. Используй короткие абзацы и списки, не используй таблицы. "
        "Не пропускай заголовок отчёта.

"
        "🎬 АНАЛИЗ ВИДЕО
"
        "📌 1. О видео — тема и основная идея в 2-3 предложениях.
"
        "🎯 2. Начало (Hook) — удерживают ли первые 3 секунды внимание?
"
        "🎞️ 3. Сцены и темп — ключевые сцены, длительность и ритм.
"
        "🎨 4. Картинка и монтаж — чёткость, свет, композиция, склейки и динамика.
"
        "💪 5. Сильные стороны — 2-4 преимущества.
"
        "⚠️ 6. Что улучшить — главные недостатки с понятными объяснениями.
"
        "💡 7. Практические советы — 3-5 конкретных шагов.
"
        "📱 8. Советы для платформ — отдельно Instagram Reels, YouTube Shorts и TikTok.
"
        "📊 9. Итоговая оценка — Hook, качество видео, монтаж, вовлечение и соответствие "
        "аудитории: каждый критерий из 20, сумма из 100. Кратко объясни баллы.
"
        "✅ 10. Вывод — общий вердикт и самый важный следующий шаг.

"
        "Правила: сумма должна совпадать с баллами по критериям. Не выдумывай невидимые детали; "
        "неуверенные наблюдения помечай как предположения. Если звука нет, укажи это. "
        "Не обещай вирусность или просмотры. Не повторяй одну мысль."
    ),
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
