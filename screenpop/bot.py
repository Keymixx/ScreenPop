"""Core Discord listener, WebSocket relay server/client, and local media delivery engine for ScreenPop.

Handles media extraction from Discord messages (attachments, GIFs, embeds, Instagram Reels,
TikToks, YouTube Shorts), parallel prefetching, yt-dlp/ffmpeg resolution, WebSocket fan-out
with live presence tracking, and delivery to the local PC overlay and/or Android TV (TvOverlay).
"""

import asyncio
import base64
import hmac
import html
import json
import logging
import math
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Literal
from urllib.parse import parse_qsl, quote, urlencode, urlparse, urlunparse

import aiohttp
from aiohttp import web
import discord
from dotenv import load_dotenv

log = logging.getLogger("screenpop")

IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".bmp")
# Les WebP sont traités comme des GIFs (souvent animés ; un WebP fixe s'affiche simplement figé)
GIF_EXTENSIONS = (".gif", ".webp")
GIF_CONTENT_TYPES = ("image/gif", "image/webp")
VIDEO_EXTENSIONS = (".mp4", ".webm", ".mov", ".m4v", ".mkv", ".ts", ".m3u8", ".mpd")
VALID_CORNERS = {"top_start", "top_end", "bottom_start", "bottom_end"}
MAX_DOWNLOAD_BYTES = 50 * 1024 * 1024  # 50 MB client safety limit
MAX_PARALLEL_DOWNLOADS = 2  # Gentle prefetch concurrency for low-end PCs
SHIELD_TIMEOUT = aiohttp.ClientTimeout(total=10, sock_connect=3)
SHIELD_RETRY_DELAY = 60.0  # Pause TV sends after an unreachable TV (seconds)
DISPLAY_GAP_SECONDS = 0.4  # Brief gap between consecutive displayed media items

MediaType = Literal["image", "gif", "gifv", "video", "reel"]

PROJECT_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = PROJECT_DIR / ".env"

TRYCLOUDFLARE_RE = re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com")
INSTAGRAM_URL_RE = re.compile(
    r"https?://(?:www\.|m\.)?(?:(?:kk|vx|dd|ee|zz)?instagram\.com|instagramez\.com)/"
    r"(?:(?:[^/\s]+/)?(?:reel|reels|p|tv)|share)/[^\s<>\"')]+",
    re.IGNORECASE,
)
TIKTOK_PHOTO_URL_RE = re.compile(
    r"https?://(?:www\.|m\.)?tiktok\.com/@[^/\s]+/photo/\d+",
    re.IGNORECASE,
)
TIKTOK_SHORT_URL_RE = re.compile(
    r"https?://(?:vm|vt)\.tiktok\.com/[^\s<>\"')]+",
    re.IGNORECASE,
)
TWITTER_URL_RE = re.compile(
    r"https?://(?:(?:www|mobile)\.)?(?:(?:fx|vx|fixvx)?twitter\.com|(?:fixup)?x\.com)/"
    r"([^/\s]+)/status/(\d+)",
    re.IGNORECASE,
)
SNAPCHAT_URL_RE = re.compile(
    r"https?://(?:(?:www|t|story)\.)?snapchat\.com/(?:t|spotlight|p|add|s)/[^\s<>\"')]+|"
    r"https?://t\.snapchat\.com/[^\s<>\"')]+",
    re.IGNORECASE,
)
REEL_SHORT_URL_RE = re.compile(
    r"https?://(?:"
    r"(?:www\.|m\.)?(?:(?:kk|vx|dd|ee|zz)?instagram\.com|instagramez\.com)/(?:(?:[^/\s]+/)?(?:reel|reels|p|tv)|share)/"
    r"|(?:(?:www|m|vm|vt)\.)?tiktok\.com/"
    r"|(?:www\.|m\.)?youtube\.com/shorts/"
    r"|(?:(?:www|mobile)\.)?(?:(?:fx|vx|fixvx)?twitter\.com|(?:fixup)?x\.com)/[^/\s]+/status/\d+"
    r"|(?:(?:www|t|story)\.)?snapchat\.com/(?:t|spotlight|p|s)/"
    r"|t\.snapchat\.com/"
    r")[^\s<>\"')]*",
    re.IGNORECASE,
)


@dataclass
class BotConfig:
    app_mode: str = "host"  # "host" ou "client"
    discord_token: str = ""
    discord_channel_id: int = 0
    shield_ip: str = ""
    shield_port: int = 5001
    display_seconds: int = 5
    video_display_seconds: int = 5
    overlay_corner: str = "bottom_end"
    image_mode: str = "url"
    show_author: bool = True
    local_media_host: str = ""
    local_media_port: int = 8765
    enable_shield: bool = False
    enable_pc: bool = True
    pc_video_sound: bool = True
    pc_video_volume: int = 80
    pc_overlay_width: int = 380
    pc_overlay_height: int = 300
    pc_overlay_x: int | None = None
    pc_overlay_y: int | None = None
    # Relais Hôte -> Amis
    enable_relay: bool = True
    relay_port: int = 8766
    relay_password: str = ""
    enable_tunnel: bool = True
    # Mode Ami (Client)
    client_server_url: str = ""
    client_password: str = ""
    client_name: str = ""

    @property
    def tvoverlay_url(self) -> str:
        return f"http://{self.shield_ip}:{self.shield_port}/notify"


def _parse_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "oui", "on")


def _parse_int(value: str | None, default: int) -> int:
    if value is None or not value.strip():
        return default
    try:
        return int(value.strip())
    except ValueError:
        return default


def _parse_optional_int(value: str | None) -> int | None:
    if value is None or not value.strip():
        return None
    try:
        return int(value.strip())
    except ValueError:
        return None


def load_config_from_env(env_path: Path = ENV_FILE) -> BotConfig:
    load_dotenv(dotenv_path=env_path, override=True)

    app_mode = os.getenv("APP_MODE", "host").strip().lower()
    if app_mode not in ("host", "client"):
        app_mode = "host"

    display_seconds = max(1, _parse_int(os.getenv("DISPLAY_SECONDS"), 5))
    video_seconds = max(1, _parse_int(os.getenv("VIDEO_DISPLAY_SECONDS"), display_seconds))
    corner = os.getenv("OVERLAY_CORNER", "bottom_end").strip()
    if corner not in VALID_CORNERS:
        corner = "bottom_end"

    image_mode = os.getenv("IMAGE_MODE", "url").strip().lower()
    if image_mode not in ("url", "base64"):
        image_mode = "url"

    relay_password = os.getenv("RELAY_PASSWORD", "").strip()
    if not relay_password:
        relay_password = secrets.token_urlsafe(9)

    return BotConfig(
        app_mode=app_mode,
        discord_token=os.getenv("DISCORD_TOKEN", "").strip(),
        discord_channel_id=_parse_int(os.getenv("DISCORD_CHANNEL_ID"), 0),
        shield_ip=os.getenv("SHIELD_IP", "").strip(),
        shield_port=_parse_int(os.getenv("SHIELD_PORT"), 5001),
        display_seconds=display_seconds,
        video_display_seconds=video_seconds,
        overlay_corner=corner,
        image_mode=image_mode,
        show_author=_parse_bool(os.getenv("SHOW_AUTHOR"), True),
        local_media_host=os.getenv("LOCAL_MEDIA_HOST", "").strip(),
        local_media_port=_parse_int(os.getenv("LOCAL_MEDIA_PORT"), 8765),
        enable_shield=_parse_bool(os.getenv("ENABLE_SHIELD"), False),
        enable_pc=_parse_bool(os.getenv("ENABLE_PC"), True),
        pc_video_sound=_parse_bool(os.getenv("PC_VIDEO_SOUND"), True),
        pc_video_volume=max(0, min(100, _parse_int(os.getenv("PC_VIDEO_VOLUME"), 80))),
        pc_overlay_width=max(160, min(1400, _parse_int(os.getenv("PC_OVERLAY_WIDTH"), 380))),
        pc_overlay_height=max(120, min(1000, _parse_int(os.getenv("PC_OVERLAY_HEIGHT"), 300))),
        pc_overlay_x=_parse_optional_int(os.getenv("PC_OVERLAY_X")),
        pc_overlay_y=_parse_optional_int(os.getenv("PC_OVERLAY_Y")),
        enable_relay=_parse_bool(os.getenv("ENABLE_RELAY"), True),
        relay_port=_parse_int(os.getenv("RELAY_PORT"), 8766),
        relay_password=relay_password,
        enable_tunnel=_parse_bool(os.getenv("ENABLE_TUNNEL"), True),
        client_server_url=os.getenv("CLIENT_SERVER_URL", "").strip(),
        client_password=os.getenv("CLIENT_PASSWORD", "").strip(),
        client_name=os.getenv("CLIENT_NAME", "").strip(),
    )


def save_ui_settings_to_env(config: BotConfig, env_path: Path = ENV_FILE) -> None:
    """Persist UI-modified settings into `.env` without overwriting unrelated entries."""
    updates = {
        "APP_MODE": config.app_mode,
        "SHIELD_IP": config.shield_ip,
        "DISPLAY_SECONDS": str(config.display_seconds),
        "VIDEO_DISPLAY_SECONDS": str(config.video_display_seconds),
        "OVERLAY_CORNER": config.overlay_corner,
        "ENABLE_SHIELD": "true" if config.enable_shield else "false",
        "ENABLE_PC": "true" if config.enable_pc else "false",
        "PC_VIDEO_SOUND": "true" if config.pc_video_sound else "false",
        "PC_VIDEO_VOLUME": str(config.pc_video_volume),
        "PC_OVERLAY_WIDTH": str(config.pc_overlay_width),
        "PC_OVERLAY_HEIGHT": str(config.pc_overlay_height),
        "PC_OVERLAY_X": "" if config.pc_overlay_x is None else str(config.pc_overlay_x),
        "PC_OVERLAY_Y": "" if config.pc_overlay_y is None else str(config.pc_overlay_y),
        "ENABLE_RELAY": "true" if config.enable_relay else "false",
        "RELAY_PORT": str(config.relay_port),
        "RELAY_PASSWORD": config.relay_password,
        "ENABLE_TUNNEL": "true" if config.enable_tunnel else "false",
        "CLIENT_SERVER_URL": config.client_server_url,
        "CLIENT_PASSWORD": config.client_password,
        "CLIENT_NAME": config.client_name,
    }

    lines: list[str] = []
    if env_path.exists():
        lines = env_path.read_text(encoding="utf-8").splitlines()

    seen: set[str] = set()
    new_lines: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in updates:
                new_lines.append(f"{key}={updates[key]}")
                seen.add(key)
                continue
        new_lines.append(line)

    for key, val in updates.items():
        if key not in seen:
            new_lines.append(f"{key}={val}")

    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")


