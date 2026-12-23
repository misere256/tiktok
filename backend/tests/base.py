"""Dossier de données temporaire commun aux tests : à importer AVANT tout module de l'app."""
import os
import tempfile
from pathlib import Path

if "CLIPDECK_TEST_ROOT" not in os.environ:
    root = Path(tempfile.mkdtemp(prefix="clipdeck-test-"))
    dist = root / "dist"
    dist.mkdir()
    (dist / "index.html").write_text('<div id="root">APP</div>')
    (dist / "manifest.webmanifest").write_text("{}")
    os.environ.update(CLIPDECK_TEST_ROOT=str(root), DATA_DIR=str(root / "data"), MEDIA_DIR=str(root / "media"), FRONTEND_DIST=str(dist), REMOTE_PORT="18799")

ROOT = Path(os.environ["CLIPDECK_TEST_ROOT"])
