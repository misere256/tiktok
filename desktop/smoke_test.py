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


def export_test() -> None:
    """Vraie extraction de bout en bout : YouTube → découpe → fichier vidéo lisible, dans les deux formats"""
    def run_job(aspect: str) -> dict:
        clip = api("POST", "/api/clips", {"provider": "youtube", "source_id": "jNQXAC9IVRw", "source_url": "https://www.youtube.com/watch?v=jNQXAC9IVRw", "source_title": "Test", "start": 3, "end": 7, "aspect": aspect})
        for _ in range(180):
            clip = next(c for c in api("GET", "/api/clips") if c["id"] == clip["id"])
            if clip["status"] in ("ready", "error"):
                break
            time.sleep(1)
        return clip

    for aspect in ("original", "9:16"):
        clip = run_job(aspect)
        if clip["status"] == "ready":
            ctype, body = fetch(clip["file_url"])
            assert ctype == "video/mp4" and body[4:8] == b"ftyp" and len(body) > 50_000, f"vidéo invalide ({ctype}, {len(body)} o)"
            print(f"✓ extraction {aspect} : {len(body) // 1024} Ko")
        elif re.search(r"not a bot|Sign in|HTTP Error (403|429)", clip["error"] or ""):
            # YouTube bloque souvent les serveurs de GitHub : ce n'est pas un défaut de l'app
            print(f"::warning::Extraction non vérifiée, YouTube refuse cette machine : {clip['error'][:200]}")
            return
        else:
            raise SystemExit(f"L'extraction ne marche pas ({clip['status']}) : {clip['error']}")


def studio_test() -> None:
    """Studio : fichiers embarqués (polices, skills, extension, scripts Blender) et vrai montage sous-titré. Aucun rendu 3D."""
    def raw(method: str, path: str, data: bytes = b"") -> bytes:
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", method=method, data=data, headers={"Content-Type": "application/octet-stream"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read()

    root = exe.parent.parent if sys.platform == "darwin" else exe.parent
    for name in ("blender_runner.py", "scene_eval.py", "mcp_server.js"):
        assert next(root.rglob(name), None), f"{name} manque dans l'app"
    assert len(fetch("/api/scenes/fonts/Anton")[1]) > 10_000, "police absente"
    status = api("GET", "/api/ai/status")
    assert len(status["skills"]) == 4 and status["tools"] > 10 and not status["has_key"]
    assert "ok" in api("GET", "/api/studio/blender")
    conn = json.loads((tmp / "data" / "connection.json").read_text(encoding="utf-8"))
    assert conn["url"] == f"http://127.0.0.1:{PORT}", f"l'extension Claude viserait {conn['url']}"
    req = urllib.request.Request(conn["url"] + "/api/ai/tools", headers={"X-Clipdeck-Token": conn["token"]})
    with urllib.request.urlopen(req, timeout=30) as r:
        assert len(json.loads(r.read())["tools"]) == status["tools"]
    templates = api("GET", "/api/scenes/templates")
    scene = api("POST", "/api/scenes", {"name": "Essai", "template": templates[0]["id"]})
    assert scene["warnings"] == []

    ffmpeg = next(p for p in root.rglob("ffmpeg*") if p.is_file() and p.name in ("ffmpeg", "ffmpeg.exe"))
    sample = tmp / "plan.mp4"
    subprocess.run([str(ffmpeg), "-v", "error", "-y", "-f", "lavfi", "-i", "color=red:s=360x640:r=30:d=1", "-f", "lavfi", "-i", "sine=d=1", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(sample)], check=True, timeout=60)
    asset = json.loads(raw("PUT", "/api/assets?name=plan.mp4", sample.read_bytes()))
    m = api("POST", "/api/montages", {"title": "Essai"})
    seg = {"source": "asset", "id": asset["id"], "duration": 2, "fit": "blur", "effect": "flash"}
    api("PATCH", f"/api/montages/{m['id']}", {"spec": {"segments": [seg], "voice": {"asset_id": asset["id"]}, "music": {"asset_id": asset["id"]},
                                                       "captions": {"cues": [{"start": 0, "end": 2, "text": "Été *2026*"}]}}})
    api("POST", f"/api/montages/{m['id']}/render?quality=draft")
    for _ in range(120):
        m = api("GET", f"/api/montages/{m['id']}")
        if m["status"] in ("ready", "error"):
            break
        time.sleep(1)
    assert m["status"] == "ready", f"montage impossible : {m['error']}"
    assert len(fetch(m["file_url"])[1]) > 5_000
    print("✓ studio : fichiers embarqués, outils Claude, montage avec sous-titres")


def tools_test() -> None:
    """Les outils embarqués démarrent, lisent du HTTPS et savent produire du H.264/AAC"""
    root = exe.parent.parent if sys.platform == "darwin" else exe.parent
    ext = ".exe" if sys.platform == "win32" else ""
    tools = {t: next(p for p in root.rglob(t + ext) if p.is_file()) for t in ("ffmpeg", "ffprobe", "deno")}
    for t, p in tools.items():
        r = subprocess.run([str(p), "--version" if t == "deno" else "-version"], capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, f"{t} ne démarre pas : {r.stderr[:400]}"
        print(f"✓ {r.stdout.splitlines()[0][:70]}")
    # Mêmes certificats que dans l'app (voir configure_environment)
    tool_env = {**os.environ, "SSL_CERT_FILE": str(next(root.rglob("certifi/cacert.pem")))}
    out = tmp / "essai.mp4"
    r = subprocess.run([str(tools["ffmpeg"]), "-v", "error", "-y", "-loop", "1", "-t", "1", "-i", "https://i.ytimg.com/vi/jNQXAC9IVRw/hqdefault.jpg",
                        "-f", "lavfi", "-t", "1", "-i", "sine", "-vf", "scale=1080:1920:flags=lanczos,format=yuv420p",
                        "-c:v", "libx264", "-c:a", "aac", str(out)], capture_output=True, text=True, timeout=120, env=tool_env)
    assert r.returncode == 0 and out.stat().st_size > 1000, f"ffmpeg ne sait pas découper : {r.stderr[:600]}"
    print("✓ ffmpeg : lecture HTTPS et encodage H.264/AAC")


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
        tools_test()
        studio_test()
        export_test()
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
