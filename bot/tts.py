from __future__ import annotations

import re
import unicodedata
import os
import subprocess
import tempfile

import imageio_ffmpeg

from google import genai
from google.genai import types


TTS_MODEL = "gemini-3.8-flash-lite-tts"
TTS_VOICE = "Puck"

_LANGUAGE_INSTRUCTIONS = {
    "uz": "Speak in Uzbek with a cheerful, energetic, upbeat adult male narrator voice. Sound warm, lively, confident, and natural. Pronounce Uzbek words clearly and carefully. Keep the same male voice throughout.",
    "en": "Speak in English with a cheerful, energetic, upbeat adult male narrator voice. Sound warm, lively, confident, and natural. Keep the same male voice throughout.",
    "ru": "Speak in Russian with a cheerful, energetic, upbeat adult male narrator voice. Sound warm, lively, confident, and natural. Keep the same male voice throughout.",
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
    """Generate a Telegram-ready MP3 narration using Gemini Flash-Lite TTS."""
    spoken_text = clean_text_for_speech(text)
    if not spoken_text:
        raise ValueError("There is no readable text to narrate.")
    if len(spoken_text) > 12000:
        raise ValueError("The report is too long to narrate in one audio request.")

    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(api_version="v1beta"),
    )
    try:
        response = client.models.generate_content(
            model=TTS_MODEL,
            contents=[types.Content(
                role="user",
                parts=[types.Part(
                    text=spoken_text,
                    speech_metadata=types.SpeechMetadata(
                        style=_LANGUAGE_INSTRUCTIONS.get(language, _LANGUAGE_INSTRUCTIONS['uz'])
                    ),
                )],
            )],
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
        wav_data = None
        for part in response.parts or []:
            if part.inline_data and part.inline_data.data:
                wav_data = bytes(part.inline_data.data)
                break
        if not wav_data:
            raise RuntimeError("Gemini TTS returned no audio data.")
        with tempfile.TemporaryDirectory(prefix='contentmaker_tts_') as temp_dir:
            wav_path = os.path.join(temp_dir, 'report.wav')
            mp3_path = os.path.join(temp_dir, 'report.mp3')
            with open(wav_path, 'wb') as wav_file:
                wav_file.write(wav_data)
            subprocess.run(
                [imageio_ffmpeg.get_ffmpeg_exe(), '-y', '-i', wav_path, '-vn', '-codec:a', 'libmp3lame', '-b:a', '96k', mp3_path],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                timeout=90,
            )
            with open(mp3_path, 'rb') as mp3_file:
                return mp3_file.read()
    finally:
        client.close()