def parse_invite_string(raw: str) -> tuple[str, str]:
    """Parse a ScreenPop invite link or server URL (e.g. `screenpop://host/ws#password`)."""
    text = raw.strip()
    if not text:
        return "", ""
    password = ""
    if "#" in text:
        text, password = text.rsplit("#", 1)
        text = text.strip()
        password = password.strip()

    if text.startswith("screenpop://"):
        rest = text[len("screenpop://") :]
        if rest.startswith(("127.", "192.168.", "10.", "172.", "localhost")):
            text = "ws://" + rest
        else:
            text = "wss://" + rest
    elif text.startswith("https://"):
        text = "wss://" + text[len("https://") :]
    elif text.startswith("http://"):
        text = "ws://" + text[len("http://") :]
    elif not text.startswith(("ws://", "wss://")):
        scheme = "ws://" if text.startswith(("127.", "192.168.", "10.", "172.", "localhost")) else "wss://"
        text = scheme + text

    parsed = urlparse(text)
    if not parsed.path or parsed.path == "/":
        text = text.rstrip("/") + "/ws"

    return text, password


def build_invite_string(ws_url: str, password: str) -> str:
    clean = ws_url.strip()
    if clean.startswith("wss://"):
        clean = "screenpop://" + clean[len("wss://") :]
    elif clean.startswith("ws://"):
        clean = "screenpop://" + clean[len("ws://") :]
    return f"{clean}#{password}" if password else clean


@dataclass
class MediaJob:
    message: discord.Message | None
    media_type: MediaType
    media_url: str
    author: str
    caption: str
    # Téléchargement lancé dès la réception (pendant que le média précédent s'affiche)
    prefetch: "asyncio.Task[Path] | None" = field(default=None, repr=False, compare=False)


@dataclass
class PcDisplayPayload:
    media_type: MediaType
    file_path: Path
    author: str
    caption: str
    duration: int  # 0 = play full natural video duration
    corner: str
    play_sound: bool
    volume: int = 80
    width: int = 380
    height: int = 300
    pos_x: int | None = None
    pos_y: int | None = None
    done_callback: Callable[[], None] | None = None


def _url_has_extension(url: str, extensions: tuple[str, ...]) -> bool:
    path = urlparse(url).path.lower()
    return path.endswith(extensions)


def _animated_proxy_url(url: str) -> str:
    """Ensure Discord's media proxy preserves animated WebP/GIF frames via `animated=true`."""
    parsed = urlparse(url)
    if parsed.netloc.lower() != "media.discordapp.net" or not parsed.path.lower().endswith(".webp"):
        return url
    query = [(k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True) if k != "animated"]
    query.append(("animated", "true"))
    return urlunparse(parsed._replace(query=urlencode(query)))


def _is_webp_file(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            head = fh.read(12)
    except OSError:
        return False
    return head[:4] == b"RIFF" and head[8:12] == b"WEBP"


def _guess_extension(url: str, media_type: MediaType, content_type: str | None = None) -> str:
    path = urlparse(url).path
    suffix = Path(path).suffix.lower()
    if suffix and len(suffix) <= 5:
        return suffix
    if content_type:
        ct = content_type.lower().split(";")[0].strip()
        mapping = {
            "image/png": ".png",
            "image/jpeg": ".jpg",
            "image/webp": ".webp",
            "image/gif": ".gif",
            "video/mp4": ".mp4",
            "video/webm": ".webm",
            "video/quicktime": ".mov",
        }
        if ct in mapping:
            return mapping[ct]
    if media_type == "gif":
        return ".gif"
    if media_type in ("video", "gifv", "reel"):
        return ".mp4"
    return ".jpg"


def is_gif_attachment(attachment: discord.Attachment) -> bool:
    if attachment.content_type and attachment.content_type.lower().startswith(GIF_CONTENT_TYPES):
        return True
    return attachment.filename.lower().endswith(GIF_EXTENSIONS)


def is_image_attachment(attachment: discord.Attachment) -> bool:
    if is_gif_attachment(attachment):
        return False
    if attachment.content_type and attachment.content_type.startswith("image/"):
        return True
    return attachment.filename.lower().endswith(IMAGE_EXTENSIONS)


def is_video_attachment(attachment: discord.Attachment) -> bool:
    if attachment.content_type and attachment.content_type.startswith("video/"):
        return True
    return attachment.filename.lower().endswith(VIDEO_EXTENSIONS)


def is_playable_video_url(url: str) -> bool:
    lowered = url.lower()
    if lowered.startswith("rtsp://"):
        return True
    return _url_has_extension(url, VIDEO_EXTENSIONS)


def extract_reel_urls(text: str) -> list[str]:
    if not text:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for match in REEL_SHORT_URL_RE.finditer(text):
        url = match.group(0).rstrip(".,;!?)]}>")
        if url not in seen:
            seen.add(url)
            found.append(url)
    return found


ANY_URL_RE = re.compile(r"<?https?://[^\s<>]+>?", re.IGNORECASE)


def strip_urls_from_caption(text: str, urls: list[str] | None = None) -> str:
    """Remove all HTTP(S) links from a Discord message so raw URLs never appear as overlay captions."""
    cleaned = text
    for u in urls or ():
        cleaned = cleaned.replace(u, "")
    cleaned = ANY_URL_RE.sub("", cleaned)
    return " ".join(cleaned.split()).strip()


def extract_media(message: discord.Message) -> list[tuple[MediaType, str]]:
    items: list[tuple[MediaType, str]] = []
    seen_urls: set[str] = set()

    def add(media_type: MediaType, url: str) -> None:
        if url not in seen_urls:
            seen_urls.add(url)
            items.append((media_type, url))

    for attachment in message.attachments:
        if is_video_attachment(attachment):
            add("video", attachment.url)
        elif is_gif_attachment(attachment):
            add("gif", attachment.url)
        elif is_image_attachment(attachment):
            add("image", attachment.url)

    # Liens Instagram Reels, TikTok et YouTube Shorts dans le texte du message
    reel_urls = extract_reel_urls(message.content or "")
    for reel_url in reel_urls:
        add("reel", reel_url)

    # Si le message contient des liens Reel/Short, on n'extrait pas la miniature statique d'embed
    if reel_urls:
        return items

    for embed in message.embeds:
        if embed.video and (embed.video.proxy_url or embed.video.url):
            raw_vid = embed.video.url or ""
            vid_url = embed.video.proxy_url or raw_vid
            if embed.type == "gifv":
                # GIF Tenor/Giphy (MP4 court en boucle -> garde la durée des GIFs)
                add("gifv", vid_url)
                continue
            if is_playable_video_url(raw_vid) or is_playable_video_url(vid_url):
                add("video", vid_url)
                continue

        if embed.image and (embed.image.proxy_url or embed.image.url):
            raw_img = embed.image.url or ""
            # proxy_url est fraîchement signé par Discord (évite les 404 sur les GIFs favoris expirés)
            img_url = embed.image.proxy_url or raw_img
            is_gif = _url_has_extension(raw_img, GIF_EXTENSIONS) or _url_has_extension(img_url, GIF_EXTENSIONS)
            add("gif" if is_gif else "image", _animated_proxy_url(img_url) if is_gif else img_url)
            continue

        if embed.type == "image":
            thumb = embed.thumbnail
            raw_url = (thumb.url if thumb and thumb.url else None) or embed.url or ""
            best_url = (thumb.proxy_url if thumb and thumb.proxy_url else None) or raw_url
            if best_url:
                is_gif = _url_has_extension(raw_url, GIF_EXTENSIONS) or _url_has_extension(best_url, GIF_EXTENSIONS)
                add("gif" if is_gif else "image", _animated_proxy_url(best_url) if is_gif else best_url)

    return items


def detect_lan_ip(target_ip: str = "1.1.1.1", target_port: int = 80, override_host: str = "") -> str:
    if override_host:
        return override_host
    target = target_ip or "1.1.1.1"
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect((target, target_port))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def _safe_unlink(path: Path | None) -> None:
    if path is None:
        return
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def _subprocess_no_window_kwargs() -> dict[str, object]:
    if sys.platform == "win32":
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    return {}


def find_cloudflared() -> str | None:
    found = shutil.which("cloudflared")
    if found:
        return found
    for name in ("cloudflared", "cloudflared.exe"):
        local = PROJECT_DIR / name
        if local.exists():
            return str(local)
    return None


async def detect_ffmpeg_h264_encoder() -> str | None:
    if not shutil.which("ffmpeg"):
        return None
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg",
        "-hide_banner",
        "-encoders",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        **_subprocess_no_window_kwargs(),
    )
    stdout, _ = await proc.communicate()
    output = stdout.decode("utf-8", errors="ignore")
    for encoder in ("libx264", "libopenh264", "mpeg4"):
        if f" {encoder} " in output:
            return encoder
    return None


_CACHED_COOKIES_PATH: Path | None = None
_CACHED_COOKIES_B64: str = ""


