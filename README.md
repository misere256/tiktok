# Clipdeck

Atelier local pour préparer des vidéos courtes (TikTok, Reels, Shorts) : chercher des vidéos sources,
repérer les **moments les plus revus**, et exporter des extraits propres (original ou vertical 9:16),
sans faire de screen record.

Générique par design : rien n'est spécifique à une thématique. Les extraits sont rangés par **projet** (une vidéo à préparer).

## Installer l'app (rien d'autre à installer)

Clipdeck est une vraie application : tout est embarqué (moteur, ffmpeg, yt-dlp…). Pas de Docker, pas de Python.

| | Fichier | Installation |
|---|---|---|
| **Windows 10 / 11** | `Clipdeck-<version>-Windows-Setup.exe` | Double-clic → suivant. Aucun droit administrateur. Raccourci dans le menu Démarrer. |
| Windows (sans installation) | `Clipdeck-<version>-Windows-portable.zip` | Dézipper n'importe où, lancer `Clipdeck.exe`. |
| **Mac Apple Silicon** (M1, M2…) | `Clipdeck-<version>-macOS-AppleSilicon.dmg` | Ouvrir le .dmg, glisser Clipdeck dans Applications. macOS 12 Monterey minimum. |
| **Mac Intel** (Mac plus anciens) | `Clipdeck-<version>-macOS-Intel.dmg` | Idem. macOS 10.15 Catalina minimum. |

**Premier lancement sur Mac** : l'app n'est pas signée par un compte développeur Apple (payant), macOS la bloque
donc la première fois. Clic droit sur Clipdeck → **Ouvrir** → **Ouvrir** (sur macOS récent :
Réglages système → Confidentialité et sécurité → **Ouvrir quand même**). Ensuite elle s'ouvre normalement.
Si macOS dit que l'app est « endommagée » : `xattr -dr com.apple.quarantine /Applications/Clipdeck.app` dans le Terminal.

**Windows SmartScreen** peut afficher « Windows a protégé votre ordinateur » (app non signée) : **Informations
complémentaires** → **Exécuter quand même**.

### Où sont mes fichiers ?

| | Extraits vidéo | Base de données, journal |
|---|---|---|
| Windows | `Vidéos\Clipdeck\clips` | `%LOCALAPPDATA%\Clipdeck` |
| Mac | `Films/Clipdeck/clips` | `~/Library/Application Support/Clipdeck` |

Le bouton **Ouvrir le dossier** de la bibliothèque y mène directement (et chaque extrait a **Afficher dans le dossier**,
pratique pour glisser dans CapCut / Premiere). Désinstaller l'app ne supprime ni les extraits ni la base.

### En cas de problème

- Si l'interface ne démarre pas, la fenêtre affiche le détail de l'erreur.
- Le journal `clipdeck.log` est dans le dossier des données (voir le tableau ci-dessus). Il indique la version du
  système, chaque démarrage et les erreurs de l'interface.
- Inspecteur web (développeur) : lancer l'app avec `--debug`, puis clic droit → Inspecter. Sur Mac :
  `/Applications/Clipdeck.app/Contents/MacOS/Clipdeck --debug` dans le Terminal.

### Mises à jour de yt-dlp

YouTube change souvent. Au démarrage, l'app vérifie en arrière-plan s'il existe une version plus récente de yt-dlp,
la télécharge (empreinte SHA-256 vérifiée) et l'utilise au lancement suivant. Rien à faire.

## Contrôler depuis le téléphone

Bouton **Téléphone** en bas à gauche : toute l'app s'utilise depuis le téléphone, dans son navigateur. L'ordinateur
fait le travail (recherche, découpe, export) : il doit rester **allumé, sans mise en veille, avec Clipdeck ouvert**.

1. Choisir **Wi-Fi** (à la maison, direct) ou **Partout** (Wi-Fi, 4G / 5G, via une connexion chiffrée).
2. Scanner le QR code et toucher **Connecter**. Le téléphone reste connecté ensuite.
3. Pour l'avoir comme une app : menu de partage du navigateur, puis **Sur l'écran d'accueil**. Si un code est demandé,
   saisir celui affiché sur l'ordinateur.

Les extraits s'enregistrent **directement sur le téléphone**. Sur iPhone en mode **Partout**, la feuille de partage
propose **Enregistrer la vidéo** (dans Photos) ; en mode Wi-Fi, la vidéo arrive dans Fichiers.

