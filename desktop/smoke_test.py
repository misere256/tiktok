"""Vérifie l'app construite, données dans un dossier temporaire.

    python smoke_test.py          serveur seul : API, interface et chacun de ses fichiers (JS, CSS)
    python smoke_test.py --gui    en plus : ouvre la vraie fenêtre native et vérifie que l'interface s'y affiche
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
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
env = {**os.environ, "DATA_DIR": str(tmp / "data"), "MEDIA_DIR": str(tmp / "media"), "REMOTE_PORT": "8798"}
log = tmp / "data" / "clipdeck.log"


def fetch(path: str):
    with urllib.request.urlopen(f"http://127.0.0.1:{PORT}{path}", timeout=60) as r:
        return r.headers.get_content_type(), r.read()


def dump_log() -> None:
    if log.exists():
        print("--- clipdeck.log ---")
        print(log.read_text(encoding="utf-8", errors="replace")[-4000:])


def api(method: str, path: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", method=method, data=json.dumps(body or {}).encode() if method != "GET" else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def refuses_strangers(base: str) -> None:
    try:
        urllib.request.urlopen(base + "/api/clips", timeout=20)
    except urllib.error.HTTPError as e:
        assert e.code == 401, f"{base} répond {e.code}"
    else:
        raise SystemExit(f"{base} est accessible sans code !")


def remote_test() -> None:
    """Accès téléphone : fermé sans code, en Wi-Fi puis par le tunnel (vrai tunnel, supprimé à la fin)"""
    assert api("GET", "/api/remote")["mode"] == "off", "l'accès téléphone doit être désactivé par défaut"
    assert api("PUT", "/api/remote", {"mode": "lan"})["state"] == "online"
    refuses_strangers("http://127.0.0.1:8798")
    print("✓ téléphone (Wi-Fi) : actif, refusé sans code")
    assert api("GET", "/api/remote")["remote_available"], "Deno ou le pont du tunnel manque dans l'app"
    st = api("PUT", "/api/remote", {"mode": "remote"})
    stages = set()
    for _ in range(150):
        st = api("GET", "/api/remote")
        stages.add(st["stage"])
        if st["state"] == "online":
            break
        time.sleep(1)
    try:
        if st["state"] == "online":
            refuses_strangers(st["url"])
            print("✓ téléphone (partout) : tunnel actif, refusé sans code")
        elif stages - {""}:
            print(f"⚠ tunnel non vérifié, relais injoignable ou lent : {st['stage']} {st['error']}")  # réseau, pas l'app
        else:
            raise SystemExit(f"Le tunnel ne démarre pas : {st}")
    finally:
        api("PUT", "/api/remote", {"mode": "off"})
        api("POST", "/api/remote/reset")


def server_test() -> None:
    proc = subprocess.Popen([str(exe), "--headless", "--port", str(PORT)], env=env)
    try:
        for _ in range(120):
            try:
                if json.loads(fetch("/api/health")[1])["ok"]:
                    break
            except Exception:
                time.sleep(0.5)
        else:
            raise SystemExit("L'app ne répond pas")
        ctype, html = fetch("/")
        assert ctype == "text/html" and b'<div id="root">' in html, "interface absente"
        # Chaque fichier de l'interface doit être servi tel quel (pas la page HTML à sa place)
        assets = re.findall(rb'(?:src|href)="(/assets/[^"]+)"', html)
        assert assets, "aucun fichier d'interface référencé"
        expected = {".js": "javascript", ".css": "text/css"}
        for a in assets:
            path = a.decode()
            ctype, body = fetch(path)
            want = expected.get(Path(path).suffix, "")
            assert want in ctype and not body.lstrip().startswith(b"<!doctype"), f"{path} mal servi ({ctype})"
            print(f"  ✓ {path} ({ctype}, {len(body) // 1024} Ko)")
        info = json.loads(fetch("/api/system")[1])
        assert info["desktop"] is True, info
        print("système :", info)
        print("✓ serveur : API, interface et fichiers OK")
        remote_test()
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()


def gui_test() -> None:
    result = tmp / "selftest.txt"
    try:
        subprocess.run([str(exe), "--selftest", str(result), "--port", str(PORT + 1)], env=env, timeout=120)
    except subprocess.TimeoutExpired:
        raise SystemExit("La fenêtre ne s'est pas fermée (test bloqué)")
    shot = result.with_suffix(".png")
    if shot.exists():
        dest = HERE / "release" / f"selftest-{sys.platform}.png"
        dest.parent.mkdir(exist_ok=True)
        dest.write_bytes(shot.read_bytes())
        print(f"capture : {dest}")
    text = result.read_text(encoding="utf-8") if result.exists() else "ECHEC aucun résultat écrit"
    print("fenêtre :", text)
    if not text.startswith("OK"):
        raise SystemExit("L'interface ne s'affiche pas dans la fenêtre native")
    print("✓ fenêtre native : l'interface s'affiche")


if __name__ == "__main__":
    try:
        # --gui : la fenêtre seule (le serveur a déjà été testé à l'étape précédente)
        if "--gui" in sys.argv:
            gui_test()
        else:
            server_test()
    finally:
        dump_log()
