<div align="center">

# ScreenPop

**Affiche instantanément les photos, GIFs et vidéos d'un salon Discord en overlay effet *glass* sur ton PC (et ta TV Android), sans couper ton jeu ni ton film.**

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Platform](https://img.shields.io/badge/OS-Windows%20%7C%20Linux%20%7C%20macOS-23a55a)
![Discord](https://img.shields.io/badge/Discord-Bot%20%2B%20Relais-5865F2?logo=discord&logoColor=white)
![License](https://img.shields.io/badge/Licence-MIT-lightgrey)

</div>

---

## Ce que fait ScreenPop

- **Photos, GIFs animés, vidéos & Reels** : pièces jointes Discord, GIFs Tenor/Giphy, GIFs favoris, **Instagram Reels**, **TikTok** et **YouTube Shorts** directement par lien !
- **Overlay *glass* discret** : contour flouté translucide sans boîte noire, ajusté automatiquement aux proportions de chaque image ou vidéo, avec le pseudo de l'expéditeur centré en haut.
- **Durée intelligente** : les photos et GIFs restent 5 s *(réglable)* ; les vidéos jouent leur **durée réelle** et se ferment toutes seules à la fin.
- **Contrôle instantané** : ferme une vidéo à tout moment *(bouton `✕`, clic dessus, touche `Échap` ou bouton `⏹ Fermer l'overlay`)* et ajuste le volume en direct *(curseur ou molette de la souris sur la vidéo)*.
- **Calibration visuelle** : glisse et redimensionne le cadre où tu veux sur ton écran *(y compris sur un 2e écran)*.
- **Présence en direct** : vois qui a ScreenPop allumé dans l'appli (`👥 En ligne`), dans le statut du bot Discord, ou en tapant `!qui` dans le salon.
- **Option TV Android / NVIDIA Shield** : affiche aussi sur ta TV via *TvOverlay*, activable indépendamment du PC.

---

## Installation (pour rejoindre un serveur ScreenPop)

> **Tu n'as besoin d'aucun compte développeur Discord ni de toucher au moindre fichier de configuration.** Il te faut juste le lien d'invitation fourni par ton ami !

### 1. Installer Python *(si tu ne l'as pas déjà)*
Télécharge **Python 3.11 ou 3.12** sur [python.org/downloads](https://www.python.org/downloads/).
- **Important sur Windows** : coche bien la case **`Add python.exe to PATH`** en bas du premier écran d'installation.

### 2. Télécharger et installer ScreenPop

1. En haut de cette page GitHub, clique sur le bouton vert **`<> Code`** -> **`Download ZIP`**.
2. Extrais le dossier `.zip` où tu veux *(par exemple dans `Documents/ScreenPop`)*.
3. Lance l'installeur selon ton système :

| Système | Installation (1 seule fois) | Lancer l'application |
| :--- | :--- | :--- |
| **Windows** | Double-clique sur **`install.bat`** | Double-clique sur **ScreenPop** sur ton Bureau *(ou `ScreenPop.bat`)* |
| **Linux / macOS** | Ouvre un terminal dans le dossier et lance :<br>`chmod +x install.sh start.sh && ./install.sh` | Cherche **ScreenPop** dans ton menu d'applications *(ou `./start.sh`)* |

### 3. Se connecter (10 secondes)

1. Ouvre **ScreenPop**.
2. Dans **Serveur**, colle le lien d'invitation de ton ami *(ex. `screenpop://...#motdepasse` — l'adresse et le mot de passe se remplissent tout seuls !)*.
3. Entre ton nom dans **Mon pseudo** *(c'est ce qui s'affichera chez tes amis dans `👥 En ligne`)*.
4. Clique sur **`▶ Se connecter`** — le voyant passe au vert, c'est prêt ! Tu peux réduire la fenêtre.

---

## Utilisation au quotidien

| Action | Comment faire |
| :--- | :--- |
| **Placer / redimensionner l'overlay** | Clique sur **`📐 Calibrer taille & position`**, déplace et redimensionne le cadre, puis clique sur **`✓ OK`** *(ou `Entrée`)*. |
| **Régler le volume des vidéos** | Utilise le curseur **`🔊 Son`** dans ScreenPop **ou** fais défiler la **molette de la souris** directement sur la vidéo en cours. |
| **Fermer une vidéo trop longue** | Clique sur **`✕`** en haut à droite de la vidéo, clique sur la vidéo, appuie sur **`Échap`** ou clique sur **`⏹ Fermer l'overlay`**. |
| **Tester sans attendre Discord** | Clique sur **`🧪 Tester Photo`** ou **`🎬 Tester Vidéo`**. |
| **Voir qui a ScreenPop allumé** | Regarde la barre **`👥 En ligne`** dans ScreenPop, le statut du bot Discord, ou tape **`!qui`** dans le salon. |
| **Mettre à jour ScreenPop** | Clique sur **`🔄`** en haut (ou sur la bannière **`⬇ Mettre à jour & redémarrer`**) — tes réglages `.env` sont conservés ! |

---

## Optionnel : Afficher aussi sur une TV Android / NVIDIA Shield

1. Installe l'application gratuite **TvOverlay** depuis le Google Play Store sur ta NVIDIA Shield / Android TV.
2. Ouvre **TvOverlay**, autorise **Afficher par-dessus d'autres applications** et vérifie que l'**API REST** est activée *(port `5001`)*.
3. Note l'IP locale de ta TV (*Paramètres -> Réseau et Internet -> ton réseau -> Adresse IP*).
4. Dans ScreenPop, active l'interrupteur **📺 Android TV / Shield** et entre l'IP de ta TV.

*(Note : TvOverlay coupe volontairement le son des overlays vidéo sur TV pour ne pas interrompre le film ou le jeu en cours. Pour que les fichiers `.gif` locaux s'animent en boucle sur TV, installe `ffmpeg` sur ton PC.)*

---

## Héberger ton propre serveur 24h/24 *(gratuit sur Render)*

> Cette partie concerne uniquement la personne qui souhaite créer et héberger **son propre bot Discord** pour son groupe d'amis.

<details>
<summary><strong>1. Créer et inviter le bot Discord</strong></summary>

1. Va sur le [Discord Developer Portal](https://discord.com/developers/applications) -> **New Application** (ex. `ScreenPop`).
2. Dans l'onglet **Bot** :
   - Clique sur **Reset Token** et copie le token *(ne le partage jamais !)*.
   - Active **Message Content Intent** dans *Privileged Gateway Intents*, puis sauvegarde.
3. Dans l'onglet **OAuth2 -> OAuth2 URL Generator** :
   - Coche **`bot`** dans *Scopes / Champs d'application*.
   - Coche **Voir les salons**, **Voir les anciens messages**, **Ajouter des réactions** *(et **Envoyer des messages** pour la commande `!qui`)*.
   - Ouvre l'**URL générée** pour inviter le bot sur ton serveur.
4. Dans Discord (*Paramètres -> Avancés -> Mode développeur*), fais clic droit sur le salon à écouter -> **Copier l'identifiant du salon**.

</details>

<details>
<summary><strong>2. Déployer gratuitement sur Render (sans carte bancaire)</strong></summary>

1. Crée un compte gratuit sur [render.com](https://render.com) et connecte ton dépôt GitHub `ScreenPop`.
2. Clique sur **New + -> Web Service** -> sélectionne le dépôt **`ScreenPop`**.
3. Configure :
   - **Build Command** : `pip install -r requirements-server.txt`
   - **Start Command** : `python server.py`
   - **Instance Type** : **`Free`**
4. Ajoute ces **3 Environment Variables** :
   - `DISCORD_TOKEN` : le token secret de ton bot Discord
   - `DISCORD_CHANNEL_ID` : l'ID du salon Discord
   - `RELAY_PASSWORD` : un mot de passe secret de ton choix
5. Clique sur **Deploy Web Service**. Une fois en ligne (`Live`), ton lien d'invitation permanent à donner à tes amis est :
   ```text
   screenpop://TON-APP.onrender.com/ws#TON_MOT_DE_PASSE
   ```
6. **Éviter la mise en veille gratuite (15 min)** : crée un ping gratuit toutes les **10 minutes** sur [cron-job.org](https://cron-job.org/) vers `https://TON-APP.onrender.com/`.

*(Un [Dockerfile](Dockerfile) et un [render.yaml](render.yaml) sont également inclus pour Koyeb, Railway, Fly.io ou un VPS.)*

</details>

---

## Dépannage rapide

- **Le lien d'invitation ne se connecte pas** : vérifie que le serveur Render est bien `Live` en ouvrant `https://TON-APP.onrender.com/` dans ton navigateur *(il doit afficher `ScreenPop Relay OK (X en ligne)`)*.
- **Mot de passe incorrect** : vérifie le mot de passe après le `#` ou clique sur **`👁`** pour vérifier ce qui est saisi.
- **Les photos Discord n'apparaissent pas** : vérifie que **Message Content Intent** est activé côté bot Discord et que le bot a accès au salon.
- **Sous Linux GNOME, le raccourci Bureau ne se lance pas** : fais clic droit sur l'icône -> **Autoriser le lancement**, ou lance **ScreenPop** via la touche **Super (Windows)**.
- **Sous Linux Hyprland** : l'overlay s'épingle automatiquement sur ton workspace actif via `hyprctl`.

---

## Licence

Distribué sous licence [MIT](LICENSE).
