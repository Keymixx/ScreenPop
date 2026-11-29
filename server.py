"""Lightweight headless entrypoint for hosting the ScreenPop relay server 24/7 in the cloud.

Compatible with Render, Koyeb, Railway, Fly.io, Docker, and Linux VPS (no GUI/PySide6 dependencies).

Required environment variables:
  - DISCORD_TOKEN      : Discord bot token
  - DISCORD_CHANNEL_ID : Discord text channel ID to monitor
  - RELAY_PASSWORD     : Shared password for ScreenPop clients
  - PORT               : HTTP/WebSocket port (provided automatically by cloud platforms, default 8766)

Optional environment variables:
  - YTDLP_COOKIES_FILE : Path to a Netscape cookies.txt file for restricted Instagram Reels
  - YTDLP_COOKIES_B64  : Base64-encoded Netscape cookies.txt (convenient for Render env vars)
  - PUBLIC_BASE_URL    : Public HTTPS URL for temporary DASH MP4 hosting (auto-detected on Render via RENDER_EXTERNAL_URL)
"""

import asyncio
import logging
import os

import aiohttp

from bot import (
    BotConfig,
    RelayServer,
    ShieldMediaBot,
    _resolve_ytdlp_cookies_file,
    find_ffmpeg_binary,
    load_config_from_env,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("screenpop-cloud")


class CloudRelayBot(ShieldMediaBot):
    """Headless Discord listener that fans out media strictly over WebSocket without local rendering."""

    def __init__(self, config: BotConfig, relay: RelayServer) -> None:
        super().__init__(config=config)
        self.relay = relay
        self.relay._on_presence_change = self.schedule_discord_presence

    async def setup_hook(self) -> None:
        # Session HTTP légère utilisée uniquement pour résoudre les Reels côté serveur
        self.deliverer.http_session = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=15)
        )

    async def close(self) -> None:
        if self.deliverer.http_session:
            await self.deliverer.http_session.close()
            self.deliverer.http_session = None
        await self.relay.stop()
        await super(ShieldMediaBot, self).close()

    async def _dispatch_job(self, job) -> None:
        sent = await self.relay.broadcast_media(job)
        if sent > 0:
            self._emit_log(f"Diffusé à {sent} ami(s) connecté(s).")
            if job.message:
                emoji = "🎬" if job.media_type in ("video", "gif", "gifv", "reel") else "📺"
                try:
                    await job.message.add_reaction(emoji)
                except Exception:
                    pass
        else:
            self._emit_log("Média reçu sur Discord, mais aucun ami connecté actuellement.")


async def run_server() -> None:
    config = load_config_from_env()
    config.app_mode = "host"
    config.enable_pc = False
    config.enable_shield = False
    config.enable_relay = True
    config.enable_tunnel = False
    config.relay_port = int(os.getenv("PORT", str(config.relay_port)))

    if not config.discord_token:
        raise ValueError("Variable d'environnement manquante : DISCORD_TOKEN")
    if not config.discord_channel_id:
        raise ValueError("Variable d'environnement manquante : DISCORD_CHANNEL_ID")

    relay = RelayServer(
        config=config,
        emit_log=lambda msg, lvl=logging.INFO: log.log(lvl, msg),
    )
    # Ouvre le port HTTP/WebSocket immédiatement pour les healthchecks cloud
    await relay.start()
    cookies_path = _resolve_ytdlp_cookies_file()
    if cookies_path:
        log.info("Cookies yt-dlp actifs côté serveur (%s)", cookies_path)
    else:
        log.info("Aucun cookie yt-dlp configuré (Reels publics uniquement)")
    ffmpeg_bin = find_ffmpeg_binary()
    log.info(
        "Fusion DASH côté serveur : %s (base publique : %s)",
        "active" if ffmpeg_bin else "indisponible",
        relay.get_public_http_base() or "non définie",
    )
    log.info("Serveur cloud ScreenPop prêt sur le port %d (endpoint /ws)", config.relay_port)

    bot = CloudRelayBot(config=config, relay=relay)
    try:
        async with bot:
            await bot.start(config.discord_token)
    finally:
        await relay.stop()


def main() -> None:
    asyncio.run(run_server())


if __name__ == "__main__":
    main()
