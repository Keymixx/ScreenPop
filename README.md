<div align="center">

<img src="assets/logo.png" alt="ScreenPop Logo" width="132" />

# ScreenPop

**Real-time frosted-glass Discord media overlays for your PC — and optionally your Android TV / NVIDIA Shield.**

🇬🇧 **English** | 🇫🇷 [Français](README.fr.md)

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/OS-Windows%20%7C%20Linux%20%7C%20macOS-23a55a?style=flat-square)](https://github.com/Keymixx/ScreenPop)
[![Discord](https://img.shields.io/badge/Discord-Relay%20Bot-5865F2?style=flat-square&logo=discord&logoColor=white)](https://discord.com/developers/applications)
[![License](https://img.shields.io/badge/License-MIT-949ba4?style=flat-square)](LICENSE)

</div>

---

## Inspiration

ScreenPop is heavily inspired by **Cacabox's LiveChat**, built with the same spirit of sharing live reactions on screen with friends — while expanding it with additional features:

- **Android TV / NVIDIA Shield** support via *TvOverlay* (toggleable independently from your PC)
- **Instagram Reels & Photos, TikTok** *(videos & `/photo/` carousels)*, **YouTube Shorts**, **X / Twitter** *(videos, GIFs & photos)*, and **Snapchat** *(Memories & Spotlight links)* directly from Discord links
- **Live meme captions overlaid directly on videos & images** (`[up]`, `[down]`, `[mid]`, or `Top | Bottom`)
- **Frosted-glass shrink-wrap UI**, multi-monitor & small-screen visual calibration, live presence, and one-click GitHub updates

---

## Features

- **Universal Discord Media Support** — Direct attachments, Tenor/Giphy GIFs, Discord favorite GIFs, direct videos, **Instagram Reels** *(including server-side resolution for restricted Reels)*, **TikTok** *(H.264 + AAC enforced + `/photo/` slideshows)*, and **YouTube Shorts** *(lightweight 720p/1080p + original audio preference)*.
- **Live Captions Overlaid on Media** — Write text alongside any photo, GIF, or video link in Discord to burn a crisp white-with-black-outline meme caption directly onto the overlay *(top by default, or positioned with `[up]`, `[down]`, `[mid]`, or `Top | Bottom`)*.
- **Frosted-Glass Desktop Overlay** — Translucent, borderless glass card rendered in an isolated process that automatically shrink-wraps to each media item's aspect ratio without stealing window focus.
- **Optimized for Low-End PCs & Small Screens** — 30 fps frame throttling, cached frosted-glass backdrop, zero-FBO text rendering, 720p H.264 preference, scrollable responsive GUI, `160×120` px minimum overlay size, and automatic screen-bound clamping.
- **Smart Duration & Live Controls** — Photos and GIFs stay up for a configurable duration *(default `5s`)*, while videos play their full natural length and dismiss automatically. Adjust volume live via the GUI slider or mouse wheel, or dismiss anytime (`✕`, click, `Esc`, or the GUI button).
- **Live Presence Tracking** — See who currently has ScreenPop open inside the app (`👥 Online`), in the Discord bot's live status, or via `!who` / `!qui` in the Discord channel.
- **One-Click Built-In Updater** — Checks GitHub for new commits and updates both `git clone` and ZIP installs in one click while preserving `.env` and `.venv/`.
- **Linux Wayland & Hyprland Ready** — Automatically routes overlays through XWayland (`xcb`) for accurate calibrated coordinates and pins overlays across active workspaces on Hyprland via `hyprctl`.
- **Optional Android TV / NVIDIA Shield Output** — Broadcast simultaneously to your TV via [TvOverlay](https://play.google.com/store/apps/details?id=com.tabdeveloper.tvoverlay).

---

## Live Video & Photo Captions

Write any message alongside a Discord attachment or link to overlay bold meme-style text directly on the media:

| Discord Message | Result on Overlay |
| :--- | :--- |
| `Me on Monday morning https://www.tiktok.com/...` | Displayed at the **top** *(default)* |
| `[down] Wait for the end https://www.instagram.com/reel/...` | Displayed at the **bottom** *(also accepts `[bas]`, `[bot]`, `[d]`)* |
| `[mid] LMAO https://...` | Displayed in the **center** *(also accepts `[center]`, `[centre]`, `[c]`)* |
| `When the code compiles \| First try https://...` | **Top + bottom** two-line meme *(also works with `[up] ... [down] ...`)* |

---

## Architecture

```text
Discord Channel (Photos, GIFs, Videos, Reels, TikTok, Shorts + Captions)
                                   │
                                   ▼
                 ScreenPop Cloud Relay (server.py)
               (Render / Docker / VPS — 24/7 WebSocket)
                                   │
         ┌─────────────────────────┼─────────────────────────┐
         ▼                         ▼                         ▼
   Friend A (PC)             Friend B (PC)          Friend C (PC + Android TV)
   pc_overlay.py             pc_overlay.py          pc_overlay.py + TvOverlay
```

Friends connect with a single `screenpop://host/ws#password` invite link — **no Discord developer account, bot token, or manual config files required**.

---

## Quick Start (Client Setup)

### 1. Prerequisites
- **Python 3.10+** — Download from [python.org/downloads](https://www.python.org/downloads/) *(recommended: Python 3.11 or 3.12)*.
  - **Windows:** Check **`Add python.exe to PATH`** during installation.
- **FFmpeg** *(recommended)* — Enables merging DASH audio+video streams on YouTube Shorts / Instagram Reels and looping local `.gif` uploads on Android TV.

### 2. Install ScreenPop

Download via **`Code -> Download ZIP`** *(or `git clone https://github.com/Keymixx/ScreenPop.git`)*, extract the folder, and run the one-time installer:

| OS | One-Time Install | Launch ScreenPop |
| :--- | :--- | :--- |
| **Windows** | Double-click **`install.bat`** | Double-click the **ScreenPop** desktop shortcut *(or `ScreenPop.bat`)* |
| **Linux / macOS** | `chmod +x install.sh start.sh && ./install.sh` | Open **ScreenPop** from your app launcher *(or run `./start.sh`)* |

### 3. Connect in 10 Seconds

1. Open **ScreenPop**.
2. Paste your host's invite link into **Server** *(e.g. `screenpop://your-app.onrender.com/ws#password` — URL and password auto-fill)*.
3. Enter your name in **Display name**.
4. Click **`▶ Connect`**. Once the status dot turns green, minimize the window and enjoy.

---

## Controls & Everyday Usage

| Action | How To |
| :--- | :--- |
| **Calibrate size & position** | Click **`📐 Calibrate Size & Position`**, drag/resize the glass frame *(arrow keys + `Shift` to nudge)*, then press **`✓ OK`** or `Enter`. |
| **Adjust video volume live** | Use the **`🔊 Sound`** slider in ScreenPop or scroll the **mouse wheel** directly over a playing video. |
| **Dismiss an active overlay** | Click **`✕`** on the overlay, click anywhere on the card, press **`Esc`**, or click **`⏹ Dismiss`** in the app. |
| **Test without Discord** | Click **`🧪 Test Photo`** or **`🎬 Test Video`**. |
| **Check who is online** | View **`👥 Online`** in the app, check the Discord bot status, or type **`!who`** in the channel. |
| **Update ScreenPop** | Click **`🔄`** in the header *(or click **`⬇ Update`** when the update banner appears)*. |

---

## Project Structure

```text
ScreenPop/
├── assets/                   # App icons (logo.png, logo.ico)
├── screenpop/                # Core Python package
│   ├── __init__.py
│   ├── bot.py                # Discord listener, WebSocket relay & media extractors
│   ├── gui.py                # PySide6 responsive desktop client
│   ├── overlay.py            # Frosted-glass overlay subprocess & visual calibration
│   ├── server.py             # Headless 24/7 cloud relay server
│   └── updater.py            # One-click GitHub self-updater
├── scripts/
│   └── test_shield.py        # Android TV / NVIDIA Shield connectivity tester
├── gui.py                    # Desktop launcher entrypoint
├── server.py                 # Cloud relay launcher entrypoint (Render / Docker)
├── install.sh / start.sh     # Linux & macOS installer / launcher
├── install.bat / ScreenPop.bat  # Windows installer / launcher
├── requirements.txt          # Desktop client dependencies
├── requirements-server.txt   # Headless server dependencies
├── Dockerfile & render.yaml  # Container & Render.com deployment configs
└── README.md / README.fr.md  # English & French documentation
```

---

## Optional: Android TV / NVIDIA Shield Setup

1. Install **TvOverlay** from the Google Play Store on your Android TV / NVIDIA Shield.
2. Open **TvOverlay**, grant **Display over other apps**, and ensure the **REST API** is enabled *(default port `5001`)*.
3. Find your TV's local IP address (*Settings -> Network & Internet -> IP address*).
4. In ScreenPop, enable **📺 Android TV / Shield** and enter the IP address.

> **Note:** TvOverlay intentionally mutes video overlays on TV so ongoing movies or games are not interrupted.

---

## Self-Hosting the 24/7 Cloud Relay Server

> Only the group host needs to set up the Discord bot and cloud relay.

<details>
<summary><strong>Step 1 — Create & Invite the Discord Bot</strong></summary>

1. Open the [Discord Developer Portal](https://discord.com/developers/applications) and create a **New Application** (e.g. `ScreenPop`).
2. Under **Bot**:
   - Click **Reset Token** and store it safely *(never commit or share it)*.
   - Enable **Message Content Intent** under *Privileged Gateway Intents* and save.
3. Under **OAuth2 -> URL Generator**:
   - Scope: `bot`
   - Permissions: **View Channels**, **Read Message History**, **Add Reactions**, and **Send Messages** *(for `!who`)*.
   - Open the generated URL to invite the bot to your Discord server.
4. In Discord (*Settings -> Advanced -> Developer Mode*), right-click the target text channel and click **Copy Channel ID**.

</details>

<details>
<summary><strong>Step 2 — Deploy for Free on Render (or Docker / VPS)</strong></summary>

1. Create a free account on [render.com](https://render.com) and connect your `ScreenPop` GitHub repository.
2. Click **New + -> Web Service** and select **`ScreenPop`**.
3. Configure the service:
   - **Build Command:** `pip install -r requirements-server.txt`
   - **Start Command:** `python server.py`
   - **Instance Type:** `Free`
4. Add the required **Environment Variables**:
   - `DISCORD_TOKEN` — Your Discord bot token
   - `DISCORD_CHANNEL_ID` — Target Discord channel ID
   - `RELAY_PASSWORD` — Shared password for your group
5. Deploy. Once `Live`, share your permanent invite link with friends:
   ```text
   screenpop://YOUR-SERVICE.onrender.com/ws#YOUR_PASSWORD
   ```
6. **Prevent free-tier spin-down:** Set up a free HTTP ping every 10 minutes on [cron-job.org](https://cron-job.org/) targeting `https://YOUR-SERVICE.onrender.com/`.

A [`Dockerfile`](Dockerfile) and [`render.yaml`](render.yaml) are also included for Docker, Koyeb, Railway, Fly.io, or VPS deployments.

</details>

<details>
<summary><strong>Optional — Turnkey Support for Age-Restricted Instagram Reels</strong></summary>

Public Instagram Reels, TikToks, and YouTube Shorts work out of the box with zero login. However, Instagram blocks anonymous requests for **age- or audience-restricted Reels** (`This content isn't available to everyone`).

To resolve those **server-side** so friends never need to log in to Instagram:
1. Open a private browsing window, sign in to a secondary Instagram account, export Netscape `cookies.txt`, and close the private window *(without logging out)*.
2. Encode it to base64:
   ```bash
   base64 -w 0 cookies.txt && echo
   ```
3. Set `YTDLP_COOKIES_B64` in your Render / server environment variables *(or `YTDLP_COOKIES_FILE=/path/to/cookies.txt` on a VPS)*.

The relay server resolves the pre-signed CDN MP4 URL once and broadcasts it to all connected clients automatically.

</details>

---

## Environment Variables Reference

| Variable | Default | Description |
| :--- | :--- | :--- |
| `DISCORD_TOKEN` | — | Discord bot token *(host / cloud relay only)* |
| `DISCORD_CHANNEL_ID` | — | Discord channel ID to watch *(host / cloud relay only)* |
| `RELAY_PASSWORD` | *auto* | Shared WebSocket authentication password |
| `PORT` / `RELAY_PORT` | `8766` | HTTP healthcheck & WebSocket relay port |
| `YTDLP_COOKIES_B64` | — | Optional base64 Netscape `cookies.txt` for restricted Instagram Reels |
| `YTDLP_COOKIES_FILE` | — | Optional path to a Netscape `cookies.txt` file |
| `YTDLP_COOKIES_FROM_BROWSER` | — | Optional local browser name (`firefox`, `chrome`, `brave`) for local cookie extraction |
| `CLIENT_SERVER_URL` | — | Relay WebSocket URL *(managed via GUI)* |
| `CLIENT_PASSWORD` | — | Relay password *(managed via GUI)* |
| `CLIENT_NAME` | *hostname* | Display name shown in live presence |
| `ENABLE_PC` | `true` | Enable local PC overlay |
| `ENABLE_SHIELD` | `false` | Enable Android TV / NVIDIA Shield TvOverlay output |
| `PC_VIDEO_SOUND` | `true` | Enable audio playback on PC video overlays |
| `PC_VIDEO_VOLUME` | `80` | PC overlay volume (`0`–`100`) |
| `PC_OVERLAY_WIDTH` / `HEIGHT` | `380` / `300` | Maximum overlay box dimensions in pixels (`160`–`1400` / `120`–`1000`) |
| `DISPLAY_SECONDS` | `5` | Display duration for photos and GIFs |

---

## Troubleshooting

- **Cannot connect to relay:** Open `https://YOUR-SERVICE.onrender.com/` in a browser; it should return `ScreenPop Relay OK (X en ligne)`.
- **Invalid password:** Verify the password after `#` in your invite link or click **`👁`** in the app to inspect it.
- **Discord messages not triggering overlays:** Confirm **Message Content Intent** is enabled in the Discord Developer Portal and the bot has read access to the channel.
- **Linux GNOME desktop shortcut won't launch:** Right-click the icon -> **Allow Launching**, or open **ScreenPop** via the Super key app launcher.
- **TikTok / YouTube Shorts playback issues:** Click **`🔄`** in ScreenPop to ensure you have the latest version and install `ffmpeg` so DASH audio/video streams merge properly.

---

## License

Released under the [MIT License](LICENSE).
