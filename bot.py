import asyncio
import base64
import logging
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import uuid
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal
from urllib.parse import urlparse

import aiohttp
from aiohttp import web
import discord
from dotenv import load_dotenv

log = logging.getLogger("discord-shield-bot")

IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
GIF_EXTENSIONS = (".gif",)
VIDEO_EXTENSIONS = (".mp4", ".webm", ".mov", ".m4v", ".mkv", ".ts", ".m3u8", ".mpd")
VALID_CORNERS = {"top_start", "top_end", "bottom_start", "bottom_end"}

MediaType = Literal["image", "gif", "video"]

PROJECT_DIR = Path(__file__).resolve().parent
ENV_FILE = PROJECT_DIR / ".env"


@dataclass
class BotConfig:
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
    enable_shield: bool = True
    enable_pc: bool = True
    pc_video_sound: bool = True
    pc_overlay_width: int = 380
    pc_overlay_height: int = 300
    pc_overlay_x: int | None = None
    pc_overlay_y: int | None = None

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

    display_seconds = max(1, _parse_int(os.getenv("DISPLAY_SECONDS"), 5))
    video_seconds = max(1, _parse_int(os.getenv("VIDEO_DISPLAY_SECONDS"), display_seconds))
    corner = os.getenv("OVERLAY_CORNER", "bottom_end").strip()
    if corner not in VALID_CORNERS:
        corner = "bottom_end"

    image_mode = os.getenv("IMAGE_MODE", "url").strip().lower()
    if image_mode not in ("url", "base64"):
        image_mode = "url"

    return BotConfig(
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
        enable_shield=_parse_bool(os.getenv("ENABLE_SHIELD"), True),
        enable_pc=_parse_bool(os.getenv("ENABLE_PC"), True),
        pc_video_sound=_parse_bool(os.getenv("PC_VIDEO_SOUND"), True),
        pc_overlay_width=max(220, min(1400, _parse_int(os.getenv("PC_OVERLAY_WIDTH"), 380))),
        pc_overlay_height=max(160, min(1000, _parse_int(os.getenv("PC_OVERLAY_HEIGHT"), 300))),
        pc_overlay_x=_parse_optional_int(os.getenv("PC_OVERLAY_X")),
        pc_overlay_y=_parse_optional_int(os.getenv("PC_OVERLAY_Y")),
    )