def _resolve_ytdlp_cookies_file() -> str | None:
    """Return a path to a Netscape cookies file from `YTDLP_COOKIES_FILE` or `YTDLP_COOKIES_B64`."""
    global _CACHED_COOKIES_PATH, _CACHED_COOKIES_B64

    cookies_file = os.getenv("YTDLP_COOKIES_FILE", "").strip()
    if cookies_file and Path(cookies_file).exists():
        return cookies_file

    raw_b64 = os.getenv("YTDLP_COOKIES_B64", "").strip()
    if not raw_b64:
        return None

    # Clean accidental whitespace/newlines or stray zsh '%' prompt marker
    cookies_b64 = "".join(raw_b64.split()).rstrip("%")
    if _CACHED_COOKIES_PATH and _CACHED_COOKIES_PATH.exists() and _CACHED_COOKIES_B64 == cookies_b64:
        return str(_CACHED_COOKIES_PATH)

    try:
        # Pad base64 if trailing '=' signs were truncated
        pad = (-len(cookies_b64)) % 4
        decoded = base64.b64decode(cookies_b64 + ("=" * pad))
        tmp_path = Path(tempfile.gettempdir()) / f"screenpop-cookies-{os.getpid()}.txt"
        tmp_path.write_bytes(decoded)
        if sys.platform != "win32":
            try:
                tmp_path.chmod(0o600)
            except OSError:
                pass
        _CACHED_COOKIES_PATH = tmp_path
        _CACHED_COOKIES_B64 = cookies_b64
        line_count = decoded.count(b"\n")
        log.info("Loaded yt-dlp cookies from YTDLP_COOKIES_B64 (%d bytes, %d lines)", len(decoded), line_count)
        return str(tmp_path)
    except Exception as exc:
        log.error("Failed to decode YTDLP_COOKIES_B64: %s", exc)
        return None


INSTAGRAM_SHORTCODE_RE = re.compile(
    r"instagram\.com/(?:[^/\s]+/)?(?:reel|reels|p|tv)/([A-Za-z0-9_-]+)",
    re.IGNORECASE,
)


class _NoVideoInPostError(Exception):
    """Internal signal raised when an Instagram post contains only photo(s) and no video."""


def extract_instagram_shortcode(url: str) -> str | None:
    """Extract the post/reel shortcode from a normalized Instagram URL."""
    m = INSTAGRAM_SHORTCODE_RE.search(normalize_reel_url(url))
    return m.group(1) if m else None


async def resolve_instagram_photo_url(
    url: str, session: aiohttp.ClientSession | None = None
) -> str | None:
    """Resolve an Instagram photo post (`/p/<shortcode>`) to its direct CDN JPEG URL."""
    shortcode = extract_instagram_shortcode(url)
    if not shortcode:
        return None
    media_url = f"https://www.instagram.com/p/{shortcode}/media/?size=l"
    headers = {"User-Agent": "Mozilla/5.0"}
    try:
        if session is not None:
            async with session.get(
                media_url,
                headers=headers,
                allow_redirects=True,
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                ctype = (resp.headers.get("Content-Type") or "").lower()
                if resp.status < 400 and ctype.startswith("image/"):
                    return str(resp.url)
        else:
            import urllib.request

            def _fetch() -> str | None:
                req = urllib.request.Request(media_url, headers=headers)
                with urllib.request.urlopen(req, timeout=10) as resp:
                    ctype = (resp.headers.get("Content-Type") or "").lower()
                    if resp.status < 400 and ctype.startswith("image/"):
                        return str(resp.url)
                return None

            return await asyncio.to_thread(_fetch)
    except Exception as exc:
        log.warning("Instagram photo resolution failed for %s: %s", url, exc)
    return None


def normalize_reel_url(url: str) -> str:
    """Convert third-party Instagram/Twitter proxy domains back to canonical URLs for yt-dlp."""
    cleaned = re.sub(
        r"^(https?://(?:www\.|m\.)?)(?:(?:kk|vx|dd|ee|zz)instagram\.com|instagramez\.com)(/)",
        r"\1instagram.com\2",
        url,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"^(https?://(?:(?:www|mobile)\.)?)(?:(?:fx|vx|fixvx)twitter\.com|fixupx\.com)(/)",
        r"\1x.com\2",
        cleaned,
        flags=re.IGNORECASE,
    )
    return cleaned


def find_ffmpeg_binary() -> str | None:
    """Locate an ffmpeg executable from PATH or the optional `imageio-ffmpeg` bundle."""
    system_bin = shutil.which("ffmpeg")
    if system_bin:
        return system_bin
    try:
        import imageio_ffmpeg

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).exists():
            return exe
    except Exception:
        pass
    return None


def _ytdlp_base_opts(allow_merge: bool = False, use_cookies: bool = True) -> dict[str, object]:
    """Build yt-dlp options that exclude HEVC/H.265, prefer lightweight 720p H.264, and fall back to 1080p."""
    # Exclude HEVC/H.265 (e.g. TikTok bytevc1), which stock Fedora FFmpeg and Windows without HEVC extension cannot decode
    no_hevc = "[vcodec!*=hev][vcodec!*=hvc][vcodec!*=265]"
    # Prefer 720p (both 1280x720 landscape and 720x1280 portrait) for fast, low-CPU decoding on small overlays,
    # falling back to 1080p (1920x1080 / 1080x1920) when no 720p stream is available
    hd720 = "[width<=1280][height<=1280]"
    hd1080 = "[width<=1920][height<=1920]"
    ffmpeg_bin = find_ffmpeg_binary() if allow_merge else None
    if allow_merge and ffmpeg_bin:
        fmt = (
            f"bv{hd720}[ext=mp4]{no_hevc}+ba[format_note*=original][ext=m4a]/"
            f"bv{hd720}[ext=mp4]{no_hevc}+ba[ext=m4a]/"
            f"bv{hd720}{no_hevc}+ba/"
            f"b{hd720}[ext=mp4]{no_hevc}/"
            f"bv{hd1080}[ext=mp4]{no_hevc}+ba[format_note*=original][ext=m4a]/"
            f"bv{hd1080}[ext=mp4]{no_hevc}+ba[ext=m4a]/"
            f"bv{hd1080}{no_hevc}+ba/"
            f"b{hd1080}[ext=mp4]{no_hevc}/"
            f"b[ext=mp4]{no_hevc}/"
            f"b{no_hevc}/"
            f"bv*{hd1080}{no_hevc}+ba/"
            "bv*+ba/b"
        )
    else:
        # Prefer pre-muxed non-HEVC MP4; fall back to video-only only if the platform exposes DASH without ffmpeg
        fmt = (
            f"b{hd720}[ext=mp4]{no_hevc}/"
            f"b{hd1080}[ext=mp4]{no_hevc}/"
            f"b[ext=mp4]{no_hevc}/"
            f"b{no_hevc}/"
            f"bv*{hd720}[ext=mp4]{no_hevc}/"
            f"bv*{no_hevc}/"
            "b[ext=mp4]/b/bv*"
        )
    opts: dict[str, object] = {
        "format": fmt,
        "format_sort": ["vcodec:h264", "acodec:aac"],
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "socket_timeout": 12,
        "max_filesize": MAX_DOWNLOAD_BYTES,
    }
    if allow_merge and ffmpeg_bin:
        opts["ffmpeg_location"] = ffmpeg_bin
        opts["merge_output_format"] = "mp4"
    if use_cookies:
        cookies_file = _resolve_ytdlp_cookies_file()
        if cookies_file:
            opts["cookiefile"] = cookies_file
        else:
            browser = os.getenv("YTDLP_COOKIES_FROM_BROWSER", "").strip()
            if browser:
                # Supports "firefox", "chrome", "brave", or "browser:profile"
                parts = tuple(p.strip() for p in browser.split(":", 1) if p.strip())
                if parts:
                    opts["cookiesfrombrowser"] = parts
    return opts


async def extract_video_url_with_ytdlp(url: str) -> str | None:
    """Extract a direct MP4 stream URL with audio via yt-dlp without blocking the event loop."""
    try:
        import yt_dlp
    except ImportError:
        return None

    clean_url = normalize_reel_url(url)
    is_instagram = bool(INSTAGRAM_URL_RE.match(clean_url))

    def _run(use_cookies: bool) -> tuple[str | None, bool]:
        opts = _ytdlp_base_opts(allow_merge=False, use_cookies=use_cookies)
        had_cookies = bool(opts.get("cookiefile") or opts.get("cookiesfrombrowser"))
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(clean_url, download=False)
            if not info:
                return None, had_cookies
            if "entries" in info and info["entries"]:
                info = info["entries"][0]
            # Never return a video-only stream without audio: try finding a progressive MP4 with audio first
            direct_url = info.get("url") if info.get("acodec") != "none" else None
            if not direct_url:
                for fmt_item in reversed(info.get("formats") or []):
                    if (
                        fmt_item.get("ext") == "mp4"
                        and fmt_item.get("vcodec") != "none"
                        and fmt_item.get("acodec") != "none"
                        and isinstance(fmt_item.get("url"), str)
                    ):
                        direct_url = fmt_item["url"]
                        break
            if not direct_url or not isinstance(direct_url, str):
                log.warning(
                    "Server-side yt-dlp found no progressive MP4 with audio for %s (fmt=%s, acodec=%s)",
                    clean_url,
                    info.get("format_id"),
                    info.get("acodec"),
                )
                return None, had_cookies
            # Instagram CDN URLs are pre-signed and downloadable without cookies even when extracted with cookies
            headers = info.get("http_headers") or {}
            if is_instagram or not headers.get("Cookie"):
                return direct_url, had_cookies
        return None, had_cookies

    try:
        direct, _ = await asyncio.to_thread(_run, True)
        if direct:
            return direct
    except Exception as exc:
        if "no video in this post" in str(exc).lower():
            raise _NoVideoInPostError(str(exc)) from exc
        log.warning("Server-side yt-dlp extraction failed for %s (with cookies): %s", clean_url, exc)
        # If cookies expired or were challenged, retry anonymously so public Reels still work
        if _resolve_ytdlp_cookies_file() or os.getenv("YTDLP_COOKIES_FROM_BROWSER", "").strip():
            try:
                direct, _ = await asyncio.to_thread(_run, False)
                if direct:
                    return direct
            except Exception as exc2:
                if "no video in this post" in str(exc2).lower():
                    raise _NoVideoInPostError(str(exc2)) from exc2
                log.warning("Anonymous yt-dlp fallback also failed for %s: %s", clean_url, exc2)
    return None


