from __future__ import annotations

from google import genai


PLATFORMS = {
    "instagram": "Instagram",
    "youtube": "YouTube",
    "tiktok": "TikTok",
    "pinterest": "Pinterest",
}


def generate_seo_content(topic: str, platform: str, language: str, api_key: str, model: str) -> str:
    if platform not in PLATFORMS:
        raise ValueError("Unsupported SEO platform")
    if language not in {"uz", "en", "ru"}:
        raise ValueError("Unsupported output language")
    topic = topic.strip()
    if not topic or len(topic) > 2000:
        raise ValueError("Topic must contain 1–2000 characters")

    language_names = {"uz": "Uzbek", "en": "English", "ru": "Russian"}
    platform_instructions = {
        "instagram": "Create an Instagram SEO caption, 8 searchable keywords, and 5 relevant hashtags.",
        "youtube": "Create a searchable YouTube title (max 70 characters), a concise description, 10 tags, and 5 target keywords.",
        "tiktok": "Create a concise TikTok caption, 8 searchable keywords, and 5 relevant hashtags.",
        "pinterest": "Create an SEO-friendly Pin title (max 100 characters), a useful description, and 8 search keywords.",
    }
    prompt = f"""You are ContentMaker, a practical social media SEO specialist.
Platform: {PLATFORMS[platform]}
Topic: {topic}
Output language: {language_names[language]}

{platform_instructions[platform]}

Rules:
- Use only the selected output language, except platform names and standard hashtags.
- Put each requested item under a short clear heading.
- Use natural search phrases, not keyword stuffing.
- Do not invent facts about the video.
- Keep the entire answer under 140 words.
- Do not promise rankings, views, or virality.
- Do not mention AI or ContentMaker.

Return only the ready-to-use SEO content."""
    client = genai.Client(api_key=api_key)
    try:
        response = client.models.generate_content(model=model, contents=prompt)
        result = (response.text or "").strip()
        if not result:
            raise RuntimeError("The SEO generator returned an empty response.")
        return result[:5000]
    finally:
        client.close()
