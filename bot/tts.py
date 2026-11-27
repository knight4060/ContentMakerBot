from __future__ import annotations

import re
import unicodedata

from google import genai
from google.genai import types


TTS_MODEL = "gemini-3.8-flash-lite-tts"
TTS_VOICE = "Kore"

_LANGUAGE_INSTRUCTIONS = {
    "uz": "Speak naturally in Uzbek. Use a clear, friendly narrator voice and pronounce Uzbek words carefully.",
    "en": "Speak naturally in English. Use a clear, friendly narrator voice.",
    "ru": "Speak naturally in Russian. Use a clear, friendly narrator voice.",
}


def clean_text_for_speech(text: str) -> str:
    """Remove Markdown, decorative emoji and visual score bars before narration."""
    text = re.sub(r"\*\*(.*?)\*\*", r"\1", text, flags=re.DOTALL)
    text = re.sub(r"(?<!\w)[*_`#]+|[*_`]+", "", text)
    text = re.sub(r"[🟩⬜⭐🌟🎬🎯🎞️🎨💪⚠️💡📱📊🏆✅📌🎄❄️🎁🧤📥🔎🏷️]", " ", text)
    text = re.sub(r"(?m)^\s*[-•▪️]+\s*", "", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    cleaned_lines = []
    for line in text.splitlines():
        chars = []
        for char in line:
            if unicodedata.category(char) == 'So' or char in {'\ufe0f', '\u200d'}:
                continue
            chars.append(char)
        cleaned_lines.append("".join(chars))
    return "\n".join(cleaned_lines).strip()


def synthesize_speech(text: str, language: str, api_key: str) -> bytes:
    """Generate a WAV narration using the Gemini Flash-Lite TTS model."""
    spoken_text = clean_text_for_speech(text)
    if not spoken_text:
        raise ValueError("There is no readable text to narrate.")
    if len(spoken_text) > 12000:
        raise ValueError("The report is too long to narrate in one audio request.")

    client = genai.Client(api_key=api_key)
    try:
        response = client.models.generate_content(
            model=TTS_MODEL,
            contents=(
                _LANGUAGE_INSTRUCTIONS.get(language, _LANGUAGE_INSTRUCTIONS['uz'])
                + "\nRead the following report faithfully. Do not summarize or add commentary.\n\n"
                + spoken_text
            ),
            config=types.GenerateContentConfig(
                response_modalities=["AUDIO"],
                speech_config=types.SpeechConfig(
                    voice_config=types.VoiceConfig(
                        prebuilt_voice_config=types.PrebuiltVoiceConfig(
                            voice_name=TTS_VOICE
                        )
                    )
                ),
            ),
        )
        for part in response.parts or []:
            if part.inline_data and part.inline_data.data:
                return bytes(part.inline_data.data)
        raise RuntimeError("Gemini TTS returned no audio data.")
    finally:
        client.close()