async def download_reel_with_ytdlp(url: str, dest_dir: Path) -> Path:
    """Download an Instagram Reel, TikTok, or YouTube Short as an MP4 with audio via yt-dlp."""
    try:
        import yt_dlp
    except ImportError as exc:
        raise RuntimeError(
            "yt-dlp is not installed (re-run install.bat / ./install.sh or pip install yt-dlp)."
        ) from exc

    clean_url = normalize_reel_url(url)
    token = uuid.uuid4().hex
    template = str(dest_dir / f"reel-{token}.%(ext)s")

    def _run(use_cookies: bool) -> Path:
        opts = _ytdlp_base_opts(allow_merge=True, use_cookies=use_cookies)
        opts["outtmpl"] = template
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(clean_url, download=True)
            if not info:
                raise RuntimeError("Unable to extract video.")
            if "entries" in info and info["entries"]:
                info = info["entries"][0]
            filename = ydl.prepare_filename(info)
            path = Path(filename)
            if path.exists():
                return path
        matches = sorted(dest_dir.glob(f"reel-{token}.*"))
        if matches:
            return matches[0]
        raise RuntimeError("Video file not found after yt-dlp download.")

    try:
        return await asyncio.to_thread(_run, True)
    except Exception:
        if _resolve_ytdlp_cookies_file() or os.getenv("YTDLP_COOKIES_FROM_BROWSER", "").strip():
            return await asyncio.to_thread(_run, False)
        raise


async def resolve_tiktok_photo_images(
    url: str,
    session: aiohttp.ClientSession | None = None,
    max_images: int = 5,
) -> list[str]:
    """Resolve TikTok `/photo/` slideshow URLs into direct image URLs via the TikWM public API."""
    api_url = f"https://www.tikwm.com/api/?url={quote(url, safe='')}"
    headers = {"User-Agent": "Mozilla/5.0"}
    try:
        if session is not None:
            async with session.get(
                api_url, headers=headers, timeout=aiohttp.ClientTimeout(total=10)
            ) as resp:
                if resp.status >= 400:
                    return []
                payload = await resp.json(content_type=None)
        else:
            import urllib.request

            def _fetch() -> dict:
                req = urllib.request.Request(api_url, headers=headers)
                with urllib.request.urlopen(req, timeout=10) as resp:
                    return json.loads(resp.read().decode("utf-8", errors="ignore"))

            payload = await asyncio.to_thread(_fetch)
    except Exception as exc:
        log.warning("TikTok photo resolution failed for %s: %s", url, exc)
        return []

    data = payload.get("data") if isinstance(payload, dict) else None
    raw_images = data.get("images") if isinstance(data, dict) else None
    if not isinstance(raw_images, list):
        return []
    return [
        u for u in raw_images if isinstance(u, str) and u.startswith(("http://", "https://"))
    ][:max_images]


async def resolve_twitter_media(
    url: str,
    session: aiohttp.ClientSession | None = None,
    max_items: int = 4,
) -> list[tuple[MediaType, str]]:
    """Resolve X / Twitter videos, GIFs, and photos via the public FxTwitter JSON API."""
    m = TWITTER_URL_RE.search(url)
    if not m:
        return []
    user, tweet_id = m.group(1), m.group(2)
    api_url = f"https://api.fxtwitter.com/{user}/status/{tweet_id}"
    headers = {"User-Agent": "ScreenPop/1.0"}
    try:
        if session is not None:
            async with session.get(
                api_url, headers=headers, timeout=aiohttp.ClientTimeout(total=10)
            ) as resp:
                if resp.status >= 400:
                    return []
                payload = await resp.json(content_type=None)
        else:
            import urllib.request

            def _fetch() -> dict:
                req = urllib.request.Request(api_url, headers=headers)
                with urllib.request.urlopen(req, timeout=10) as resp:
                    return json.loads(resp.read().decode("utf-8", errors="ignore"))

            payload = await asyncio.to_thread(_fetch)
    except Exception as exc:
        log.warning("FxTwitter resolution failed for %s: %s", url, exc)
        return []

    tweet = payload.get("tweet") if isinstance(payload, dict) else None
    if not isinstance(tweet, dict):
        return []
    media = tweet.get("media") if isinstance(tweet.get("media"), dict) else {}
    if not (media.get("videos") or media.get("photos")):
        quote_tweet = tweet.get("quote") if isinstance(tweet.get("quote"), dict) else None
        if quote_tweet and isinstance(quote_tweet.get("media"), dict):
            media = quote_tweet["media"]

    items: list[tuple[MediaType, str]] = []
    for vid in media.get("videos") or []:
        if not isinstance(vid, dict):
            continue
        vid_url = vid.get("url")
        # Prefer a lightweight MP4 variant (~1-3 Mbps) when available
        variants = [
            v
            for v in (vid.get("variants") or [])
            if isinstance(v, dict)
            and v.get("content_type") == "video/mp4"
            and isinstance(v.get("url"), str)
        ]
        if variants:
            variants.sort(key=lambda v: int(v.get("bitrate") or 0))
            mid = [v for v in variants if int(v.get("bitrate") or 0) <= 2_500_000]
            vid_url = (mid[-1] if mid else variants[-1])["url"]
        if isinstance(vid_url, str) and vid_url.startswith(("http://", "https://")):
            mtype: MediaType = "gifv" if str(vid.get("type", "")).lower() == "gif" else "video"
            items.append((mtype, vid_url))

    for photo in media.get("photos") or []:
        if isinstance(photo, dict):
            purl = photo.get("url")
            if isinstance(purl, str) and purl.startswith(("http://", "https://")):
                items.append(("image", purl))

    return items[:max_items]


