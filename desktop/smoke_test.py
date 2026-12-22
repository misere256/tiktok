"""Vérifie que l'app construite démarre et répond (mode serveur seul, données dans un dossier temporaire)."""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
PORT = 8799

if sys.platform == "win32":
    exe = HERE / "dist" / "Clipdeck" / "Clipdeck.exe"
elif sys.platform == "darwin":
    exe = HERE / "dist" / "Clipdeck.app" / "Contents" / "MacOS" / "Clipdeck"
else:
    exe = HERE / "dist" / "Clipdeck" / "Clipdeck"

tmp = Path(tempfile.mkdtemp(prefix="clipdeck-test-"))
env = {**os.environ, "DATA_DIR": str(tmp / "data"), "MEDIA_DIR": str(tmp / "media")}
proc = subprocess.Popen([str(exe), "--headless", "--port", str(PORT)], env=env)


def get(path: str):
    with urllib.request.urlopen(f"http://127.0.0.1:{PORT}{path}", timeout=60) as r:
        body = r.read()
        return json.loads(body) if r.headers.get_content_type() == "application/json" else body


try:
    for _ in range(120):
        try:
            if get("/api/health")["ok"]:
                break
        except Exception:
            time.sleep(0.5)
    else:
        raise SystemExit("L'app ne répond pas")
    assert b"<div id=\"root\">" in get("/"), "interface absente"
    info = get("/api/system")
    assert info["desktop"] is True, info
    # ffmpeg et deno embarqués trouvables par l'app
    print("système :", info)
    print("✓ l'app démarre, sert l'interface et l'API")
finally:
    proc.terminate()
    try:
        proc.wait(10)
    except subprocess.TimeoutExpired:
        proc.kill()
    log = tmp / "data" / "clipdeck.log"
    if log.exists():
        print("--- clipdeck.log ---")
        print(log.read_text(encoding="utf-8", errors="replace")[-3000:])
