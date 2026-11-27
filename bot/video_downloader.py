from __future__ import annotations

import base64
import binascii
import ipaddress
import os
import shutil
import logging
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlparse

import yt_dlp
import imageio_ffmpeg

ALLOWED_HOSTS = {
    "youtube.com", "youtu.be", "instagram.com", "tiktok.com",
    "pinterest.com", "facebook.com", "fb.watch", "x.com",
    "twitter.com", "reddit.com", "v.redd.it",
}
MAX_DOWNLOAD_BYTES = 49 * 1024 * 1024
MAX_COOKIES_BYTES = 1024 * 1024
logger = logging.getLogger(__name__)


def validate_video_url(url: str) -> str:
    value = url.strip()
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Havola http yoki https bo‘lishi kerak.")
    if parsed.username or parsed.password:
        raise ValueError("Login/parolli havolalar qabul qilinmaydi.")
    host = parsed.hostname.lower().rstrip(".")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError("IP-manzil orqali yuklashga ruxsat yo‘q.")
    if not any(host == domain or host.endswith("." + domain) for domain in ALLOWED_HOSTS):
        raise ValueError("Bu platforma hozircha qo‘llab-quvvatlanmaydi.")
    return value


def _write_youtube_cookies(temp_dir: str) -> str | None:
    """Copy a Netscape cookies file into the per-download temporary directory."""
    configured_path = os.getenv("YOUTUBE_COOKIES_PATH", "").strip()
    candidates = [Path(configured_path)] if configured_path else [
        Path.cwd() / "www.youtube.com_cookies.txt",
        Path(__file__).resolve().parent.parent / "www.youtube.com_cookies.txt",
    ]
    source = next((candidate for candidate in candidates if candidate.is_file()), None)
    if source is None:
        # Retain support for the previous Base64 environment-variable setup.
        encoded = os.getenv("YOUTUBE_COOKIES_BASE64", "").strip()
        if not encoded:
            return None
        try:
            raw = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise RuntimeError("YOUTUBE_COOKIES_BASE64 noto‘g‘ri Base64 formatida.") from exc
    else:
        raw = source.read_bytes()

    if not raw or len(raw) > MAX_COOKIES_BYTES:
        raise RuntimeError("YouTube cookies fayli bo‘sh yoki 1 MB dan katta.")
    if not raw.startswith((b"# Netscape HTTP Cookie File", b"# HTTP Cookie File")):
        raise RuntimeError("YouTube cookies Netscape formatida bo‘lishi kerak.")

    cookie_path = Path(temp_dir) / "youtube-cookies.txt"
    cookie_path.write_bytes(raw)
    try:
        cookie_path.chmod(0o600)
    except OSError:
        logger.warning("Could not restrict permissions on temporary YouTube cookies file")
    return str(cookie_path)

def download_video(url: str, quality: str = "1080", max_bytes: int = MAX_DOWNLOAD_BYTES) -> str:
    safe_url = validate_video_url(url)
    if quality not in {"1080", "best"}:
        raise ValueError("Noto‘g‘ri sifat tanlandi.")
    temp_dir = tempfile.mkdtemp(prefix="contentmaker_download_")
    cookie_path = None
    # Select a pre-muxed source; convert to MP4 below using bundled imageio-ffmpeg.
    fmt = "best[height<=1080]/best" if quality == "1080" else "best"
    options = {
        "format": fmt,
        "outtmpl": os.path.join(temp_dir, "%(title).80s-%(id)s.%(ext)s"),
        "noplaylist": True, "max_filesize": max_bytes, "merge_output_format": "mp4",
        "socket_timeout": 20, "retries": 2, "fragment_retries": 2,
        "quiet": True, "no_warnings": False, "restrictfilenames": True, "overwrites": False,
    }
    hostname = (urlparse(safe_url).hostname or "").lower().rstrip(".")
    is_youtube = hostname == "youtube.com" or hostname.endswith(".youtube.com") or hostname == "youtu.be"
    try:
        if is_youtube:
            cookie_path = _write_youtube_cookies(temp_dir)
            if cookie_path:
                options["cookiefile"] = cookie_path
                logger.info("YouTube cookies configured for this download")
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(safe_url, download=True)
            if not info or info.get("_type") == "playlist" or info.get("is_live"):
                raise ValueError("Playlist yoki jonli efir yuklab olinmaydi.")
            files = [p for p in Path(temp_dir).glob("*") if p.is_file() and p.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"}]
            if not files:
                prepared = Path(ydl.prepare_filename(info))
                if prepared.exists():
                    files = [prepared]
            if not files:
                raise RuntimeError("Yuklangan video fayli topilmadi.")
            result = max(files, key=lambda p: p.stat().st_size)
            if result.stat().st_size > max_bytes:
                raise ValueError("Video 49 MB limitidan oshdi.")

            # Always return an MP4 container to Telegram.
            if result.suffix.lower() != ".mp4":
                mp4_path = result.with_suffix(".mp4")
                ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
                command = [
                    ffmpeg_exe, "-y", "-i", str(result),
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                    "-c:a", "aac", "-b:a", "128k",
                    "-movflags", "+faststart", str(mp4_path),
                ]
                converted = subprocess.run(
                    command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    text=True, timeout=240, check=False,
                )
                if converted.returncode != 0 or not mp4_path.is_file():
                    logger.error("MP4 conversion failed: %s", converted.stderr[-4000:])
                    raise RuntimeError("Videoni MP4 formatiga aylantirib bo‘lmadi.")
                result.unlink(missing_ok=True)
                result = mp4_path

            if result.stat().st_size > max_bytes:
                raise ValueError("MP4 video 49 MB limitidan oshdi.")
            return str(result)
    except Exception as exc:
        logger.exception("yt-dlp download failed: %s", exc)
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise
    finally:
        # Keep cookies only for the duration of yt-dlp; never leave them beside the downloaded video.
        if cookie_path:
            try:
                Path(cookie_path).unlink(missing_ok=True)
            except OSError:
                logger.warning("Could not remove temporary YouTube cookies file")


def cleanup_download(path: str) -> None:
    shutil.rmtree(str(Path(path).parent), ignore_errors=True)