async def resolve_snapchat_media(
    url: str,
    session: aiohttp.ClientSession | None = None,
) -> list[tuple[MediaType, str]]:
    """Resolve public Snapchat Memories / Spotlight / share links (`snapchat.com/t/...`, `t.snapchat.com/...`)."""
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
        )
    }
    html_text = ""
    final_url = url
    try:
        if session is not None:
            async with session.get(
                url,
                headers=headers,
                allow_redirects=True,
                timeout=aiohttp.ClientTimeout(total=12),
            ) as resp:
                final_url = str(resp.url)
                ctype = (resp.headers.get("Content-Type") or "").lower()
                if resp.status < 400:
                    if ctype.startswith("video/"):
                        return [("video", final_url)]
                    if ctype.startswith("image/"):
                        return [("image", final_url)]
                    html_text = await resp.text(errors="ignore")
        else:
            import urllib.request

            def _fetch() -> tuple[str, str, str]:
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=12) as resp:
                    return (
                        str(resp.url),
                        (resp.headers.get("Content-Type") or "").lower(),
                        resp.read().decode("utf-8", errors="ignore"),
                    )

            final_url, ctype, html_text = await asyncio.to_thread(_fetch)
            if ctype.startswith("video/"):
                return [("video", final_url)]
            if ctype.startswith("image/"):
                return [("image", final_url)]
    except Exception as exc:
        log.warning("Snapchat page fetch failed for %s: %s", url, exc)

    if html_text:
        # 1) Open Graph / Twitter video meta tags
        for pat in (
            r'<meta[^>]+property=["\']og:video(?::secure_url)?["\'][^>]+content=["\']([^"\']+)["\']',
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:video(?::secure_url)?["\']',
            r'<meta[^>]+name=["\']twitter:player:stream["\'][^>]+content=["\']([^"\']+)["\']',
        ):
            m = re.search(pat, html_text, re.IGNORECASE)
            if m:
                vid = html.unescape(m.group(1)).strip()
                if vid.startswith(("http://", "https://")):
                    return [("video", vid)]

        # 2) Direct Snapchat CDN video URLs embedded in __NEXT_DATA__ or JSON-LD
        for pat in (
            r'"(?:contentUrl|mediaUrl|videoUrl)"\s*:\s*"(https://[^"]+sc-cdn\.net[^"]*(?:\.mp4|\.27|\bmedia\b)[^"]*)"',
            r'(https://cf-st\.sc-cdn\.net/[^"\'\\<>\s]+\.mp4[^"\'\\<>\s]*)',
        ):
            m = re.search(pat, html_text)
            if m:
                vid = m.group(1).replace("\\u002F", "/").replace("\\/", "/")
                if vid.startswith(("http://", "https://")):
                    return [("video", vid)]

    # 3) Try yt-dlp extraction (supports Snapchat Spotlight and public share pages)
    try:
        direct = await extract_video_url_with_ytdlp(final_url)
        if direct:
            return [("video", direct)]
    except _NoVideoInPostError:
        pass

    # 4) Fallback to Open Graph photo for Snapchat photo Memories (skip generic Snapchat logos)
    if html_text:
        for pat in (
            r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']',
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']',
        ):
            m = re.search(pat, html_text, re.IGNORECASE)
            if m:
                img = html.unescape(m.group(1)).strip()
                if (
                    img.startswith(("http://", "https://"))
                    and "sc-cdn.net" in img
                    and "snapchat_logo" not in img.lower()
                ):
                    return [("image", img)]

    return []


async def resolve_reel_for_broadcast(
    url: str,
    session: aiohttp.ClientSession | None = None,
    relay: "RelayServer | None" = None,
) -> list[tuple[MediaType, str]]:
    """Resolve Instagram, TikTok, Twitter/X, and Snapchat links server-side; fall back to `('reel', url)`."""
    clean_url = normalize_reel_url(url)
    if INSTAGRAM_URL_RE.match(clean_url):
        try:
            direct = await extract_video_url_with_ytdlp(clean_url)
            if direct:
                return [("video", direct)]
        except _NoVideoInPostError:
            img_url = await resolve_instagram_photo_url(clean_url, session=session)
            if img_url:
                return [("image", img_url)]
            return [("reel", clean_url)]

        # DASH-only Instagram Reel (including age-restricted Reels): merge video+audio server-side and host briefly
        if relay is not None and relay.get_public_http_base() and find_ffmpeg_binary():
            try:
                merged = await download_reel_with_ytdlp(clean_url, relay.media_dir)
                hosted_url = relay.host_temp_media(merged)
                if hosted_url:
                    log.info("Merged DASH Instagram Reel server-side and hosted at %s", hosted_url)
                    return [("video", hosted_url)]
            except Exception as exc:
                log.warning("Server-side DASH merge failed for %s: %s", clean_url, exc)
        return [("reel", clean_url)]

    if TWITTER_URL_RE.match(url):
        tw_items = await resolve_twitter_media(url, session=session)
        if tw_items:
            return tw_items
        try:
            direct = await extract_video_url_with_ytdlp(clean_url)
            if direct:
                return [("video", direct)]
        except _NoVideoInPostError:
            pass
        return [("reel", clean_url)]

    if SNAPCHAT_URL_RE.match(clean_url):
        snap_items = await resolve_snapchat_media(clean_url, session=session)
        if snap_items:
            return snap_items
        return [("reel", clean_url)]

    check_url = clean_url
    if TIKTOK_SHORT_URL_RE.match(clean_url) and session is not None:
        try:
            async with session.get(
                clean_url,
                headers={"User-Agent": "Mozilla/5.0"},
                allow_redirects=True,
                timeout=aiohttp.ClientTimeout(total=8),
            ) as resp:
                check_url = str(resp.url)
        except Exception:
            pass

    if TIKTOK_PHOTO_URL_RE.match(check_url):
        imgs = await resolve_tiktok_photo_images(check_url, session=session)
        if imgs:
            return [("image", img_url) for img_url in imgs]

    return [("reel", clean_url)]


async def probe_video_duration(file_path: Path) -> int | None:
    """Measure the real duration of a video file in seconds using `ffprobe` when available."""
    if not shutil.which("ffprobe") or not file_path.exists():
        return None
    try:
        proc = await asyncio.create_subprocess_exec(
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(file_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            **_subprocess_no_window_kwargs(),
        )
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=5)
        raw = stdout.decode("utf-8", errors="ignore").strip()
        if raw:
            val = float(raw)
            if val > 0:
                return max(1, min(600, math.ceil(val)))
    except Exception:
        pass
    return None


class LocalMediaDeliverer:
    """Manage the playback queue and local delivery to the PC overlay and/or Android TV (TvOverlay).

    Shared between host mode and relay client mode.
    """

    def __init__(
        self,
        config: BotConfig,
        emit_log: Callable[[str, int], None],
        on_pc_display: Callable[[PcDisplayPayload], None] | None = None,
    ) -> None:
        self.config = config
        self._emit_log = emit_log
        self._on_pc_display = on_pc_display
        self.http_session: aiohttp.ClientSession | None = None
        self.queue: asyncio.Queue[MediaJob] = asyncio.Queue()
        self.worker_task: asyncio.Task[None] | None = None
        self.web_runner: web.AppRunner | None = None
        self.hosted_files: dict[str, Path] = {}
        self.temp_dir = Path(tempfile.mkdtemp(prefix="screenpop-"))
        self.ffmpeg_encoder: str | None = None
        self._download_sem = asyncio.Semaphore(MAX_PARALLEL_DOWNLOADS)
        self._prefetch_tasks: set[asyncio.Task[Path]] = set()
        self._shield_paused_until = 0.0

    async def start(self) -> None:
        timeout = aiohttp.ClientTimeout(total=20)
        self.http_session = aiohttp.ClientSession(timeout=timeout)
        self.ffmpeg_encoder = await detect_ffmpeg_h264_encoder()
        if self.ffmpeg_encoder:
            try:
                await self._start_local_media_server()
            except OSError as exc:
                self._emit_log(
                    f"Local GIF media server (port {self.config.local_media_port}) unavailable: {exc}",
                    logging.WARNING,
                )
        self.worker_task = asyncio.create_task(self._queue_worker())

    async def stop(self) -> None:
        if self.worker_task:
            self.worker_task.cancel()
        for task in list(self._prefetch_tasks):
            task.cancel()
        if self.web_runner:
            await self.web_runner.cleanup()
        if self.http_session:
            await self.http_session.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    async def enqueue(self, job: MediaJob) -> None:
        need_prefetch = (
            (self.config.enable_pc and self._on_pc_display is not None)
            or (self.config.enable_shield and job.media_type in ("video", "reel"))
        )
        if need_prefetch and job.prefetch is None:
            task = asyncio.create_task(self._prefetch_download(job))
            self._prefetch_tasks.add(task)
            task.add_done_callback(self._prefetch_tasks.discard)
            job.prefetch = task
        await self.queue.put(job)

    async def _prefetch_download(self, job: MediaJob) -> Path:
        async with self._download_sem:
            return await self._download_to_temp(job.media_url, job.media_type)

    async def _get_downloaded_file(self, job: MediaJob) -> Path:
        if job.prefetch is not None:
            return await job.prefetch
        return await self._download_to_temp(job.media_url, job.media_type)

    async def _get_prefetched_file(self, job: MediaJob) -> Path | None:
        if job.prefetch is None:
            return None
        try:
            return await job.prefetch
        except Exception:
            return None

    @staticmethod
    def _cleanup_prefetch(job: MediaJob) -> None:
        task = job.prefetch
        if task is None:
            return
        if not task.done():
            task.cancel()
        elif not task.cancelled() and task.exception() is None:
            _safe_unlink(task.result())

    def _shield_is_paused(self) -> bool:
        return asyncio.get_running_loop().time() < self._shield_paused_until

    def _handle_shield_error(self, exc: Exception) -> None:
        if isinstance(exc, (aiohttp.ClientConnectionError, asyncio.TimeoutError, OSError)):
            self._shield_paused_until = asyncio.get_running_loop().time() + SHIELD_RETRY_DELAY
            reason = str(exc) or exc.__class__.__name__
            self._emit_log(
                f"TV / Shield unreachable ({self.config.shield_ip}:{self.config.shield_port} — {reason}). "
                f"Pausing TV sends for {int(SHIELD_RETRY_DELAY)}s. "
                "Disable \"Android TV / Shield\" if you don't use it on this PC.",
                logging.WARNING,
            )
        else:
            self._emit_log(f"TV send error: {exc}", logging.ERROR)

    async def _start_local_media_server(self) -> None:
        app = web.Application()
        app.router.add_get("/media/{filename}", self._handle_media_request)
        self.web_runner = web.AppRunner(app, access_log=None)
        await self.web_runner.setup()
        site = web.TCPSite(self.web_runner, "0.0.0.0", self.config.local_media_port)
        await site.start()

    async def _handle_media_request(self, request: web.Request) -> web.StreamResponse:
        filename = request.match_info["filename"]
        file_path = self.hosted_files.get(filename)
        if not file_path or not file_path.exists():
            raise web.HTTPNotFound()
        return web.FileResponse(path=file_path, headers={"Content-Type": "video/mp4"})

    async def _download_to_temp(self, url: str, media_type: MediaType) -> Path:
        assert self.http_session is not None
        if not url.lower().startswith(("http://", "https://")):
            raise ValueError("Media URL rejected (only http/https URLs are allowed).")

        if media_type == "reel":
            # Handle TikTok /photo/, Twitter/X, and Snapchat directly when needed
            if TIKTOK_PHOTO_URL_RE.match(url):
                imgs = await resolve_tiktok_photo_images(url, session=self.http_session, max_images=1)
                if imgs:
                    return await self._download_to_temp(imgs[0], "image")
            if TWITTER_URL_RE.match(url):
                tw_items = await resolve_twitter_media(url, session=self.http_session, max_items=1)
                if tw_items:
                    return await self._download_to_temp(tw_items[0][1], tw_items[0][0])
            if SNAPCHAT_URL_RE.match(url):
                snap_items = await resolve_snapchat_media(url, session=self.http_session)
                if snap_items:
                    return await self._download_to_temp(snap_items[0][1], snap_items[0][0])
            try:
                return await download_reel_with_ytdlp(url, self.temp_dir)
            except Exception as exc:
                err_low = str(exc).lower()
                if "tiktok.com" in url.lower() and "unsupported url" in err_low:
                    imgs = await resolve_tiktok_photo_images(
                        url, session=self.http_session, max_images=1
                    )
                    if imgs:
                        return await self._download_to_temp(imgs[0], "image")
                if INSTAGRAM_URL_RE.match(url) and "no video in this post" in err_low:
                    img_url = await resolve_instagram_photo_url(url, session=self.http_session)
                    if img_url:
                        return await self._download_to_temp(img_url, "image")
                raise

        headers = {"User-Agent": "Mozilla/5.0"}
        async with self.http_session.get(url, headers=headers) as resp:
            resp.raise_for_status()
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if media_type in ("video", "gifv") and "text/html" in ctype:
                raise ValueError("The link returned an HTML page instead of a video.")
            ext = _guess_extension(url, media_type, ctype)
            path = self.temp_dir / f"dl-{uuid.uuid4().hex}{ext}"
            total = 0
            chunks: list[bytes] = []
            async for chunk in resp.content.iter_chunked(65536):
                total += len(chunk)
                if total > MAX_DOWNLOAD_BYTES:
                    raise ValueError("File is too large (> 50 MB).")
                chunks.append(chunk)
            path.write_bytes(b"".join(chunks))
            return path

    async def _prepare_image_field(self, image_url: str, downloaded_path: Path | None) -> str:
        if self.config.image_mode != "base64":
            return image_url
        if downloaded_path and downloaded_path.exists():
            data = downloaded_path.read_bytes()
        else:
            assert self.http_session is not None
            async with self.http_session.get(image_url) as resp:
                resp.raise_for_status()
                data = await resp.read()
        return base64.b64encode(data).decode("ascii")

    async def _convert_gif_to_hosted_mp4(
        self, gif_url: str, duration: int, downloaded_gif: Path | None
    ) -> tuple[str, str, Path]:
        assert self.ffmpeg_encoder is not None

        token = uuid.uuid4().hex
        cleanup_input = False
        if downloaded_gif and downloaded_gif.exists():
            gif_path = downloaded_gif
        else:
            gif_path = await self._download_to_temp(gif_url, "gif")
            cleanup_input = True

        mp4_filename = f"{token}.mp4"
        mp4_path = self.temp_dir / mp4_filename
        intermediate_path: Path | None = None

        def encode_cmd(src: Path, dst: Path, loop: bool) -> list[str]:
            cmd = ["ffmpeg", "-y"]
            if loop:
                cmd += ["-stream_loop", "-1"]
            cmd += ["-i", str(src)]
            if loop:
                cmd += ["-t", str(duration + 1)]
            cmd += [
                "-movflags",
                "+faststart",
                "-pix_fmt",
                "yuv420p",
                "-vf",
                "scale=trunc(iw/2)*2:trunc(ih/2)*2",
                "-c:v",
                self.ffmpeg_encoder,
            ]
            if self.ffmpeg_encoder == "libx264":
                cmd += ["-preset", "ultrafast"]
            cmd += ["-an", str(dst)]
            return cmd

        async def run_ffmpeg(cmd: list[str], dst: Path) -> None:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
                **_subprocess_no_window_kwargs(),
            )
            _, stderr = await proc.communicate()
            if proc.returncode != 0 or not dst.exists():
                err = stderr.decode("utf-8", errors="ignore").strip()[-300:]
                raise RuntimeError(f"GIF -> MP4 conversion failed: {err}")

        try:
            if _is_webp_file(gif_path):
                # -stream_loop bloque ffmpeg sur les WebP animés : on encode une
                # passe en MP4, puis on boucle ce MP4 sans réencoder.
                intermediate_path = self.temp_dir / f"{token}-once.mp4"
                await run_ffmpeg(encode_cmd(gif_path, intermediate_path, loop=False), intermediate_path)
                loop_cmd = [
                    "ffmpeg", "-y", "-stream_loop", "-1", "-i", str(intermediate_path),
                    "-t", str(duration + 1), "-movflags", "+faststart", "-c", "copy", "-an", str(mp4_path),
                ]
                await run_ffmpeg(loop_cmd, mp4_path)
            else:
                await run_ffmpeg(encode_cmd(gif_path, mp4_path, loop=True), mp4_path)
        finally:
            _safe_unlink(intermediate_path)
            if cleanup_input:
                _safe_unlink(gif_path)

        lan_ip = detect_lan_ip(
            self.config.shield_ip, self.config.shield_port, self.config.local_media_host
        )
        self.hosted_files[mp4_filename] = mp4_path
        local_url = f"http://{lan_ip}:{self.config.local_media_port}/media/{mp4_filename}"
        return local_url, mp4_filename, mp4_path

    async def _send_to_shield(
        self, job: MediaJob, duration: int, downloaded_path: Path | None
    ) -> tuple[str, str | None, Path | None]:
        assert self.http_session is not None
        if not self.config.shield_ip:
            raise RuntimeError("SHIELD_IP is not configured.")

        hosted_key: str | None = None
        hosted_path: Path | None = None
        sent_as: str = job.media_type

        if job.media_type in ("video", "gifv"):
            payload_media_key = "video"
            payload_media_value = job.media_url
        elif job.media_type == "reel":
            if downloaded_path and downloaded_path.exists() and self.web_runner:
                mp4_filename = f"reel-{uuid.uuid4().hex}{downloaded_path.suffix or '.mp4'}"
                mp4_copy = self.temp_dir / mp4_filename
                shutil.copy2(downloaded_path, mp4_copy)
                lan_ip = detect_lan_ip(
                    self.config.shield_ip, self.config.shield_port, self.config.local_media_host
                )
                self.hosted_files[mp4_filename] = mp4_copy
                hosted_key = mp4_filename
                hosted_path = mp4_copy
                payload_media_key = "video"
                payload_media_value = f"http://{lan_ip}:{self.config.local_media_port}/media/{mp4_filename}"
                sent_as = "reel->mp4"
            else:
                raise RuntimeError("Cannot send Reel to TV (local media server unavailable).")
        elif job.media_type == "gif" and self.ffmpeg_encoder and self.web_runner:
            try:
                local_url, hosted_key, hosted_path = await self._convert_gif_to_hosted_mp4(
                    job.media_url, duration, downloaded_path
                )
                payload_media_key = "video"
                payload_media_value = local_url
                sent_as = "gif->mp4"
            except Exception as exc:
                self._emit_log(f"GIF -> MP4 conversion failed ({exc}), falling back to static image.", logging.WARNING)
                payload_media_key = "image"
                payload_media_value = await self._prepare_image_field(job.media_url, downloaded_path)
                sent_as = "image"
        else:
            payload_media_key = "image"
            payload_media_value = await self._prepare_image_field(job.media_url, downloaded_path)

        payload: dict[str, object] = {
            "appTitle": "Discord",
            payload_media_key: payload_media_value,
            "seconds": duration,
            "corner": self.config.overlay_corner,
        }
        if self.config.show_author:
            payload["title"] = job.author
            if job.caption:
                payload["message"] = job.caption

        async with self.http_session.post(
            self.config.tvoverlay_url, json=payload, timeout=SHIELD_TIMEOUT
        ) as resp:
            body = await resp.text()
            if resp.status >= 400:
                if hosted_key:
                    self.hosted_files.pop(hosted_key, None)
                _safe_unlink(hosted_path)
                raise RuntimeError(f"TvOverlay HTTP {resp.status}: {body}")

        return sent_as, hosted_key, hosted_path

    async def _safe_react(self, message: discord.Message | None, emoji: str) -> None:
        if message is None:
            return
        try:
            await message.add_reaction(emoji)
        except discord.HTTPException:
            pass

    async def _queue_worker(self) -> None:
        loop = asyncio.get_running_loop()
        while True:
            job = await self.queue.get()
            hosted_key: str | None = None
            hosted_path: Path | None = None
            pc_file: Path | None = None
            shield_task: asyncio.Task[tuple[str, str | None, Path | None]] | None = None
            try:
                use_pc = self.config.enable_pc and self._on_pc_display is not None
                use_shield = self.config.enable_shield and not self._shield_is_paused()

                if not use_shield and not use_pc:
                    continue

                is_real_video = job.media_type in ("video", "reel")
                # Photos & GIFs (y compris Tenor gifv) gardent DISPLAY_SECONDS ;
                # les vraies vidéos et Reels jouent leur durée réelle.
                probed_duration: int | None = None
                if use_pc or (use_shield and is_real_video):
                    try:
                        pc_file = await self._get_downloaded_file(job)
                        if job.media_type == "reel" and pc_file.suffix.lower() in IMAGE_EXTENSIONS:
                            job.media_type = "image"
                            is_real_video = False
                        elif job.media_type == "reel" and pc_file.suffix.lower() in GIF_EXTENSIONS:
                            # Photo TikTok/Instagram servie en WebP : traitée comme un GIF
                            job.media_type = "gif"
                            is_real_video = False
                        if is_real_video:
                            probed_duration = await probe_video_duration(pc_file)
                    except Exception as exc:
                        if use_pc:
                            self._emit_log(f"Media download error: {exc}", logging.ERROR)

                if is_real_video:
                    pc_duration = 0  # 0 = play full natural duration on PC
                    tv_duration = probed_duration or max(15, self.config.video_display_seconds)
                else:
                    pc_duration = self.config.display_seconds
                    tv_duration = self.config.display_seconds

                pc_ok = False
                shield_ok = False
                shown_at: float | None = None
                pc_done_event = asyncio.Event()

                def on_pc_closed() -> None:
                    if not loop.is_closed():
                        loop.call_soon_threadsafe(pc_done_event.set)

                # La TV est servie en parallèle : une TV lente/injoignable ne retarde plus le PC
                if use_shield:
                    shield_task = asyncio.create_task(
                        self._send_to_shield(job, tv_duration, pc_file)
                    )

                if use_pc and pc_file is not None:
                    try:
                        assert self._on_pc_display is not None
                        pc_media_type: MediaType = "video" if job.media_type == "reel" else job.media_type
                        self._on_pc_display(
                            PcDisplayPayload(
                                media_type=pc_media_type,
                                file_path=pc_file,
                                author=job.author if self.config.show_author else "",
                                caption=job.caption if self.config.show_author else "",
                                duration=pc_duration,
                                corner=self.config.overlay_corner,
                                play_sound=self.config.pc_video_sound,
                                volume=self.config.pc_video_volume,
                                width=self.config.pc_overlay_width,
                                height=self.config.pc_overlay_height,
                                pos_x=self.config.pc_overlay_x,
                                pos_y=self.config.pc_overlay_y,
                                done_callback=on_pc_closed,
                            )
                        )
                        pc_ok = True
                        shown_at = loop.time()
                        dur_txt = (
                            f"{probed_duration}s" if (is_real_video and probed_duration)
                            else "video duration" if is_real_video
                            else f"{pc_duration}s"
                        )
                        self._emit_log(f"Displayed on PC ({job.media_type}, {dur_txt})", logging.INFO)
                    except Exception as exc:
                        self._emit_log(f"PC display error: {exc}", logging.ERROR)

                if shield_task is not None:
                    try:
                        sent_as, hosted_key, hosted_path = await shield_task
                        shield_ok = True
                        if shown_at is None:
                            shown_at = loop.time()
                        self._emit_log(f"Sent to TV ({sent_as}, {tv_duration}s)", logging.INFO)
                    except Exception as exc:
                        self._handle_shield_error(exc)

                if pc_ok or shield_ok:
                    emoji = "🎬" if job.media_type in ("video", "gif", "gifv", "reel") else "📺"
                    await self._safe_react(job.message, emoji)
                    if pc_ok:
                        # Attend la fermeture réelle de l'overlay PC (fin de la vidéo ou clic sur ✕)
                        max_wait = (
                            (probed_duration + 15)
                            if probed_duration
                            else (600 if is_real_video else pc_duration + 5)
                        )
                        try:
                            await asyncio.wait_for(pc_done_event.wait(), timeout=max_wait)
                        except asyncio.TimeoutError:
                            pass
                        await asyncio.sleep(DISPLAY_GAP_SECONDS)
                    else:
                        remaining = tv_duration + DISPLAY_GAP_SECONDS - (loop.time() - (shown_at or loop.time()))
                        if remaining > 0:
                            await asyncio.sleep(remaining)
                else:
                    await self._safe_react(job.message, "❌")
            finally:
                if shield_task is not None and not shield_task.done():
                    shield_task.cancel()
                if hosted_key:
                    self.hosted_files.pop(hosted_key, None)
                _safe_unlink(hosted_path)
                _safe_unlink(pc_file)
                self._cleanup_prefetch(job)
                self.queue.task_done()


