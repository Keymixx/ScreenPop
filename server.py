"""Point d'entrée léger pour héberger le serveur relais ScreenPop 24h/24 dans le cloud.

Compatible Render, Koyeb, Railway, Fly.io, Docker et VPS Linux (aucune dépendance GUI/PySide6).

Variables d'environnement requises :
  - DISCORD_TOKEN      : Token du bot Discord
  - DISCORD_CHANNEL_ID : ID du salon Discord à écouter
  - RELAY_PASSWORD     : Mot de passe partagé avec tes amis
  - PORT               : Port HTTP/WebSocket (fourni automatiquement par Render/Koyeb/Railway, défaut 8766)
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
    load_config_from_env,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("screenpop-cloud")


class CloudRelayBot(ShieldMediaBot):
    """Variante ultra-légère : écoute Discord et diffuse uniquement via WebSocket (pas d'affichage local)."""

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
