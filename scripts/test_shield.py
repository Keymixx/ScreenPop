"""Quick connectivity test script between this machine and TvOverlay on Android TV / NVIDIA Shield.

Examples:
  .venv/bin/python scripts/test_shield.py                       # test with a sample image
  .venv/bin/python scripts/test_shield.py --video               # test with a sample MP4 video
  .venv/bin/python scripts/test_shield.py --video https://...   # test with a specific video URL
"""

import asyncio
import os
from pathlib import Path
import sys

import aiohttp
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

DEFAULT_TEST_IMAGE = "https://picsum.photos/640/360"
DEFAULT_TEST_VIDEO = "https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4"


async def main() -> None:
    """Send a test notification to TvOverlay and print the HTTP response."""
    shield_ip = os.getenv("SHIELD_IP", "").strip()
    shield_port = int(os.getenv("SHIELD_PORT", "5001"))
    display_seconds = int(os.getenv("DISPLAY_SECONDS", "5"))
    video_seconds = int(os.getenv("VIDEO_DISPLAY_SECONDS", str(display_seconds)))
    corner = os.getenv("OVERLAY_CORNER", "bottom_end").strip()

    if not shield_ip:
        print("Error: set SHIELD_IP in your .env file before running this test.")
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
        "title": "ScreenPop Test",
        "message": f"Displaying {'video' if is_video else 'photo'} for {duration}s",
        "appTitle": "Discord",
        "seconds": duration,
        "corner": corner,
    }
    payload["video" if is_video else "image"] = media_url

    print(f"Sending test {'video' if is_video else 'image'} to {url} ...")
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
            async with session.post(url, json=payload) as resp:
                text = await resp.text()
                print(f"HTTP {resp.status}: {text or '(empty)'}")
                if resp.status < 400:
                    print("Success! The media should now appear on your Android TV / NVIDIA Shield.")
                else:
                    print("TvOverlay returned an error.")
                    sys.exit(1)
    except Exception as exc:
        print(f"Failed to connect to Shield / Android TV: {exc}")
        print("Please verify:")
        print("  1. Your TV is powered on and on the same local network.")
        print("  2. TvOverlay is running with its REST API enabled (port 5001).")
        print("  3. SHIELD_IP in .env is correct.")
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