class RelayServer:
    """Embedded WebSocket relay server with optional Cloudflare Quick Tunnel for broadcasting to clients."""

    def __init__(
        self,
        config: BotConfig,
        emit_log: Callable[[str, int], None],
        on_clients_change: Callable[[int], None] | None = None,
        on_presence_change: Callable[[list[str]], None] | None = None,
        on_tunnel_url: Callable[[str], None] | None = None,
    ) -> None:
        self.config = config
        self._emit_log = emit_log
        self._on_clients_change = on_clients_change
        self._on_presence_change = on_presence_change
        self._on_tunnel_url = on_tunnel_url
        self._runner: web.AppRunner | None = None
        self._clients: dict[web.WebSocketResponse, str] = {}
        self._tunnel_proc: asyncio.subprocess.Process | None = None
        self._tunnel_task: asyncio.Task[None] | None = None
        self.public_ws_url: str = ""
        self._hosted_media: dict[str, Path] = {}
        self.media_dir = Path(tempfile.mkdtemp(prefix="screenpop-relay-"))

    def get_public_http_base(self) -> str:
        """Return the public HTTPS/HTTP base URL of this relay server (e.g. Render URL or Cloudflare tunnel)."""
        for env_key in ("PUBLIC_BASE_URL", "RENDER_EXTERNAL_URL"):
            val = os.getenv(env_key, "").strip().rstrip("/")
            if val.startswith(("http://", "https://")):
                return val
        if self.public_ws_url:
            base = self.public_ws_url.replace("wss://", "https://", 1).replace("ws://", "http://", 1)
            if base.endswith("/ws"):
                base = base[:-3]
            return base.rstrip("/")
        return ""

    def host_temp_media(self, path: Path, ttl: int = 180) -> str | None:
        """Expose a temporary merged MP4 via `/media/<token>` and auto-delete it after `ttl` seconds."""
        base = self.get_public_http_base()
        if not base or not path.exists():
            return None
        suffix = path.suffix.lower() or ".mp4"
        token = f"{secrets.token_urlsafe(16)}{suffix}"
        self._hosted_media[token] = path

        def _expire() -> None:
            old = self._hosted_media.pop(token, None)
            _safe_unlink(old)

        try:
            asyncio.get_running_loop().call_later(ttl, _expire)
        except RuntimeError:
            pass
        return f"{base}/media/{token}"

    async def _handle_hosted_media(self, request: web.Request) -> web.StreamResponse:
        token = request.match_info["token"]
        path = self._hosted_media.get(token)
        if not path or not path.exists():
            raise web.HTTPNotFound()
        return web.FileResponse(path=path, headers={"Content-Type": "video/mp4"})

    @property
    def client_count(self) -> int:
        return len(self._clients)

    @property
    def connected_names(self) -> list[str]:
        return list(self._clients.values())

    def _notify_clients(self) -> None:
        if self._on_clients_change:
            self._on_clients_change(len(self._clients))
        if self._on_presence_change:
            self._on_presence_change(self.connected_names)

    async def start(self) -> None:
        app = web.Application()
        app.router.add_get("/", self._handle_health)
        app.router.add_get("/ws", self._handle_ws)
        app.router.add_get("/media/{token}", self._handle_hosted_media)
        self._runner = web.AppRunner(app, access_log=None)
        await self._runner.setup()
        site = web.TCPSite(self._runner, "0.0.0.0", self.config.relay_port)
        await site.start()

        lan_ip = detect_lan_ip()
        local_ws = f"ws://{lan_ip}:{self.config.relay_port}/ws"
        self._emit_log(f"Relay server listening on {local_ws}", logging.INFO)
        if self._on_tunnel_url:
            self._on_tunnel_url(local_ws)

        if self.config.enable_tunnel:
            self._tunnel_task = asyncio.create_task(self._start_cloudflare_tunnel())

    async def stop(self) -> None:
        if self._tunnel_task:
            self._tunnel_task.cancel()
        if self._tunnel_proc and self._tunnel_proc.returncode is None:
            try:
                self._tunnel_proc.terminate()
                await asyncio.wait_for(self._tunnel_proc.wait(), timeout=2)
            except Exception:
                try:
                    self._tunnel_proc.kill()
                except Exception:
                    pass
        self._tunnel_proc = None

        for ws in list(self._clients.keys()):
            try:
                await ws.close()
            except Exception:
                pass
        self._clients.clear()
        self._notify_clients()

        if self._runner:
            await self._runner.cleanup()
            self._runner = None
        for p in list(self._hosted_media.values()):
            _safe_unlink(p)
        self._hosted_media.clear()
        shutil.rmtree(self.media_dir, ignore_errors=True)
        self.public_ws_url = ""

    async def _handle_health(self, request: web.Request) -> web.Response:
        return web.Response(text=f"ScreenPop Relay OK ({len(self._clients)} online)")

    async def broadcast_presence(self) -> None:
        names = self.connected_names
        payload = {"type": "presence", "users": names}
        dead: list[web.WebSocketResponse] = []
        for ws in list(self._clients.keys()):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._clients.pop(ws, None)
        if dead:
            self._notify_clients()

    async def _handle_ws(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=25)
        await ws.prepare(request)
        client_name = "Friend"

        try:
            auth_msg = await asyncio.wait_for(ws.receive_json(), timeout=8)
            if not isinstance(auth_msg, dict) or auth_msg.get("type") != "auth":
                await ws.close(code=4000, message=b"Auth required")
                return ws

            provided_pw = str(auth_msg.get("password", ""))
            expected_pw = self.config.relay_password
            if expected_pw and not hmac.compare_digest(provided_pw, expected_pw):
                await ws.send_json({"type": "error", "message": "Incorrect password"})
                await ws.close(code=4001, message=b"Invalid password")
                self._emit_log("Connection refused: incorrect password.", logging.WARNING)
                return ws

            client_name = str(auth_msg.get("name", "Friend")).strip()[:40] or "Friend"
            self._clients[ws] = client_name
            self._notify_clients()
            await ws.send_json(
                {
                    "type": "welcome",
                    "message": "Connected to ScreenPop",
                    "users": self.connected_names,
                }
            )
            await self.broadcast_presence()
            self._emit_log(f"Client connected: {client_name} (total: {len(self._clients)})", logging.INFO)

            async for msg in ws:
                if msg.type == aiohttp.WSMsgType.TEXT:
                    try:
                        data = json.loads(msg.data)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(data, dict) and data.get("type") == "rename":
                        new_name = str(data.get("name", "")).strip()[:40]
                        if new_name and new_name != self._clients.get(ws):
                            old_name = self._clients.get(ws, client_name)
                            client_name = new_name
                            self._clients[ws] = new_name
                            self._notify_clients()
                            await self.broadcast_presence()
                            self._emit_log(f"Client renamed: {old_name} -> {new_name}", logging.INFO)
                elif msg.type == aiohttp.WSMsgType.ERROR:
                    break
        except asyncio.TimeoutError:
            await ws.close(code=4002, message=b"Auth timeout")
        except Exception:
            pass
        finally:
            if ws in self._clients:
                del self._clients[ws]
                self._notify_clients()
                await self.broadcast_presence()
                self._emit_log(
                    f"Client disconnected: {client_name} (remaining: {len(self._clients)})",
                    logging.INFO,
                )
        return ws

    async def broadcast_media(self, job: MediaJob) -> int:
        if not self._clients:
            return 0
        payload = {
            "type": "media",
            "media_type": job.media_type,
            "url": job.media_url,
            "author": job.author,
            "caption": job.caption,
        }
        sent = 0
        dead: list[web.WebSocketResponse] = []
        for ws in list(self._clients.keys()):
            try:
                await ws.send_json(payload)
                sent += 1
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._clients.pop(ws, None)
        if dead:
            self._notify_clients()
        return sent

    async def _start_cloudflare_tunnel(self) -> None:
        cf_bin = find_cloudflared()
        if not cf_bin:
            self._emit_log(
                "cloudflared not found: relay accessible on local network only. "
                "(Install cloudflared for an automatic public tunnel.)",
                logging.WARNING,
            )
            return

        self._emit_log("Starting public Cloudflare tunnel...", logging.INFO)
        try:
            proc = await asyncio.create_subprocess_exec(
                cf_bin,
                "tunnel",
                "--no-autoupdate",
                "--url",
                f"http://127.0.0.1:{self.config.relay_port}",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                **_subprocess_no_window_kwargs(),
            )
            self._tunnel_proc = proc
            assert proc.stdout is not None
            async for raw_line in proc.stdout:
                line = raw_line.decode("utf-8", errors="ignore")
                match = TRYCLOUDFLARE_RE.search(line)
                if match and not self.public_ws_url:
                    https_url = match.group(0)
                    wss_url = https_url.replace("https://", "wss://", 1) + "/ws"
                    self.public_ws_url = wss_url
                    self._emit_log(f"Cloudflare tunnel ready: {wss_url}", logging.INFO)
                    if self._on_tunnel_url:
                        self._on_tunnel_url(wss_url)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self._emit_log(f"Cloudflare tunnel error: {exc}", logging.ERROR)


