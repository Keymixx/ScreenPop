<div align="center">

<img src="assets/logo.png" alt="Logo ScreenPop" width="132" />

# ScreenPop

**Affiche instantanément les photos, GIFs, vidéos, Reels, TikTok et Shorts d'un salon Discord en overlay effet *glass* sur ton PC — et en option sur ta TV Android / NVIDIA Shield.**

🇬🇧 [English](README.md) | 🇫🇷 **Français**

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/OS-Windows%20%7C%20Linux%20%7C%20macOS-23a55a?style=flat-square)](https://github.com/Keymixx/ScreenPop)
[![Discord](https://img.shields.io/badge/Discord-Bot%20Relais-5865F2?style=flat-square&logo=discord&logoColor=white)](https://discord.com/developers/applications)
[![License](https://img.shields.io/badge/Licence-MIT-949ba4?style=flat-square)](LICENSE)

</div>

---

## Inspiration

ScreenPop est grandement inspiré du **LiveChat de la Cacabox**, dans le même esprit de partage de médias en direct entre amis sur son écran — tout en y ajoutant plusieurs fonctionnalités dédiées :

- **Support Android TV / NVIDIA Shield** via *TvOverlay* *(activable indépendamment du PC)*
- **Instagram Reels & photos, TikTok** *(vidéos & carrousels `/photo/`)*, **YouTube Shorts**, **X / Twitter** *(vidéos, GIFs & photos)* et **Snapchat** *(liens Memories & Spotlight)* directement par lien Discord
- **Captions / textes mèmes en direct** incrustés directement par-dessus la vidéo ou la photo (`[up]`, `[down]`, `[mid]` ou `Haut | Bas`)
- **Overlay *glass* ajusté au média**, calibration visuelle multi-écrans & petits écrans, présence en direct et mises à jour GitHub en 1 clic

---

## Fonctionnalités

- **Tous les médias Discord** — Pièces jointes, GIFs Tenor/Giphy, GIFs favoris Discord, vidéos directes, **Instagram Reels** *(avec support côté serveur des Reels restreints)*, **TikTok** *(H.264 + AAC forcé + carrousels `/photo/`)* et **YouTube Shorts** *(720p/1080p léger + piste audio originale prioritaire)*.
- **Texte / Captions en direct sur la vidéo** — Écris un message avec n'importe quelle photo, GIF ou lien vidéo dans Discord pour l'incruster en gros texte blanc avec contour noir directement sur le média *(en haut par défaut, ou positionnable via `[up]`, `[down]`, `[mid]`, ou `Haut | Bas`)*.
- **Overlay *glass* discret** — Fenêtre sans bordure et translucide dans un processus séparé, ajustée automatiquement aux proportions de chaque image ou vidéo sans jamais voler le focus de ton jeu.
- **Optimisé petites configs & petits écrans** — Lecture plafonnée à 30 fps, fond flouté mis en cache, rendu texte léger sans FBO GPU, flux 720p H.264 prioritaire, interface scrollable responsive, taille minimale `160×120 px` et blocage automatique dans les limites de l'écran.
- **Durée intelligente & contrôles en direct** — Les photos et GIFs restent 5 s *(réglable)* ; les vidéos jouent leur **durée réelle** et se ferment toutes seules. Volume réglable en direct *(curseur ou molette sur la vidéo)* et fermeture instantanée (`✕`, clic, `Échap` ou `⏹ Fermer`).
- **Présence en direct** — Vois qui a ScreenPop allumé dans l'appli (`👥 En ligne`), dans le statut du bot Discord, ou en tapant `!qui` / `!who` dans le salon.
- **Mises à jour intégrées en 1 clic** — Vérifie GitHub automatiquement et met à jour aussi bien les installations `git clone` que `Download ZIP` en conservant `.env` et `.venv/`.
- **Prêt pour Linux Wayland & Hyprland** — Utilise XWayland (`xcb`) pour respecter les coordonnées calibrées et épingle automatiquement l'overlay sur le workspace actif sous Hyprland via `hyprctl`.
- **Option TV Android / NVIDIA Shield** — Affiche en parallèle sur ta TV via [TvOverlay](https://play.google.com/store/apps/details?id=com.tabdeveloper.tvoverlay).

---

## Captions / Texte en direct sur les vidéos & photos

Écris simplement ton message dans le même message Discord que la photo ou le lien :

| Message Discord | Affichage sur la vidéo / photo |
| :--- | :--- |
| `Moi lundi matin https://www.tiktok.com/...` | Affiché **en haut** *(par défaut)* |
| `[down] Attends la fin https://www.instagram.com/reel/...` | Affiché **en bas** *(accepte aussi `[bas]`, `[bot]`, `[d]`)* |
| `[mid] MDR https://...` | Affiché **au milieu** *(accepte aussi `[centre]`, `[center]`, `[c]`)* |
| `Quand ça compile \| Du premier coup https://...` | **Haut + bas** façon mème *(marche aussi avec `[up] ... [down] ...`)* |

---

## Architecture

```text
Salon Discord (Photos, GIFs, Vidéos, Reels, TikTok, Shorts + Captions)
                                   │
                                   ▼
                 Serveur Relais Cloud (server.py)
               (Render / Docker / VPS — WebSocket 24h/24)
                                   │
         ┌─────────────────────────┼─────────────────────────┐
         ▼                         ▼                         ▼
    Ami A (PC)                Ami B (PC)            Ami C (PC + Android TV)
   pc_overlay.py             pc_overlay.py          pc_overlay.py + TvOverlay
```

Tes amis rejoignent avec un simple lien `screenpop://serveur/ws#motdepasse` — **aucun compte développeur Discord, aucun token et aucun fichier à éditer**.

---

## Installation rapide (rejoindre un serveur)

### 1. Prérequis
- **Python 3.10+** — Télécharge sur [python.org/downloads](https://www.python.org/downloads/) *(recommandé : Python 3.11 ou 3.12)*.
  - **Windows :** coche bien **`Add python.exe to PATH`** sur le premier écran.
- **FFmpeg** *(recommandé)* — Permet de fusionner vidéo + audio sur les YouTube Shorts / Reels Instagram et d'animer les `.gif` sur Android TV.

### 2. Installer ScreenPop

Télécharge via **`<> Code -> Download ZIP`** *(ou `git clone https://github.com/Keymixx/ScreenPop.git`)*, extrais le dossier, puis lance l'installeur une seule fois :

| Système | Installation (1 seule fois) | Lancer ScreenPop |
| :--- | :--- | :--- |
| **Windows** | Double-clique sur **`install.bat`** | Double-clique sur **ScreenPop** sur ton Bureau *(ou `ScreenPop.bat`)* |
| **Linux / macOS** | `chmod +x install.sh start.sh && ./install.sh` | Cherche **ScreenPop** dans ton menu d'applications *(ou `./start.sh`)* |

### 3. Se connecter en 10 secondes

1. Ouvre **ScreenPop**.
2. Colle le lien d'invitation de ton ami dans **Server** *(ex. `screenpop://ton-app.onrender.com/ws#motdepasse` — l'adresse et le mot de passe se remplissent tout seuls)*.
3. Entre ton nom dans **Display name**.
4. Clique sur **`▶ Connect`**. Dès que le voyant passe au vert, tu peux réduire la fenêtre.

---

## Contrôles au quotidien

| Action | Comment faire |
| :--- | :--- |
| **Calibrer taille & position** | Clique sur **`📐 Calibrate Size & Position`**, déplace/redimensionne le cadre *(flèches + `Maj` pour ajuster au pixel)*, puis clique sur **`✓ OK`** ou `Entrée`. |
| **Régler le volume en direct** | Utilise le curseur **`🔊 Sound`** dans ScreenPop ou fais défiler la **molette de la souris** sur la vidéo en cours. |
| **Fermer un overlay** | Clique sur **`✕`**, clique sur la vidéo, appuie sur **`Échap`**, ou clique sur **`⏹ Dismiss`** dans l'appli. |
| **Tester sans attendre Discord** | Clique sur **`🧪 Test Photo`** ou **`🎬 Test Video`**. |
| **Voir qui a ScreenPop allumé** | Regarde **`👥 Online`** dans l'appli, le statut du bot Discord, ou tape **`!who`** / **`!qui`** dans le salon. |
| **Mettre à jour ScreenPop** | Clique sur **`🔄`** en haut *(ou sur **`⬇ Update`** quand la bannière apparaît)*. |

---

## Structure du projet

```text
ScreenPop/
├── assets/                   # Icônes de l'application (logo.png, logo.ico)
├── screenpop/                # Package Python principal
│   ├── __init__.py
│   ├── bot.py                # Bot Discord, relais WebSocket & extracteurs médias
│   ├── gui.py                # Interface desktop PySide6 responsive
│   ├── overlay.py            # Overlay effet glass isolé & calibration visuelle
│   ├── server.py             # Serveur relais cloud 24h/24
│   └── updater.py            # Mise à jour GitHub en 1 clic
├── scripts/
│   └── test_shield.py        # Script de test Android TV / NVIDIA Shield
├── gui.py                    # Lanceur racine desktop
├── server.py                 # Lanceur racine serveur cloud (Render / Docker)
├── install.sh / start.sh     # Installeur & lanceur Linux / macOS
├── install.bat / ScreenPop.bat  # Installeur & lanceur Windows
├── requirements.txt          # Dépendances client desktop
├── requirements-server.txt   # Dépendances serveur cloud
├── Dockerfile & render.yaml  # Déploiement Docker & Render.com
└── README.md / README.fr.md  # Documentation anglaise & française
```

---

## Optionnel : Afficher aussi sur Android TV / NVIDIA Shield

1. Installe **TvOverlay** depuis le Google Play Store sur ta NVIDIA Shield / Android TV.
2. Ouvre **TvOverlay**, autorise **Afficher par-dessus d'autres applications** et vérifie que l'**API REST** est activée *(port `5001`)*.
3. Note l'IP locale de ta TV (*Paramètres -> Réseau et Internet -> Adresse IP*).
4. Dans ScreenPop, active **📺 Android TV / Shield** et renseigne l'IP de ta TV.

> **Note :** TvOverlay coupe volontairement le son des overlays vidéo sur TV afin de ne pas couper le film ou le jeu en cours.

---

## Héberger ton propre serveur relais 24h/24 *(gratuit sur Render)*

> Cette partie concerne uniquement la personne qui héberge le bot Discord pour son groupe d'amis.

<details>
<summary><strong>1. Créer et inviter le bot Discord</strong></summary>

1. Va sur le [Discord Developer Portal](https://discord.com/developers/applications) -> **New Application** (ex. `ScreenPop`).
2. Onglet **Bot** :
   - Clique sur **Reset Token** et garde le token secret *(ne le partage jamais)*.
   - Active **Message Content Intent** dans *Privileged Gateway Intents*, puis sauvegarde.
3. Onglet **OAuth2 -> URL Generator** :
   - Coche **`bot`** dans *Scopes*.
   - Coche **Voir les salons**, **Voir les anciens messages**, **Ajouter des réactions** et **Envoyer des messages** *(pour `!qui`)*.
   - Ouvre l'URL générée pour inviter le bot sur ton serveur.
4. Dans Discord (*Paramètres -> Avancés -> Mode développeur*), fais clic droit sur le salon -> **Copier l'identifiant du salon**.

</details>

<details>
<summary><strong>2. Déployer gratuitement sur Render (ou Docker / VPS)</strong></summary>

1. Crée un compte gratuit sur [render.com](https://render.com) et connecte ton dépôt GitHub `ScreenPop`.
2. Clique sur **New + -> Web Service** -> sélectionne **`ScreenPop`**.
3. Configure :
   - **Build Command :** `pip install -r requirements-server.txt`
   - **Start Command :** `python server.py`
   - **Instance Type :** `Free`
4. Ajoute ces **3 Environment Variables** :
   - `DISCORD_TOKEN` — Token secret de ton bot Discord
   - `DISCORD_CHANNEL_ID` — ID du salon Discord
   - `RELAY_PASSWORD` — Mot de passe partagé avec tes amis
5. Déploie. Une fois en ligne (`Live`), ton lien d'invitation permanent est :
   ```text
   screenpop://TON-APP.onrender.com/ws#TON_MOT_DE_PASSE
   ```
6. **Éviter la mise en veille gratuite (15 min) :** configure un ping HTTP gratuit toutes les 10 minutes sur [cron-job.org](https://cron-job.org/) vers `https://TON-APP.onrender.com/`.

Un [`Dockerfile`](Dockerfile) et un [`render.yaml`](render.yaml) sont également inclus pour Docker, Koyeb, Railway, Fly.io ou un VPS.

</details>

<details>
<summary><strong>Optionnel — Débloquer les Reels Instagram restreints pour tous tes amis</strong></summary>

Les Reels Instagram publics, TikToks et YouTube Shorts marchent directement sans compte. Pour les **Reels restreints par âge/audience** (`This content isn't available to everyone`), tu peux configurer un compte secondaire **une seule fois côté serveur** *(tes amis n'auront rien à faire)* :

1. Ouvre une fenêtre de navigation privée, connecte-toi à un compte secondaire Instagram, exporte `cookies.txt` *(format Netscape)* et ferme la fenêtre privée *(sans cliquer sur Déconnexion)*.
2. Convertis en base64 :
   ```bash
   base64 -w 0 cookies.txt && echo
   ```
3. Colle le résultat dans la variable d'environnement **`YTDLP_COOKIES_B64`** sur Render *(ou `YTDLP_COOKIES_FILE` sur un VPS)*.

</details>

---

## Dépannage rapide

- **Connexion impossible :** ouvre `https://TON-APP.onrender.com/` dans ton navigateur *(il doit afficher `ScreenPop Relay OK (X en ligne)`)*.
- **Mot de passe incorrect :** vérifie la partie après `#` dans le lien ou clique sur **`👁`** dans l'appli.
- **Les messages Discord ne s'affichent pas :** vérifie que **Message Content Intent** est activé sur le bot et qu'il a accès au salon.
- **Sous Linux GNOME, le raccourci Bureau ne se lance pas :** clic droit sur l'icône -> **Autoriser le lancement**, ou lance **ScreenPop** via la touche **Super**.

---

## Licence

Distribué sous licence [MIT](LICENSE).
