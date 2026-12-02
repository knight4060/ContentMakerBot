from __future__ import annotations

from google import genai
import json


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


VIDEO_CONTENT_PLATFORMS = {
    "youtube": "YouTube",
    "instagram": "Instagram",
    "tiktok": "TikTok",
    "facebook": "Facebook",
    "pinterest": "Pinterest",
}


def generate_video_platform_content(
    video_analysis: str,
    platforms: list[str],
    language: str,
    api_key: str,
    model: str,
) -> dict[str, dict[str, object]]:
    """Create platform-specific social copy from an existing video analysis."""
    if language not in {"uz", "en", "ru"}:
        raise ValueError("Unsupported output language")
    selected = list(dict.fromkeys(platforms))
    if not selected or any(platform not in VIDEO_CONTENT_PLATFORMS for platform in selected):
        raise ValueError("Unsupported platform selection")
    analysis = video_analysis.strip()
    if not analysis or len(analysis) > 12000:
        raise ValueError("Video analysis must contain 1–12000 characters")

    language_names = {"uz": "Uzbek", "en": "English", "ru": "Russian"}
    platform_list = ", ".join(VIDEO_CONTENT_PLATFORMS[item] for item in selected)
    prompt = f"""You are ContentMaker, an expert social media copywriter.
Use only the video analysis below as factual source material. Never invent scenes, products, claims, links, or offers.
Output language: {language_names[language]} only.
Platforms to generate for: {platform_list}

VIDEO ANALYSIS:
{analysis}

For each requested platform, create:
- title: a platform-appropriate title or hook (for Instagram/TikTok use a short hook; for YouTube and Pinterest make it searchable; for Facebook make it clear and engaging).
- description: a natural platform-appropriate description with a useful call to action when suitable.
- hashtags: exactly 5 relevant hashtags, each starting with #, no spam or generic unrelated tags.
- keywords: 3–5 concise search keywords/phrases.

Return only valid JSON in this exact shape, with keys only for the requested platforms:
{{
  "youtube": {{"title": "...", "description": "...", "hashtags": ["#one", "#two", "#three", "#four", "#five"], "keywords": ["..."]}}
}}
Do not include markdown fences or explanatory text. Never guarantee views or virality."""
    client = genai.Client(api_key=api_key)
    try:
        response = client.models.generate_content(model=model, contents=prompt)
        raw = (response.text or "").strip()
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[-1]
            if raw.endswith("```"):
                raw = raw[:-3].strip()
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise RuntimeError("The video content generator returned an invalid JSON object.")

        results: dict[str, dict[str, object]] = {}
        for platform in selected:
            item = payload.get(platform)
            if not isinstance(item, dict):
                raise RuntimeError(f"Missing generated content for {platform}.")
            title = str(item.get("title", "")).strip()
            description = str(item.get("description", "")).strip()
            raw_tags = item.get("hashtags", [])
            raw_keywords = item.get("keywords", [])
            if isinstance(raw_tags, str):
                raw_tags = raw_tags.split()
            if isinstance(raw_keywords, str):
                raw_keywords = [word.strip() for word in raw_keywords.split(",")]
            hashtags = [
                tag if tag.startswith("#") else f"#{tag.lstrip('#')}"
                for tag in raw_tags if isinstance(tag, str) and tag.strip()
            ][:5]
            keywords = [
                word.strip() for word in raw_keywords
                if isinstance(word, str) and word.strip()
            ][:5]
            if not title or not description or len(hashtags) != 5 or len(keywords) < 3:
                raise RuntimeError(f"The generated content for {platform} is incomplete.")
            results[platform] = {
                "title": title[:180],
                "description": description[:2500],
                "hashtags": hashtags,
                "keywords": keywords,
            }
        return results
    finally:
        client.close()