class ShieldMediaBot(discord.Client):
    """Host mode Discord client that listens to a channel, displays media locally, and relays it to clients."""

    def __init__(
        self,
        config: BotConfig,
        on_log: Callable[[str], None] | None = None,
        on_status: Callable[[str, str], None] | None = None,
        on_pc_display: Callable[[PcDisplayPayload], None] | None = None,
        on_clients_change: Callable[[int], None] | None = None,
        on_tunnel_url: Callable[[str], None] | None = None,
    ) -> None:
        intents = discord.Intents.default()
        intents.message_content = True
        super().__init__(intents=intents)
        self.config = config
        self._on_log = on_log
        self._on_status = on_status
        self.deliverer = LocalMediaDeliverer(
            config=config, emit_log=self._emit_log, on_pc_display=on_pc_display
        )
        self.relay = RelayServer(
            config=config,
            emit_log=self._emit_log,
            on_clients_change=on_clients_change,
            on_tunnel_url=on_tunnel_url,
        )
        self._seen_keys_set: set[tuple[int, str]] = set()
        self._seen_keys_order: deque[tuple[int, str]] = deque()

    def _emit_log(self, message: str, level: int = logging.INFO) -> None:
        log.log(level, message)
        if self._on_log:
            self._on_log(message)

    def _emit_status(self, state: str, detail: str = "") -> None:
        if self._on_status:
            self._on_status(state, detail)

    async def setup_hook(self) -> None:
        await self.deliverer.start()
        if self.config.enable_relay:
            try:
                await self.relay.start()
            except OSError as exc:
                self._emit_log(
                    f"Unable to start relay server (port {self.config.relay_port}): {exc}",
                    logging.ERROR,
                )

    async def close(self) -> None:
        await self.relay.stop()
        await self.deliverer.stop()
        await super().close()
        self._emit_status("stopped", "Stopped")

    async def on_ready(self) -> None:
        user_label = str(self.user) if self.user else "ScreenPop"
        self._emit_status("online", f"Host online ({user_label})")
        self._emit_log(f"Connected to Discord: {user_label}")
        self._emit_log(f"Watching channel: {self.config.discord_channel_id}")
        await self.update_discord_presence(self.relay.connected_names)

    def schedule_discord_presence(self, users: list[str]) -> None:
        if not self.is_ready() or self.is_closed():
            return
        try:
            asyncio.create_task(self.update_discord_presence(users))
        except RuntimeError:
            pass

    async def update_discord_presence(self, users: list[str]) -> None:
        if not self.is_ready() or self.is_closed():
            return
        if not users:
            text = "no one online"
        elif len(users) <= 3:
            text = f"{len(users)} online: {', '.join(users)}"
        else:
            shown = ", ".join(users[:3])
            text = f"{len(users)} online: {shown} +{len(users) - 3}"
        try:
            await self.change_presence(
                activity=discord.Activity(type=discord.ActivityType.watching, name=text)
            )
        except Exception:
            pass

    def _mark_seen(self, message_id: int, url: str) -> bool:
        key = (message_id, url)
        if key in self._seen_keys_set:
            return False
        self._seen_keys_set.add(key)
        self._seen_keys_order.append(key)
        while len(self._seen_keys_order) > 500:
            oldest = self._seen_keys_order.popleft()
            self._seen_keys_set.discard(oldest)
        return True

    async def _dispatch_job(self, job: MediaJob) -> None:
        # 1. Diffuse instantanément à tous les amis connectés
        if self.config.enable_relay and self.relay.client_count > 0:
            sent = await self.relay.broadcast_media(job)
            if sent > 0:
                self._emit_log(f"Broadcasted to {sent} connected client(s).")
                if not self.config.enable_pc and not self.config.enable_shield and job.message:
                    emoji = "🎬" if job.media_type in ("video", "gif") else "📺"
                    try:
                        await job.message.add_reaction(emoji)
                    except discord.HTTPException:
                        pass

        # 2. Affiche localement sur l'hôte (PC et/ou TV) si activé
        await self.deliverer.enqueue(job)

    async def _enqueue_message_media(self, message: discord.Message) -> None:
        if message.author.bot:
            return
        if message.channel.id != self.config.discord_channel_id:
            return

        media_items = extract_media(message)
        if not media_items:
            return

        caption = strip_urls_from_caption(
            message.content.strip(), [u for _, u in media_items]
        )
        has_reel = any(mt == "reel" for mt, _ in media_items)
        if has_reel:
            self._mark_seen(message.id, "__reel_msg__")

        for media_type, url in media_items:
            if not self._mark_seen(message.id, url):
                continue
            resolved_items: list[tuple[MediaType, str]]
            if media_type == "reel":
                self._emit_log(f"Resolving link sent by {message.author.display_name}...")
                resolved_items = await resolve_reel_for_broadcast(
                    url, self.deliverer.http_session, relay=self.relay
                )
            else:
                resolved_items = [(media_type, url)]

            for final_type, final_url in resolved_items:
                self._emit_log(f"Media received ({final_type}) from {message.author.display_name}")
                await self._dispatch_job(
                    MediaJob(
                        message=message,
                        media_type=final_type,
                        media_url=final_url,
                        author=message.author.display_name,
                        caption=caption,
                    )
                )

    async def on_message(self, message: discord.Message) -> None:
        if not message.author.bot and message.channel.id == self.config.discord_channel_id:
            cmd = message.content.strip().lower()
            if cmd in ("!who", "!qui", "!online", "!enligne"):
                users = self.relay.connected_names
                if users:
                    reply = f"👥 **ScreenPop online ({len(users)}):** {', '.join(users)}"
                else:
                    reply = "👥 Nobody currently has ScreenPop open."
                try:
                    await message.channel.send(reply)
                except discord.HTTPException:
                    pass
                return
        await self._enqueue_message_media(message)

    async def on_message_edit(self, before: discord.Message, after: discord.Message) -> None:
        if (after.id, "__reel_msg__") in self._seen_keys_set:
            return
        if len(after.embeds) > len(before.embeds):
            await self._enqueue_message_media(after)

    async def enqueue_manual_test(self, media_type: MediaType, url: str) -> None:
        await self._dispatch_job(
            MediaJob(
                message=None,
                media_type=media_type,
                media_url=url,
                author="ScreenPop Test",
                caption="",
            )
        )


