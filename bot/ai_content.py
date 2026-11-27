from __future__ import annotations

from google import genai


PLATFORM_NAMES = {
    "instagram": "Instagram Reels",
    "youtube": "YouTube Shorts",
    "tiktok": "TikTok",
}


def generate_caption_and_hashtags(
    topic: str,
    platform: str,
    language: str,
    api_key: str,
    model: str,
) -> tuple[str, str]:
    """Generate a concise caption and relevant hashtags for a social platform."""
    if platform not in PLATFORM_NAMES:
        raise ValueError("Unsupported platform")
    if language not in {"uz", "en", "ru"}:
        raise ValueError("Unsupported output language")
    topic = topic.strip()
    if not topic or len(topic) > 2000:
        raise ValueError("Topic must contain 1–2000 characters")

    language_names = {"uz": "Uzbek", "en": "English", "ru": "Russian"}
    prompt = f"""You are ContentMaker, a concise social media copywriter.
Platform: {PLATFORM_NAMES[platform]}
Output language: {language_names[language]}
Video/topic details: {topic}

Create:
1. One natural, engaging caption, maximum 160 characters.
2. Exactly 5 relevant hashtags. Use platform-appropriate hashtags, avoid generic spam tags, and do not promise virality.

Return exactly these two lines and nothing else:
CAPTION: <caption>
HASHTAGS: <five hashtags separated by spaces>

Use {language_names[language]} only. Do not mention AI or ContentMaker in the output."""
    client = genai.Client(api_key=api_key)
    try:
        response = client.models.generate_content(model=model, contents=prompt)
        raw = (response.text or "").strip()
        caption = ""
        hashtags = ""
        for line in raw.splitlines():
            normalized = line.strip()
            if normalized.upper().startswith("CAPTION:"):
                caption = normalized.split(":", 1)[1].strip()
            elif normalized.upper().startswith("HASHTAGS:"):
                hashtags = normalized.split(":", 1)[1].strip()
        if not caption or not hashtags:
            raise RuntimeError("The content generator returned an invalid format.")
        tags = [tag for tag in hashtags.split() if tag.startswith("#")]
        if len(tags) != 5:
            raise RuntimeError("The content generator did not return exactly five hashtags.")
        return caption[:160], " ".join(tags[:5])
    finally:
        client.close()