Sécurité : désactivé par défaut. Chaque téléphone se connecte avec un code à usage unique valable 5 min, et peut être
déconnecté à tout moment depuis l'ordinateur. Rien à ouvrir sur la box, pas de compte. Le mode **Partout** passe par le
relais public [OpenTunnel](https://opentunnel.xyz) (open source) : le chiffrement HTTPS se termine sur l'ordinateur, le
relais ne voit donc pas les données. Si ce service est en panne, le mode **Wi-Fi** continue de fonctionner. En Wi-Fi, la
connexion n'est pas chiffrée : à réserver à un réseau de confiance.

## Envoi sur mobile

Bouton **Envoyer sur mobile** (sur un extrait, en haut de la bibliothèque, ou sur un projet) :

- **QR code** : le téléphone, sur le même Wi-Fi, scanne et télécharge les vidéos (ou un .zip) depuis une page
  web, sans appli. Fonctionne avec iPhone et Android, depuis Windows comme depuis Mac.
- **AirDrop (app Mac)** : bouton **Envoyer par AirDrop** qui ouvre directement la fenêtre AirDrop de macOS
  avec les fichiers choisis.
- Version navigateur (mode Docker) : bouton de partage système quand le navigateur le permet (Safari → AirDrop,
  Chrome/Edge → Partage à proximité).

Sécurité : l'interface de l'app n'est accessible que depuis la machine (`127.0.0.1`). Le port `8766` ne sert
qu'aux partages : il n'écoute que pendant un partage, via un lien aléatoire en lecture seule limité aux fichiers
choisis, qui expire après 10 min ou dès la fermeture de la fenêtre. Rien n'est exposé sur internet (pas de
redirection de port sur la box). Au premier partage, le pare-feu Windows / macOS demande d'autoriser Clipdeck :
accepter pour les **réseaux privés** uniquement.

L'adresse du PC sur le Wi-Fi est détectée automatiquement ; sinon l'app la demande et la mémorise.

## Fonctionnalités

