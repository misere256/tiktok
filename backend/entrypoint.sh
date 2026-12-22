#!/bin/sh
set -e
if [ "$YTDLP_AUTO_UPDATE" = "1" ]; then
  echo "[clipdeck] Mise à jour de yt-dlp..."
  pip install --quiet --upgrade "yt-dlp[default]" || echo "[clipdeck] Mise à jour impossible (hors ligne ?), on continue."
fi
mkdir -p "${DATA_DIR:-/data}"
exec "$@"
