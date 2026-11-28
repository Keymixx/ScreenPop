"""Script de test rapide pour vérifier la connexion entre ce PC et TvOverlay sur la NVIDIA Shield.

Exemples :
  .venv/bin/python test_shield.py                       # teste une image
  .venv/bin/python test_shield.py --video               # teste une vidéo MP4
  .venv/bin/python test_shield.py --video https://...   # teste une URL vidéo précise
"""

import asyncio
import os
import sys

import aiohttp
from dotenv import load_dotenv

load_dotenv()

DEFAULT_TEST_IMAGE = "https://picsum.photos/640/360"
DEFAULT_TEST_VIDEO = "https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4"


async def main() -> None:
    shield_ip = os.getenv("SHIELD_IP", "").strip()
    shield_port = int(os.getenv("SHIELD_PORT", "5001"))
    display_seconds = int(os.getenv("DISPLAY_SECONDS", "5"))
    video_seconds = int(os.getenv("VIDEO_DISPLAY_SECONDS", str(display_seconds)))
    corner = os.getenv("OVERLAY_CORNER", "bottom_end").strip()

    if not shield_ip:
        print("Erreur : définis SHIELD_IP dans le fichier .env avant de lancer ce test.")
        sys.exit(1)

    args = sys.argv[1:]
    is_video = False
    if "--video" in args:
        is_video = True
        args.remove("--video")

    if args:
        media_url = args[0]
        if media_url.lower().endswith((".mp4", ".webm", ".mov", ".m4v", ".m3u8")) or media_url.lower().startswith("rtsp://"):
            is_video = True
    else:
        media_url = DEFAULT_TEST_VIDEO if is_video else DEFAULT_TEST_IMAGE

    duration = video_seconds if is_video else display_seconds
    url = f"http://{shield_ip}:{shield_port}/notify"
    payload: dict[str, object] = {
        "title": "Test Discord Bot",
        "message": f"Affichage {'vidéo' if is_video else 'photo'} pendant {duration}s",
        "appTitle": "Discord",
        "seconds": duration,
        "corner": corner,
    }
    payload["video" if is_video else "image"] = media_url

    print(f"Envoi d'une {'vidéo' if is_video else 'image'} de test vers {url} ...")
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
            async with session.post(url, json=payload) as resp:
                text = await resp.text()
                print(f"Réponse HTTP {resp.status} : {text or '(vide)'}")
                if resp.status < 400:
                    print("Succès ! Le média devrait apparaître sur ta NVIDIA Shield.")
                else:
                    print("TvOverlay a renvoyé une erreur.")
                    sys.exit(1)
    except Exception as exc:
        print(f"Échec de connexion à la Shield : {exc}")
        print("Vérifie que :")
        print("  1. La Shield est allumée et sur le même réseau local que cette machine.")
        print("  2. TvOverlay est lancé sur la Shield et son serveur REST est activé (port 5001).")
        print("  3. L'IP dans .env (SHIELD_IP) est correcte.")
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