- **Recherche YouTube** par mots-clés ou lien direct, sans limite de résultats (bouton **Charger plus**, page suivante préparée à l'avance), avec **sélection multiple** : extraction automatique des
  pics de revisionnage de plusieurs vidéos en une fois (nombre de pics, format et projet au choix).
- **Éditeur façon logiciel de montage** : lecteur sans contrôles YouTube, timeline avec courbe « les plus revus »,
  bornes d'entrée/sortie à glisser, timecodes éditables, zoom molette et vue d'ensemble.
- **Recadrage vertical 9:16** directement sur l'image : bascule 16:9 / 9:16 sur le lecteur, cadre à glisser.
- **Raccourcis** : Espace lecture · I / O entrée / sortie · ← → ±1 s (Maj ±0,1 s) · P lire la sélection · E exporter.
- **Export** : seul le segment est téléchargé, puis ré-encodé en H.264/AAC (compatible montage).
- **Bibliothèque** filtrable (projet, format) et **projets** avec un projet actif par défaut.
- **File de tâches** en arrière-plan avec progression en direct, reprise automatique après redémarrage.

## Studio : styles, textes, 3D, montage

Tout est utilisable à la main ; Claude est facultatif.

- **Styles** : ajouter quelques vidéos d'exemple (lien ou fichier). Clipdeck garde leur texte, leur rythme et une planche
  d'images, puis efface la vidéo. La fiche de style décrit la méthode (accroche, ton, structure, visuel, à éviter).
- **Textes** : scripts, paroles, accroches et légendes, avec un contrôle d'originalité par rapport aux exemples et aux anciens textes.
- **Scènes 3D** : modèles réglables avec aperçu en direct, texte 3D et fichiers `.glb`. Le rendu final passe par
  [Blender](https://www.blender.org) (gratuit, 4.2 ou plus récent, à installer soi-même). Sans Blender, un rendu plus simple reste disponible.
  Un rendu arrêté reprend où il en était.
- **Montages** : plans, musique, voix et sous-titres animés, en 1080 x 1920.

### Relier Claude

Page **Claude** de l'app, deux façons :

1. **Avec un abonnement** (rien de plus à payer) : installer l'extension fournie dans l'app Claude pour ordinateur, et importer les
   quatre méthodes de travail (skills). Clipdeck doit être ouvert.
2. **Avec une clé API** (payée à l'usage) : active les boutons « Générer », avec un plafond mensuel. La clé reste sur l'ordinateur.

Claude prépare, l'utilisateur valide : il ne peut ni supprimer, ni publier, ni lancer un rendu final. Un texte trop proche d'un exemple est refusé.
Ces réglages ne sont pas accessibles depuis le téléphone.

## Construire l'app

### Automatiquement avec GitHub (recommandé : Windows + Mac en une fois)

Le workflow `.github/workflows/desktop.yml` construit l'installeur Windows et les deux .dmg Mac (Apple Silicon et
Intel) sur les machines de GitHub. Une fois le code sur un dépôt GitHub :

- **Actions** → **Build desktop** → **Run workflow** : les fichiers sont dans les *artifacts* du run ;
- ou pousser un tag (`git tag v0.2.0 && git push --tags`) : ils sont publiés dans une **Release** GitHub.

Chaque build vérifie que l'app démarre (`desktop/smoke_test.py`). Version : fichier `desktop/VERSION`.

### Sur sa propre machine

Un Mac ne peut construire que l'app Mac, un PC que l'app Windows. Rien n'est installé sur le système :
Python et les outils de build vont dans `desktop/.toolchain/` (supprimable). L'interface est compilée avec
npm s'il est présent, sinon dans un conteneur Docker.

```powershell
powershell -ExecutionPolicy Bypass -File desktop\build-windows.ps1
```
```sh
sh desktop/build-mac.sh
```

Résultat dans `desktop/release/`. Sous Windows, l'installeur `Setup.exe` est produit si
[Inno Setup](https://jrsoftware.org/isinfo.php) est présent, sinon seulement le zip portable.
Si le projet est dans un dossier très profond (chemins > 260 caractères), définir `CLIPDECK_TOOLCHAIN`
vers un chemin court (ex. `C:\cdtc`).

Composition de l'app : Python + backend (PyInstaller, `desktop/clipdeck.spec`), interface compilée,
ffmpeg/ffprobe et deno (runtime JavaScript utilisé par yt-dlp pour YouTube, `desktop/fetch_binaries.py`),
fenêtre native [pywebview](https://pywebview.flowrl.com/) (WebView2 sous Windows, WebKit sous macOS).
Lanceur : `desktop/clipdeck_desktop.py` (`--headless` pour lancer le serveur seul).

## Mode développement (Docker)

Docker ne sert qu'au développement : le code est modifiable à chaud sans rien installer sur la machine.

| | Windows (PowerShell) | Mac (Terminal) |
|---|---|---|
| App complète dans Docker | `.\start.ps1` | `sh start.sh` |
| Après une mise à jour du code | `.\start.ps1 -Build` | `sh start.sh --build` |
| Arrêter | `docker compose down` | `docker compose down` |
| Logs | `docker compose logs -f` | `docker compose logs -f` |

Puis **http://localhost:8765**. Données dans `data/` (extraits dans `data/media/clips/`). Les scripts détectent l'IP
du Wi-Fi pour l'envoi sur mobile. Docker Desktop (ou [Colima](https://github.com/abiosoft/colima) sur un vieux Mac).

Rechargement à chaud du frontend :

```sh
docker compose -f compose.yaml -f compose.dev.yaml up
```
- Frontend : http://localhost:5173
- API + documentation interactive : http://localhost:8765/docs

Tests de sécurité de l'accès téléphone :

```sh
docker run --rm --entrypoint python -v ./backend:/src -w /src clipdeck:latest -m unittest discover -s tests
```

## Architecture

```
backend/app/
  main.py            app FastAPI, sert aussi le frontend compilé
  desktop.py         pont vers les fonctions natives (AirDrop), renseigné par le lanceur
  models.py          modèle générique : Project, Clip, Job
  jobs.py            file de tâches générique (@handler("type"))
  providers/         sources vidéo (interface VideoProvider)
    youtube.py       implémentation yt-dlp (recherche, infos, heatmap, téléchargement partiel)
  services/
    moments.py       détection des moments forts depuis la heatmap
    clips.py         pipeline d'export (handler "clip.export")
    batch.py         extraction des pics sur plusieurs vidéos (handler "moments.batch")
    ffmpeg.py        rendu / recadrage / miniatures
    share.py         serveur de partage vers mobile (QR code)
    remote.py        accès depuis un téléphone : modes, codes, sessions (contrôle d'accès : ../remote_gate.py)
    tunnel.py        tunnel OpenTunnel, exécuté par Deno (frontend/tunnel/bridge.mjs)
    netinfo.py       détection de l'IP locale
  api/               routes REST
frontend/src/        React + TypeScript (Vite)
desktop/             app installable : lanceur, build PyInstaller, installeurs
```

### Étendre

- **Nouvelle source vidéo** (TikTok, Instagram, Twitch…) : créer une classe `VideoProvider` dans
  `providers/` et l'enregistrer dans `providers/__init__.py`. Le reste de l'app fonctionne tel quel.
- **Nouveau traitement en arrière-plan** (transcription, détection de scènes, montage auto…) :
  écrire une fonction décorée `@handler("mon.type")` et la lancer avec `runner.submit("mon.type", {...})`.
- **Fonctions IA** : toujours optionnelles, branchées comme un provider/handler supplémentaire.

## Pistes suivantes

- Recherche dans les paroles / sous-titres → timestamp exact d'une phrase
- Veille (RSS, chaînes YouTube suivies)
- Formats de vidéos configurables (champs libres) et idées assistées par IA (optionnel)
- Pré-montage automatique, textes, sous-titres