class RelayClient:
    """Client mode WebSocket receiver that connects to a ScreenPop relay server without a Discord token."""

    def __init__(
        self,
        config: BotConfig,
        on_log: Callable[[str], None] | None = None,
        on_status: Callable[[str, str], None] | None = None,
        on_pc_display: Callable[[PcDisplayPayload], None] | None = None,
        on_presence: Callable[[list[str]], None] | None = None,
    ) -> None:
        self.config = config
        self._on_log = on_log
        self._on_status = on_status
        self._on_presence = on_presence
        self.deliverer = LocalMediaDeliverer(
            config=config, emit_log=self._emit_log, on_pc_display=on_pc_display
        )
        self._stop_event = asyncio.Event()
        self._ws: aiohttp.ClientWebSocketResponse | None = None

    def _emit_presence(self, users: list[str]) -> None:
        if self._on_presence:
            self._on_presence(users)

    async def send_rename(self, name: str) -> None:
        clean = name.strip()[:40] or socket.gethostname()
        if self._ws and not self._ws.closed:
            try:
                await self._ws.send_json({"type": "rename", "name": clean})
            except Exception:
                pass

    def _emit_log(self, message: str, level: int = logging.INFO) -> None:
        log.log(level, message)
        if self._on_log:
            self._on_log(message)

    def _emit_status(self, state: str, detail: str = "") -> None:
        if self._on_status:
            self._on_status(state, detail)

    async def enqueue_manual_test(self, media_type: MediaType, url: str) -> None:
        await self.deliverer.enqueue(
            MediaJob(
                message=None,
                media_type=media_type,
                media_url=url,
                author="ScreenPop Test",
                caption="",
            )
        )

    async def stop(self) -> None:
        self._stop_event.set()
        if self._ws and not self._ws.closed:
            try:
                await self._ws.close()
            except Exception:
                pass

    async def run(self) -> None:
        ws_url, embedded_pw = parse_invite_string(self.config.client_server_url)
        password = self.config.client_password or embedded_pw
        if not ws_url:
            self._emit_status("error", "Missing server address")
            self._emit_log("Enter your host's invite link before connecting.", logging.ERROR)
            return

        await self.deliverer.start()
        try:
            while not self._stop_event.is_set():
                try:
                    self._emit_status("starting", "Connecting to server...")
                    self._emit_log(f"Connecting to relay server: {ws_url}")
                    assert self.deliverer.http_session is not None
                    async with self.deliverer.http_session.ws_connect(
                        ws_url, heartbeat=25, timeout=15
                    ) as ws:
                        self._ws = ws
                        display_name = self.config.client_name.strip()[:40] or socket.gethostname()
                        await ws.send_json(
                            {
                                "type": "auth",
                                "password": password,
                                "name": display_name,
                            }
                        )

                        async for msg in ws:
                            if self._stop_event.is_set():
                                break
                            if msg.type == aiohttp.WSMsgType.TEXT:
                                try:
                                    data = json.loads(msg.data)
                                except json.JSONDecodeError:
                                    continue
                                msg_type = data.get("type")
                                if msg_type == "welcome":
                                    self._emit_status("online", "Connected")
                                    self._emit_log("Connected! Waiting for Discord photos and videos...")
                                    if isinstance(data.get("users"), list):
                                        self._emit_presence([str(u) for u in data["users"]])
                                elif msg_type == "presence":
                                    if isinstance(data.get("users"), list):
                                        self._emit_presence([str(u) for u in data["users"]])
                                elif msg_type == "error":
                                    err = str(data.get("message", "Authentication error"))
                                    self._emit_status("error", err)
                                    self._emit_log(f"Server: {err}", logging.ERROR)
                                    self._stop_event.set()
                                    break
                                elif msg_type == "media":
                                    mtype = data.get("media_type")
                                    murl = str(data.get("url", ""))
                                    if mtype in ("image", "gif") and _url_has_extension(murl, GIF_EXTENSIONS):
                                        mtype = "gif"
                                        murl = _animated_proxy_url(murl)
                                    if mtype in ("image", "gif", "gifv", "video", "reel") and murl.startswith(
                                        ("http://", "https://")
                                    ):
                                        author = str(data.get("author", "Discord"))
                                        caption = str(data.get("caption", ""))
                                        self._emit_log(f"Received ({mtype}) from {author}")
                                        await self.deliverer.enqueue(
                                            MediaJob(
                                                message=None,
                                                media_type=mtype,
                                                media_url=murl,
                                                author=author,
                                                caption=caption,
                                            )
                                        )
                            elif msg.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.ERROR):
                                break

                        if ws.close_code == 4001:
                            self._emit_status("error", "Incorrect password")
                            self._stop_event.set()
                            break
                except asyncio.CancelledError:
                    break
                except Exception as exc:
                    if self._stop_event.is_set():
                        break
                    self._emit_status("starting", "Reconnecting in 5s...")
                    self._emit_log(f"Connection lost ({exc}) — retrying in 5s...", logging.WARNING)

                if not self._stop_event.is_set():
                    try:
                        await asyncio.wait_for(self._stop_event.wait(), timeout=5)
                    except asyncio.TimeoutError:
                        pass
        finally:
            self._ws = None
            self._emit_presence([])
            await self.deliverer.stop()
            if self._stop_event.is_set():
                self._emit_status("stopped", "Disconnected")


def main() -> None:
    """Run ScreenPop in CLI mode (host or client depending on `APP_MODE`)."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )
    config = load_config_from_env()
    if config.app_mode == "client":
        client = RelayClient(config=config)
        asyncio.run(client.run())
        return

    if not config.discord_token:
        raise ValueError("Missing required environment variable: DISCORD_TOKEN")
    if not config.discord_channel_id:
        raise ValueError("Missing required environment variable: DISCORD_CHANNEL_ID")
    bot = ShieldMediaBot(config=config)
    bot.run(config.discord_token, log_handler=None)


if __name__ == "__main__":
    main()
