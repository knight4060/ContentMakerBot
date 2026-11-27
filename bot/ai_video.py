from __future__ import annotations

import time

from google import genai


PROMPTS = {
    "uz": (
        "Sen professional short-form video strategisan. Videoni tahlil qil va o‘zbek tilida "
        "aniq, foydali hisobot yoz. Quyidagi bo‘limlardan foydalan: 1) Video mazmuni va mavzusi; "
        "2) Birinchi 3 soniyadagi hook; 3) Kadrlar va sahnalar; 4) Montaj, ritm va vizual sifat; "
        "5) Auditoriya va platformaga moslik; 6) Kuchli tomonlar; 7) Kamchiliklar; "
        "8) Aniq yaxshilash tavsiyalari; 9) Instagram Reels, YouTube Shorts va TikTok uchun "
        "alohida tavsiyalar; 10) Yakuniy baho 100 balldan. Baho hook, video sifati, montaj, "
        "engagement salohiyati va auditoriyaga moslikni hisobga olsin. Har bir mezon uchun "
        "ball va qisqa izoh ber. Viral bo‘lishni kafolatlama. Videoda ko‘rinmagan narsalarni "
        "bor deb aytma; noaniq joylarni taxmin sifatida belgilagin."
    ),
    "en": (
        "You are a professional short-form video strategist. Analyze the video and write a "
        "clear, useful report in English. Include: topic and summary; first-three-second hook; "
        "scenes and pacing; editing and visual quality; audience/platform fit; strengths; "
        "weaknesses; actionable improvements; separate tips for Instagram Reels, YouTube Shorts "
        "and TikTok; and a final score out of 100. Score hook, video quality, editing, engagement "
        "potential and audience fit with brief explanations. Never guarantee virality. Do not "
        "claim details that are not visible; label uncertain observations as assumptions."
    ),
    "ru": (
        "Ты профессиональный стратег коротких видео. Проанализируй видео и составь полезный "
        "отчёт на русском языке: тема и краткое содержание; hook первых трёх секунд; сцены и "
        "темп; монтаж и визуальное качество; соответствие аудитории и платформам; сильные и "
        "слабые стороны; конкретные улучшения; отдельные советы для Instagram Reels, YouTube "
        "Shorts и TikTok; итоговая оценка из 100. Оцени hook, качество видео, монтаж, потенциал "
        "вовлечения и соответствие аудитории. Не обещай вирусность. Не выдумывай невидимые детали."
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
