# ScreenPop

> **Affiche instantanément les photos, GIFs animés et vidéos d'un salon Discord en overlay par-dessus ton écran PC et/ou ta TV Android (NVIDIA Shield, Google TV, Chromecast...) sans couper ton jeu ni ton film !**

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Discord](https://img.shields.io/badge/Discord-discord.py-5865F2?logo=discord&logoColor=white)
![Platform](https://img.shields.io/badge/OS-Windows%20%7C%20Linux%20%7C%20macOS-23a55a)
![License](https://img.shields.io/badge/License-MIT-lightgrey)

---

## Fonctionnalités

- **Photos, GIFs animés & vidéos** : prend en charge les pièces jointes Discord (`.png`, `.jpg`, `.webp`, `.gif`, `.mp4`, `.webm`, `.mov`...) ainsi que les GIFs Tenor / Giphy et liens directs.
- **Double cible indépendante** : active ou désactive à chaud **ton PC**, **ta TV Android / NVIDIA Shield**, ou **les deux en même temps**.
- **Interface graphique moderne** : bouton **Allumer / Fermer le bot**, boutons **Tester Photo / Vidéo**, réglages de durée et journal en direct.
- **Calibration visuelle sur PC** : glisse et redimensionne librement le cadre n'importe où sur ton écran (même sur un 2e écran !) — sauvegardé automatiquement.
- **Son sur PC** : active ou coupe le son des vidéos affichées en overlay sur ton PC en un clic.
- **File d'attente intelligente** : si plusieurs amis envoient des médias en même temps, ils s'affichent proprement les uns après les autres, avec réaction `📺` / `🎬` sur Discord.
- **Processus overlay isolé** : la petite carte flottante s'affiche par-dessus tes fenêtres sans jamais ramener la fenêtre de configuration au premier plan.

---

## Prérequis

- **Python 3.10+** — [Télécharger Python](https://www.python.org/downloads/) *(sous Windows, coche bien **"Add python.exe to PATH"** lors de l'installation)*.
- *(Optionnel — pour la TV)* Une **NVIDIA Shield TV** ou box **Android TV / Google TV** sur le même réseau local avec l'application gratuite **TvOverlay** (Google Play Store).
- *(Optionnel — pour les fichiers `.gif` locaux sur TV)* [`ffmpeg`](https://ffmpeg.org/) installé pour convertir les `.gif` uploadés en boucle MP4 fluide sur TvOverlay *(les GIFs Tenor/Giphy et les GIFs sur PC fonctionnent déjà sans `ffmpeg`)*.

---

## Installation rapide

### Option A — Téléchargement simple (sans Git)
1. En haut de cette page GitHub, clique sur **`<> Code`** -> **`Download ZIP`**.
2. Extrais l'archive dans un dossier de ton choix (ex. `ScreenPop`).

### Option B — Avec Git
```bash
git clone https://github.com/TON_PSEUDO/ScreenPop.git
cd ScreenPop
```

---

### Sur Windows
1. Double-clique sur **`install.bat`** *(crée l'environnement Python, installe les dépendances, crée `.env` et ajoute un raccourci **ScreenPop** sur ton Bureau)*.
2. Configure ton bot Discord dans le fichier **`.env`** (voir la section suivante).
3. Double-clique sur le raccourci **ScreenPop** sur ton Bureau *(ou sur `ScreenPop.bat`)*.

### Sur Linux / macOS
```bash
chmod +x install.sh start.sh
./install.sh
```
Le script installe tout automatiquement et crée le raccourci **ScreenPop** dans ton menu d'applications (et sur ton Bureau sous Linux).
- Pour lancer : cherche **ScreenPop** dans tes applications, ou lance `./start.sh`.

---

## Configuration pas à pas

### 1. Créer et inviter ton bot Discord

1. Va sur le [Discord Developer Portal](https://discord.com/developers/applications) et clique sur **New Application** (donne-lui un nom, ex. `ScreenPop`).
2. Dans le menu de gauche -> **Bot** :
   - Clique sur **Reset Token** et copie le token *(ne le partage jamais !)*.
   - Descends à **Privileged Gateway Intents** et active **Message Content Intent** *(obligatoire pour que le bot voie les photos et vidéos)*, puis clique sur **Save Changes**.
3. Dans le menu de gauche -> **OAuth2** -> **OAuth2 URL Generator** :
   - Dans **Scopes / Champs d'application**, coche uniquement **`bot`**.
   - Dans **Permissions du bot**, coche :
     - **Voir les salons** (*View Channels*)
     - **Voir les anciens messages** (*Read Message History*)
     - **Ajouter des réactions** (*Add Reactions*)
   - Copie l'**URL générée** tout en bas, ouvre-la dans un nouvel onglet et invite le bot sur ton serveur.
4. Récupère l'**ID du salon Discord** à surveiller :
   - Dans Discord : **Paramètres utilisateur -> Avancés -> Mode développeur** (activé).
   - Clic droit sur le salon -> **Copier l'identifiant du salon**.

### 2. *(Optionnel)* Configurer la NVIDIA Shield / Android TV

> Si tu veux uniquement l'overlay sur ton PC, tu peux sauter cette étape et désactiver l'interrupteur **Android TV / Shield** dans ScreenPop.

1. Sur la NVIDIA Shield / Android TV, ouvre le **Google Play Store** et installe **TvOverlay**.
2. Ouvre **TvOverlay**, autorise **Afficher par-dessus d'autres applications**, et vérifie que l'**API REST** est activée (port `5001` par défaut).
3. Relève l'**adresse IP locale** de ta TV (*Paramètres -> Réseau et Internet -> ton réseau -> Adresse IP*, ex. `192.168.1.50`).

### 3. Remplir le fichier `.env`

Ouvre le fichier `.env` (ou clique sur **`⚙️ Ouvrir .env`** directement dans ScreenPop) et remplis au minimum :

```env
DISCORD_TOKEN=ton_token_discord_ici
DISCORD_CHANNEL_ID=123456789012345678
SHIELD_IP=192.168.1.50
```

| Variable | Description | Défaut |
| :--- | :--- | :--- |
| `DISCORD_TOKEN` | Token secret du bot Discord *(obligatoire)* | — |
| `DISCORD_CHANNEL_ID` | ID du salon Discord à écouter *(obligatoire)* | — |
| `SHIELD_IP` | IP locale de la Shield / Android TV *(optionnel)* | — |
| `SHIELD_PORT` | Port REST de TvOverlay | `5001` |
| `DISPLAY_SECONDS` | Durée d'affichage des photos (en secondes) | `5` |
| `VIDEO_DISPLAY_SECONDS` | Durée d'affichage des vidéos & GIFs (en secondes) | `5` |
| `OVERLAY_CORNER` | Coin par défaut (`bottom_end`, `bottom_start`, `top_end`, `top_start`) | `bottom_end` |
| `ENABLE_SHIELD` | Activer l'envoi vers la TV | `true` |
| `ENABLE_PC` | Activer l'overlay sur ce PC | `true` |
| `PC_VIDEO_SOUND` | Activer le son sur les vidéos PC | `true` |
| `IMAGE_MODE` | `url` (rapide) ou `base64` (si la TV bloque les URLs Discord) | `url` |

---

## Utilisation & Calibration

1. Lance **ScreenPop** et clique sur **`▶ Allumer le bot`**.
2. Active ou désactive indépendamment **📺 Android TV / Shield** et **🖥️ Cet ordinateur (PC)** selon tes besoins.
3. Clique sur **`📐 Calibrer taille & position`** dans la carte PC :
   - Déplace le cadre à la souris où tu veux (même sur un autre écran) et tire les bords ou le coin `◢` pour choisir la taille exacte.
   - Appuie sur **`✅ Enregistrer`** *(ou `Entrée`)*.
4. Utilise **`🧪 Tester Photo`** et **`🎬 Tester Vidéo`** pour vérifier ton affichage instantanément.
5. Tu peux réduire la fenêtre ScreenPop : le bot tourne tranquillement en arrière-plan !

---

## Dépannage rapide

- **Le bot est en ligne mais ne réagit pas aux photos** :
  - Vérifie que **Message Content Intent** est bien activé dans le Discord Developer Portal -> *Bot*.
  - Vérifie que `DISCORD_CHANNEL_ID` correspond au bon salon et que le bot a le droit de voir ce salon (notamment si c'est un salon privé).
- **Le texte s'affiche sur la Shield mais pas l'image** :
  - Passe `IMAGE_MODE=base64` dans `.env` et redémarre le bot.
- **Un fichier `.gif` envoyé depuis un PC ne s'anime pas sur la Shield** :
  - Vérifie que `ffmpeg` est installé sur la machine qui héberge ScreenPop, et que le pare-feu local autorise le port TCP `8765`.
- **Pas de son sur les vidéos de la Shield** :
  - C'est normal : l'application TvOverlay coupe volontairement le son des overlays vidéo pour ne pas interrompre le film ou le jeu en cours. Sur **PC**, le son est activable avec la case **🔊 Son sur les vidéos PC**.
- **Sous GNOME (Linux), le raccourci Bureau ne se lance pas au double-clic** :
  - Fais clic droit sur le raccourci -> **Autoriser le lancement** (*Allow Launching*), ou lance **ScreenPop** via la touche **Super (Windows)**.

---

## Licence

Distribué sous licence [MIT](LICENSE).