def save_ui_settings_to_env(config: BotConfig, env_path: Path = ENV_FILE) -> None:
    """Met à jour les réglages modifiés dans l'UI dans .env sans toucher au reste du fichier."""
    updates = {
        "SHIELD_IP": config.shield_ip,
        "DISPLAY_SECONDS": str(config.display_seconds),
        "VIDEO_DISPLAY_SECONDS": str(config.video_display_seconds),
        "OVERLAY_CORNER": config.overlay_corner,
        "ENABLE_SHIELD": "true" if config.enable_shield else "false",
        "ENABLE_PC": "true" if config.enable_pc else "false",
        "PC_VIDEO_SOUND": "true" if config.pc_video_sound else "false",
        "PC_OVERLAY_WIDTH": str(config.pc_overlay_width),
        "PC_OVERLAY_HEIGHT": str(config.pc_overlay_height),
        "PC_OVERLAY_X": "" if config.pc_overlay_x is None else str(config.pc_overlay_x),
        "PC_OVERLAY_Y": "" if config.pc_overlay_y is None else str(config.pc_overlay_y),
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


@dataclass
class MediaJob:
    message: discord.Message | None
    media_type: MediaType
    media_url: str
    author: str
    caption: str


@dataclass
class PcDisplayPayload:
    media_type: MediaType
    file_path: Path
    author: str
    caption: str
    duration: int
    corner: str
    play_sound: bool
    width: int = 380
    height: int = 300
    pos_x: int | None = None
    pos_y: int | None = None


def _url_has_extension(url: str, extensions: tuple[str, ...]) -> bool:
    path = urlparse(url).path.lower()
    return path.endswith(extensions)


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
    if media_type == "video":
        return ".mp4"
    return ".jpg"


def is_gif_attachment(attachment: discord.Attachment) -> bool:
    if attachment.content_type and attachment.content_type.lower().startswith("image/gif"):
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

    for embed in message.embeds:
        if embed.video and embed.video.url and (
            embed.type == "gifv" or is_playable_video_url(embed.video.url)
        ):
            add("video", embed.video.url)
        elif embed.image and embed.image.url:
            kind: MediaType = "gif" if _url_has_extension(embed.image.url, GIF_EXTENSIONS) else "image"
            add(kind, embed.image.url)
        elif embed.type == "image" and embed.url:
            kind = "gif" if _url_has_extension(embed.url, GIF_EXTENSIONS) else "image"
            add(kind, embed.url)

    return items


def detect_lan_ip(target_ip: str, target_port: int, override_host: str = "") -> str:
    if override_host:
        return override_host
    if not target_ip:
        return "127.0.0.1"
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect((target_ip, target_port))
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


class ShieldMediaBot(discord.Client):
    def __init__(
        self,
        config: BotConfig,
        on_log: Callable[[str], None] | None = None,
        on_status: Callable[[str, str], None] | None = None,
        on_pc_display: Callable[[PcDisplayPayload], None] | None = None,
    ) -> None:
        intents = discord.Intents.default()
        intents.message_content = True
        super().__init__(intents=intents)
        self.config = config
        self._on_log = on_log
        self._on_status = on_status
        self._on_pc_display = on_pc_display
        self.http_session: aiohttp.ClientSession | None = None
        self.queue: asyncio.Queue[MediaJob] = asyncio.Queue()
        self.worker_task: asyncio.Task[None] | None = None
        self.web_runner: web.AppRunner | None = None
        self.hosted_files: dict[str, Path] = {}
        self.temp_dir = Path(tempfile.mkdtemp(prefix="shield-bot-"))
        self.ffmpeg_encoder: str | None = None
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
        timeout = aiohttp.ClientTimeout(total=20)
        self.http_session = aiohttp.ClientSession(timeout=timeout)
        self.ffmpeg_encoder = await detect_ffmpeg_h264_encoder()
        if self.ffmpeg_encoder:
            try:
                await self._start_local_media_server()
            except OSError as exc:
                self._emit_log(
                    f"Serveur local GIF (port {self.config.local_media_port}) indisponible : {exc}",
                    logging.WARNING,
                )
        self.worker_task = asyncio.create_task(self._queue_worker())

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

    async def close(self) -> None:
        if self.worker_task:
            self.worker_task.cancel()
        if self.web_runner:
            await self.web_runner.cleanup()
        if self.http_session:
            await self.http_session.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)
        await super().close()
        self._emit_status("stopped", "Arrêté")

    async def on_ready(self) -> None:
        user_label = str(self.user) if self.user else "Bot"
        self._emit_status("online", f"En ligne ({user_label})")
        self._emit_log(f"Connecté en tant que {user_label}")
        self._emit_log(f"Salon Discord surveillé : {self.config.discord_channel_id}")
        targets = []
        if self.config.enable_shield:
            targets.append(f"Shield ({self.config.shield_ip or 'IP non définie'})")
        if self.config.enable_pc:
            targets.append("PC")
        self._emit_log(f"Cibles actives : {', '.join(targets) if targets else 'Aucune'}")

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

    async def _enqueue_message_media(self, message: discord.Message) -> None:
        if message.author.bot:
            return
        if message.channel.id != self.config.discord_channel_id:
            return

        media_items = extract_media(message)
        if not media_items:
            return

        caption = message.content.strip()
        for media_type, url in media_items:
            if not self._mark_seen(message.id, url):
                continue
            await self.queue.put(
                MediaJob(
                    message=message,
                    media_type=media_type,
                    media_url=url,
                    author=message.author.display_name,
                    caption=caption,
                )
            )
            self._emit_log(f"Média reçu ({media_type}) de {message.author.display_name}")

    async def on_message(self, message: discord.Message) -> None:
        await self._enqueue_message_media(message)

    async def on_message_edit(self, before: discord.Message, after: discord.Message) -> None:
        if len(after.embeds) > len(before.embeds):
            await self._enqueue_message_media(after)

    async def enqueue_manual_test(self, media_type: MediaType, url: str) -> None:
        await self.queue.put(
            MediaJob(
                message=None,
                media_type=media_type,
                media_url=url,
                author="Test",
                caption="Test manuel depuis l'interface",
            )
        )

    async def _download_to_temp(self, url: str, media_type: MediaType) -> Path:
        assert self.http_session is not None
        async with self.http_session.get(url) as resp:
            resp.raise_for_status()
            ext = _guess_extension(url, media_type, resp.headers.get("Content-Type"))
            path = self.temp_dir / f"dl-{uuid.uuid4().hex}{ext}"
            path.write_bytes(await resp.read())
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

        cmd = [
            "ffmpeg",
            "-y",
            "-stream_loop",
            "-1",
            "-i",
            str(gif_path),
            "-t",
            str(duration + 1),
            "-movflags",
            "+faststart",
            "-pix_fmt",
            "yuv420p",
            "-vf",
            "scale=trunc(iw/2)*2:trunc(ih/2)*2",
            "-c:v",
            self.ffmpeg_encoder,
            "-an",
            str(mp4_path),
        ]
        if self.ffmpeg_encoder == "libx264":
            cmd.insert(-2, "-preset")
            cmd.insert(-2, "ultrafast")

        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
                **_subprocess_no_window_kwargs(),
            )
            _, stderr = await proc.communicate()
            if proc.returncode != 0 or not mp4_path.exists():
                err = stderr.decode("utf-8", errors="ignore").strip()[-300:]
                raise RuntimeError(f"Échec conversion GIF -> MP4 : {err}")
        finally:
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
            raise RuntimeError("SHIELD_IP n'est pas configurée.")

        hosted_key: str | None = None
        hosted_path: Path | None = None
        sent_as = job.media_type

        if job.media_type == "video":
            payload_media_key = "video"
            payload_media_value = job.media_url
        elif job.media_type == "gif" and self.ffmpeg_encoder and self.web_runner:
            try:
                local_url, hosted_key, hosted_path = await self._convert_gif_to_hosted_mp4(
                    job.media_url, duration, downloaded_path
                )
                payload_media_key = "video"
                payload_media_value = local_url
                sent_as = "gif->mp4"
            except Exception as exc:
                self._emit_log(f"Conversion GIF -> MP4 échouée ({exc}), envoi en image.", logging.WARNING)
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

        async with self.http_session.post(self.config.tvoverlay_url, json=payload) as resp:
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
        while True:
            job = await self.queue.get()
            hosted_key: str | None = None
            hosted_path: Path | None = None
            pc_file: Path | None = None
            try:
                use_shield = self.config.enable_shield
                use_pc = self.config.enable_pc and self._on_pc_display is not None

                if not use_shield and not use_pc:
                    self._emit_log("Aucune cible active (Shield et PC désactivés) : média ignoré.")
                    continue

                duration = (
                    self.config.video_display_seconds
                    if job.media_type in ("video", "gif")
                    else self.config.display_seconds
                )

                pc_ok = False
                shield_ok = False
                sent_as: str = job.media_type

                if use_pc:
                    try:
                        pc_file = await self._download_to_temp(job.media_url, job.media_type)
                        assert self._on_pc_display is not None
                        self._on_pc_display(
                            PcDisplayPayload(
                                media_type=job.media_type,
                                file_path=pc_file,
                                author=job.author if self.config.show_author else "",
                                caption=job.caption if self.config.show_author else "",
                                duration=duration,
                                corner=self.config.overlay_corner,
                                play_sound=self.config.pc_video_sound,
                                width=self.config.pc_overlay_width,
                                height=self.config.pc_overlay_height,
                                pos_x=self.config.pc_overlay_x,
                                pos_y=self.config.pc_overlay_y,
                            )
                        )
                        pc_ok = True
                        self._emit_log(f"Affiché sur le PC ({job.media_type}, {duration}s)")
                    except Exception as exc:
                        self._emit_log(f"Erreur affichage PC : {exc}", logging.ERROR)

                if use_shield:
                    try:
                        sent_as, hosted_key, hosted_path = await self._send_to_shield(
                            job, duration, pc_file
                        )
                        shield_ok = True
                        self._emit_log(f"Envoyé sur la Shield ({sent_as}, {duration}s)")
                    except Exception as exc:
                        self._emit_log(f"Erreur envoi Shield : {exc}", logging.ERROR)

                if pc_ok or shield_ok:
                    emoji = "🎬" if job.media_type in ("video", "gif") else "📺"
                    await self._safe_react(job.message, emoji)
                    await asyncio.sleep(duration + 1.0)
                else:
                    await self._safe_react(job.message, "❌")
            finally:
                if hosted_key:
                    self.hosted_files.pop(hosted_key, None)
                _safe_unlink(hosted_path)
                _safe_unlink(pc_file)
                self.queue.task_done()


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )
    config = load_config_from_env()
    if not config.discord_token:
        raise ValueError("Variable d'environnement manquante : DISCORD_TOKEN")
    if not config.discord_channel_id:
        raise ValueError("Variable d'environnement manquante : DISCORD_CHANNEL_ID")
    bot = ShieldMediaBot(config=config)
    bot.run(config.discord_token, log_handler=None)


if __name__ == "__main__":
    main()
