from __future__ import annotations

import ipaddress
import os
import shutil
import logging
import tempfile
from pathlib import Path
from urllib.parse import urlparse

import yt_dlp

ALLOWED_HOSTS = {
    "youtube.com", "youtu.be", "instagram.com", "tiktok.com",
    "pinterest.com", "facebook.com", "fb.watch", "x.com",
    "twitter.com", "reddit.com", "v.redd.it",
}
MAX_DOWNLOAD_BYTES = 49 * 1024 * 1024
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

def download_video(url: str, quality: str = '1080', max_bytes: int = MAX_DOWNLOAD_BYTES) -> str:
    safe_url = validate_video_url(url)
    if quality not in {"1080", "best"}:
        raise ValueError("Noto‘g‘ri sifat tanlandi.")
    temp_dir = tempfile.mkdtemp(prefix="contentmaker_download_")
    has_ffmpeg = shutil.which("ffmpeg") is not None
    if has_ffmpeg:
        fmt = "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best" if quality == "1080" else "bestvideo+bestaudio/best"
    else:
        # Without ffmpeg, select a pre-muxed format so post-processing is not required.
        fmt = "best[height<=1080]/best" if quality == "1080" else "best"
    options = {
        "format": fmt,
        "outtmpl": os.path.join(temp_dir, "%(title).80s-%(id)s.%(ext)s"),
        "noplaylist": True, "max_filesize": max_bytes, "merge_output_format": "mp4",
        "socket_timeout": 20, "retries": 2, "fragment_retries": 2,
        "quiet": True, "no_warnings": False, "restrictfilenames": True, "overwrites": False,
    }
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(safe_url, download=True)
            if not info or info.get("_type") == "playlist" or info.get("is_live"):
                raise ValueError("Playlist yoki jonli efir yuklab olinmaydi.")
            files = [p for p in Path(temp_dir).glob("*") if p.is_file() and p.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"}]
            if not files:
                prepared = Path(ydl.prepare_filename(info))
                if prepared.exists(): files = [prepared]
            if not files: raise RuntimeError('Yuklangan video fayli topilmadi.')
            result = max(files, key=lambda p: p.stat().st_size)
            if result.stat().st_size > max_bytes: raise ValueError("Video 49 MB limitidan oshdi.")
            return str(result)
    except Exception as exc:
        logger.exception("yt-dlp download failed: %s", exc)
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise

def cleanup_download(path: str) -> None:
    shutil.rmtree(str(Path(path).parent), ignore_errors=True)