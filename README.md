# ScreenPop

> **Un seul bot Discord qui affiche instantanément les photos, GIFs animés et vidéos d'un salon en overlay effet glass sur ton PC, ta TV Android (NVIDIA Shield...) ET en direct chez tous tes amis connectés !**

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Discord](https://img.shields.io/badge/Discord-discord.py-5865F2?logo=discord&logoColor=white)
![Platform](https://img.shields.io/badge/OS-Windows%20%7C%20Linux%20%7C%20macOS-23a55a)
![License](https://img.shields.io/badge/License-MIT-lightgrey)

---

## Comment ça marche ?

- **1 seul Hôte** (toi) héberge le bot Discord avec ton token privé et active le relais intégré + le tunnel gratuit **Cloudflare**.
- **Tes amis n'ont RIEN à configurer sur Discord** *(aucun compte développeur, aucun token !)* : ils choisissent le mode **👥 Ami**, collent ton **lien d'invitation** (`screenpop://...`), cliquent sur **Se connecter**, et reçoivent instantanément les médias sur leur PC et/ou leur TV !

---

## Fonctionnalités

- **Photos, GIFs animés & vidéos** : pièces jointes Discord (`.png`, `.jpg`, `.webp`, `.gif`, `.mp4`, `.webm`, `.mov`...), GIFs Tenor / Giphy et liens directs.
- **Mode Hôte + Mode Ami (Relais WebSocket protégé par mot de passe)** : un seul bot diffuse en temps réel à tous les amis connectés, avec lien d'invitation en 1 clic (`📋 Copier l'invitation`) et reconnexion automatique.
- **Overlay PC effet glass / blur épuré** : s'ajuste automatiquement aux proportions exactes de chaque photo/vidéo, sans contour noir, avec le pseudo centré en haut.
- **Calibration visuelle sur PC** : glisse et redimensionne librement le cadre où tu veux sur ton écran (même sur un 2e écran !).
- **Double cible locale indépendante** : active ou désactive à chaud **ton PC** (avec ou sans son sur les vidéos) et/ou **ta TV Android / NVIDIA Shield** (via TvOverlay).
- **Processus overlay isolé** : la petite fenêtre flottante ne ramène jamais la fenêtre principale au premier plan.

---

## Installation rapide (Windows, Linux, macOS)

### Prérequis
- **Python 3.10+** — [Télécharger Python](https://www.python.org/downloads/) *(sous Windows, coche bien **"Add python.exe to PATH"** pendant l'installation)*.

### 1. Télécharger ScreenPop
- **Sans Git** : clique sur **`<> Code`** -> **`Download ZIP`** en haut de cette page, puis extrais le dossier.
- **Avec Git** :
  ```bash
  git clone https://github.com/Keymixx/ScreenPop.git
  cd ScreenPop
  ```

### 2. Lancer l'installeur
- **Windows** : double-clique sur **`install.bat`** *(installe tout et crée le raccourci **ScreenPop** sur ton Bureau)*. Ensuite, lance **ScreenPop** depuis ton Bureau ou **`ScreenPop.bat`**.
- **Linux / macOS** :
  ```bash
  chmod +x install.sh start.sh
  ./install.sh
  ```
  Ensuite, lance **ScreenPop** depuis le menu d'applications ou `./start.sh`.

---

## Guide pour les Amis (Mode Client — 30 secondes, 0 token)

1. Installe et lance **ScreenPop** (étapes ci-dessus).
2. En haut de la fenêtre, clique sur **`👥 Ami (Rejoindre sans token)`**.
3. Colle le **lien d'invitation** (`screenpop://...#motdepasse`) que l'hôte t'a envoyé *(l'adresse et le mot de passe se remplissent tout seuls !)*.
4. *(Optionnel)* Clique sur **`📐 Calibrer taille & position`** pour placer l'overlay où tu veux sur ton écran, et désactive **Android TV / Shield** si tu n'utilises que ton PC.
5. Clique sur **`▶ Se connecter`** — c'est prêt ! Tu peux réduire la fenêtre.

---

## Guide pour l'Hôte (1 seule personne qui héberge le bot)

### 1. Créer et inviter ton bot Discord
1. Va sur le [Discord Developer Portal](https://discord.com/developers/applications) -> **New Application** (ex. `ScreenPop`).
2. Onglet **Bot** :
   - Clique sur **Reset Token** et copie le token *(garde-le strictement secret !)*.
   - Active **Message Content Intent** dans *Privileged Gateway Intents*, puis sauvegarde.
3. Onglet **OAuth2** -> **OAuth2 URL Generator** :
   - Coche **`bot`** dans *Scopes / Champs d'application*.
   - Coche **Voir les salons**, **Voir les anciens messages**, **Ajouter des réactions**.
   - Ouvre l'**URL générée** pour inviter le bot sur ton serveur.
4. Dans Discord (*Paramètres -> Avancés -> Mode développeur* activé), fais clic droit sur le salon cible -> **Copier l'identifiant du salon**.
5. Dans ScreenPop, clique sur **`⚙️ Ouvrir .env`** et renseigne `DISCORD_TOKEN` et `DISCORD_CHANNEL_ID`.

### 2. Installer `cloudflared` (pour partager gratuitement à tes amis sur Internet sans toucher à ta box)
Installe simplement **Cloudflare Tunnel** (`cloudflared`) une seule fois sur la machine Hôte :
- **Linux (Fedora / Debian / Ubuntu)** : télécharge le binaire officiel sur [github.com/cloudflare/cloudflared/releases](https://github.com/cloudflare/cloudflared/releases) (ou `sudo dnf install cloudflared` / `winget install Cloudflare.cloudflared` sous Windows / `brew install cloudflared` sous macOS).
- Tu peux aussi simplement déposer le fichier `cloudflared` (ou `cloudflared.exe`) dans le dossier de **ScreenPop** : l'application le détecte automatiquement !

### 3. Démarrer et inviter tes amis
1. Choisis le mode **`🏠 Hôte (Bot Discord + Relais)`**.
2. Vérifie que **`🌐 Partager aux amis`** et **`☁️ Tunnel Cloudflare`** sont cochés.
3. Clique sur **`▶ Allumer l'hôte`**.
4. Dès que le lien apparaît (quelques secondes), clique sur **`📋 Copier l'invitation`** et envoie-le à tes amis !
   - Le compteur **`👥 X ami(s)`** t'affiche en direct qui est connecté.
   - *(Note : les tunnels rapides Cloudflare changent d'adresse à chaque redémarrage de l'hôte — il suffit de recliquer sur « Copier l'invitation » quand tu relances une session.)*

---

## Option Cloud gratuit 24h/24 (Render — sans laisser ton PC allumé)

Si tu veux un lien **fixe permanent** qui tourne **24h/24** même PC éteint (toi et tes amis vous connectez tous en mode **👥 Ami**) :

1. Crée un compte gratuit sur [render.com](https://render.com) (sans carte bancaire) et connecte ton compte GitHub.
2. Clique sur **New + -> Web Service** -> choisis ton dépôt **`ScreenPop`**.
3. Configure :
   - **Build Command** : `pip install -r requirements-server.txt`
   - **Start Command** : `python server.py`
   - **Instance Type** : `Free`
4. Ajoute ces **3 Environment Variables** dans Render :
   - `DISCORD_TOKEN` = ton token de bot Discord
   - `DISCORD_CHANNEL_ID` = l'ID du salon Discord
   - `RELAY_PASSWORD` = un mot de passe de ton choix (ex. `mon-code-secret`)
5. Clique sur **Deploy Web Service**. Render te donne une adresse fixe du type `https://screenpop-relay.onrender.com`.
6. Ton lien d'invitation permanent pour toi et tous tes amis est :
   ```text
   screenpop://screenpop-relay.onrender.com/ws#mon-code-secret
   ```
   *(Astuce : sur le plan gratuit Render, le service se met en veille après 15 min sans visite HTTP. Ajoute un monitor gratuit sur [UptimeRobot](https://uptimerobot.com/) ou [cron-job.org](https://cron-job.org/) qui ping `https://screenpop-relay.onrender.com/` toutes les 10 minutes pour le garder éveillé en permanence !)*

*(Un [Dockerfile](Dockerfile) et un [render.yaml](render.yaml) sont également fournis pour déployer sur Koyeb, Railway, Fly.io ou un VPS.)*

---

## Optionnel : Afficher aussi sur une NVIDIA Shield / Android TV

1. Sur la Shield / Android TV, installe l'application gratuite **TvOverlay** depuis le Google Play Store.
2. Ouvre **TvOverlay**, autorise **Afficher par-dessus d'autres applications**, et vérifie que l'**API REST** est activée (port `5001`).
3. Relève l'IP locale de la TV (*Paramètres -> Réseau et Internet*) et entre-la dans le champ **IP** de la carte **📺 Android TV / Shield** dans ScreenPop.
4. *(Optionnel)* Installe [`ffmpeg`](https://ffmpeg.org/) si tu veux aussi que les fichiers `.gif` locaux s'animent en boucle MP4 sur TvOverlay.

---

## Dépannage rapide

- **Le bot ne réagit pas aux photos** : vérifie que **Message Content Intent** est activé dans le Discord Developer Portal -> *Bot*, et que le bot a accès au salon.
- **Un ami n'arrive pas à se connecter** : vérifie que `cloudflared` est bien installé sur le PC Hôte (un lien `screenpop://....trycloudflare.com/ws#...` doit s'afficher) et que l'hôte est bien allumé.
- **Pas de son sur la Shield** : c'est une limitation volontaire de TvOverlay (pour ne pas couper un film). Sur **PC**, le son est activable avec la case **🔊 Son sur les vidéos PC**.
- **Image manquante sur TvOverlay** : passe `IMAGE_MODE=base64` dans `.env`.

---

## Licence

Distribué sous licence [MIT](LICENSE).
