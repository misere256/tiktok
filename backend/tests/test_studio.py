"""Studio : styles, originalité, scènes, file de rendu, montage, outils Claude, sauvegarde. Aucun rendu 3D réel."""
import copy
import io
import json
import os
import shutil
import subprocess
import sys
import time
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from tests import base

from fastapi.testclient import TestClient  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from app.api import system  # noqa: E402
from app.db import engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import AiRun, Example, Job, Render, Scene  # noqa: E402
from app.services import ai_api, ai_tools, blender, connect, examples, media, montage, originality, renders, scene_eval, scene_spec, settings, skills, styles  # noqa: E402
from app.services.scene_templates import TEMPLATES  # noqa: E402

HERE = Path(__file__).resolve().parent


def ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


class Case(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(app, base_url="http://127.0.0.1")
        cls.http = cls.ctx.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    def ok(self, method, path, **kw):
        r = self.http.request(method, "/api" + path, **kw)
        self.assertEqual(r.status_code, 200, f"{method} {path} : {r.text[:500]}")
        return r.json()

    def wait(self, path, busy=("pending", "processing"), seconds=240):
        end = time.time() + seconds
        while time.time() < end:
            row = self.ok("GET", path)
            if row["status"] not in busy:
                return row
            time.sleep(0.1)
        self.fail(f"{path} toujours en cours : {row}")

    def upload(self, path: Path, name=None):
        return self.ok("PUT", f"/assets?name={name or path.name}", content=path.read_bytes())


class Originality(unittest.TestCase):
    SRC = [originality.Source("ex", "Tu crois que le rap c'est facile, mais personne t'a dit la vérité sur les studios de Paris.")]

    def test_copy_is_caught(self):
        for text in ("Bon. Tu crois que le rap, c'est FACILE ! mais personne t'a dit autre chose", "Tu crois que le rap c'est simple mais personne t'a dit la vérité sur les studios de Lyon"):
            r = originality.check(text, self.SRC)
            self.assertFalse(r["ok"], text)
            self.assertTrue(r["matches"][0]["excerpt"])

    def test_same_style_passes(self):
        self.assertTrue(originality.check("Tu penses connaître ce morceau ? Écoute la deuxième mesure : tout le monde rate ce détail.", self.SRC)["ok"])
        self.assertTrue(originality.check("", self.SRC)["ok"])

    def test_fast_on_long_history(self):
        words = [f"mot{i % 700}" for i in range(400)]
        sources = [originality.Source(str(k), " ".join(words[k:] + words[:k])[::-1]) for k in range(500)]
        t = time.time()
        originality.check(" ".join(words), sources)
        self.assertLess(time.time() - t, 4)


class SceneSpec(unittest.TestCase):
    def test_templates(self):
        for name, t in TEMPLATES.items():
            stored, resolved = scene_spec.validate(copy.deepcopy(t["spec"]))
            self.assertEqual(scene_spec.warnings(resolved), [], name)
            self.assertNotIn("$", json.dumps(resolved["objects"]), name)
            self.assertEqual(scene_spec.validate(stored)[1], resolved, name)  # relire ce qu'on a enregistré donne la même scène
            self.assertLessEqual(len(t["spec"]["params"]), 8)

    def test_templates_loop(self):
        """Un modèle annoncé en boucle finit exactement là où il commence (aux symétries de rotation près)."""
        sym = {("anneaux", "anneaux"): 360, ("disque", "repères"): 180, ("gemmes", "pierres"): 72, ("gemmes", "centre"): 72}
        for name in ("anneaux", "disque", "gemmes"):
            _, r = scene_spec.validate(TEMPLATES[name]["spec"])
            for o in r["objects"]:
                for (p0, r0, s0), (p1, r1, s1) in zip(scene_eval.copies(o, 0), scene_eval.copies(o, r["duration"])):
                    for a, b in zip(p0 + s0, p1 + s1):
                        self.assertAlmostEqual(a, b, places=6, msg=f"{name}/{o['name']}")
                    for a, b in zip(r0, r1):
                        turn = abs(b - a) % sym.get((name, o["name"]), 360)
                        self.assertAlmostEqual(min(turn, sym.get((name, o["name"]), 360) - turn), 0, places=6, msg=f"{name}/{o['name']}")

    def test_errors_are_precise(self):
        good = TEMPLATES["titre"]["spec"]
        cases = [({"objects": []}, "objects"), ({**good, "bloum": 1}, "bloum"), ({"objects": [{"type": "text"}]}, "text"), ({"objects": [{"type": "cube", "position": [0, 0]}]}, "position"),
                 ({"objects": [{"type": "cube", "material": {"color": "$x"}}]}, "$x"), ({"objects": [{"type": "cube", "spin": [0, 0, 1], "repeat": {"count": 400}} for _ in range(5)], "duration": 60}, "animés"),
                 ({"objects": [{"type": "cube", "position": [0, 0, float("nan")]}]}, "finite")]
        for raw, word in cases:
            with self.assertRaises(scene_spec.SceneError) as e:
                scene_spec.validate(raw)
            self.assertIn(word, str(e.exception))

    def test_params(self):
        _, r = scene_spec.validate(TEMPLATES["classement"]["spec"], {"rang": 7})
        self.assertEqual(r["objects"][0]["text"], "#7")
        with self.assertRaises(scene_spec.SceneError):
            scene_spec.validate(TEMPLATES["titre"]["spec"], {"accent": "rouge"})

    def test_evaluator_matches_browser(self):
        """Les valeurs attendues sont aussi vérifiées côté navigateur (frontend/tests/evaluate.test.ts)."""
        cases = json.loads((HERE / "scene_cases.json").read_text(encoding="utf-8"))
        spec = scene_spec.validate({"duration": 5, "objects": cases["objects"]})[1]
        cams = [scene_spec.validate({"objects": [{"type": "cube"}], "camera": c})[1]["camera"] for c in cases["cameras"]]
        got = {"objects": [[scene_eval.copies(o, t) for t in cases["times"]] for o in spec["objects"]], "cameras": [[scene_eval.camera_at(c, t) for t in cases["times"]] for c in cams],
               "resolved": {"objects": spec["objects"], "cameras": cams}}
        path = HERE / "scene_expected.json"
        rounded = json.loads(json.dumps(got), parse_float=lambda x: round(float(x), 6))
        if os.environ.get("UPDATE_EXPECTED"):
            path.write_text(json.dumps(rounded), encoding="utf-8")
        expected = json.loads(path.read_text(encoding="utf-8"))

        def close(a, b, where=""):
            if isinstance(a, dict):
                self.assertEqual(a.keys(), b.keys(), where)
                [close(a[k], b[k], f"{where}.{k}") for k in a]
            elif isinstance(a, list):
                self.assertEqual(len(a), len(b), where)
                [close(x, y, f"{where}[{i}]") for i, (x, y) in enumerate(zip(a, b))]
            elif isinstance(a, (int, float)) and not isinstance(a, bool):
                self.assertAlmostEqual(a, b, places=4, msg=where)
            else:
                self.assertEqual(a, b, where)

        close(rounded, expected)


class Runner(unittest.TestCase):
    def test_runner_is_valid_python_without_app(self):
        """Blender embarque son propre Python : le script ne doit dépendre que de lui-même et de scene_eval."""
        import ast

        for f in ("blender_runner.py", "scene_eval.py"):
            tree = ast.parse((renders.HERE / f).read_text(encoding="utf-8"), feature_version=(3, 10))
            names = {(n.module or "").split(".")[0] if isinstance(n, ast.ImportFrom) else n.names[0].name.split(".")[0] for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))}
            self.assertLessEqual(names, {"json", "math", "os", "sys", "bmesh", "bpy", "mathutils", "scene_eval"})


class Studio(Case):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tmp = base.ROOT / "sources"
        cls.tmp.mkdir(exist_ok=True)
        # Deux plans bien distincts (coupe à 1 s), avec du son
        ff("-f", "lavfi", "-i", "color=red:s=360x640:r=30:d=1", "-f", "lavfi", "-i", "color=blue:s=360x640:r=30:d=1.5", "-f", "lavfi", "-i", "sine=440:d=2.5",
           "-filter_complex", "[0][1]concat=n=2:v=1[v]", "-map", "[v]", "-map", "2:a", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(cls.tmp / "Vidéo d'essai.mp4"))
        ff("-f", "lavfi", "-i", "sine=220:d=3", str(cls.tmp / "musique.mp3"))
        ff("-f", "lavfi", "-i", "color=green:s=800x600", "-frames:v", "1", str(cls.tmp / "photo.png"))
        fake = cls.tmp / ("blender.bat" if sys.platform == "win32" else "blender")
        if sys.platform == "win32":
            fake.write_text(f'@"{sys.executable}" "{HERE / "fake_blender.py"}" %*\n', encoding="mbcs")
        else:
            fake.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{HERE / "fake_blender.py"}" "$@"\n')
            fake.chmod(0o755)
        cls.blender = fake

    def scene(self, name="", duration=1.0, **spec):
        body = {"duration": duration, "width": 240, "height": 426, "bloom": 0.4, "objects": [{"type": "cube", "name": name}], **spec}
        return self.ok("POST", "/scenes", json={"name": f"Scène {name}", "spec": body})

    # ---------------------------------------------------------------- Styles

    def test_example_and_style(self):
        st = self.ok("POST", "/styles", json={"name": "Essai"})
        r = self.http.put(f"/api/styles/{st['id']}/examples/file?name=Vidéo d'essai.mp4", content=(self.tmp / "Vidéo d'essai.mp4").read_bytes())
        self.assertEqual(r.status_code, 200, r.text)
        for _ in range(1500):
            e = self.ok("GET", f"/styles/{st['id']}")["examples"][0]
            if e["status"] in ("ready", "error"):
                break
            time.sleep(0.1)
        self.assertEqual(e["status"], "ready", e["error"])
        self.assertEqual(e["analysis"]["shots"], 2, e["analysis"])
        self.assertAlmostEqual(e["analysis"]["cuts"][0], 1, delta=0.1)
        self.assertEqual(len(e["analysis"]["palette"]), 2)
        self.assertTrue(e["analysis"]["vertical"])
        self.assertEqual(self.http.get(e["sheet_url"]).content[:3], b"\xff\xd8\xff")
        self.assertFalse(list(Path(os.environ["DATA_DIR"], "tmp").glob("envoi-*")), "la vidéo d'exemple doit être effacée")
        # Une phrase de l'exemple ne peut entrer ni dans la fiche (outil), ni dans un texte (outil)
        self.ok("PATCH", f"/styles/examples/{e['id']}", json={"transcript": "Personne ne parle de ce détail caché dans le clip le plus connu de l'année"})
        copy_ = "Il dit : personne ne parle de ce détail caché dans le clip le plus connu"
        self.assertTrue(ai_tools.call("save_style", {"style_id": st["id"], "sheet": {"hook": copy_}})["isError"])
        self.assertTrue(ai_tools.call("save_text", {"title": "x", "body": copy_, "style_id": st["id"]})["isError"])
        good = ai_tools.call("save_style", {"style_id": st["id"], "sheet": {"hook": "Une affirmation qui contredit une idée reçue", "palette": ["#ff0000"], "structure": [{"name": "accroche", "seconds": 3}]}})
        self.assertFalse(good["isError"], good)
        got = ai_tools.call("get_example", {"example_id": e["id"]})
        self.assertEqual([c["type"] for c in got["content"]], ["text", "image"])
        self.assertIn("copied", self.ok("PATCH", f"/styles/{st['id']}", json={"sheet": {"hook": copy_}}))
        self.assertEqual(self.http.patch(f"/api/styles/{st['id']}", json={"sheet": {"palette": ["rouge"]}}).status_code, 422)
        self.ok("DELETE", f"/styles/{st['id']}")
        with Session(engine) as s:
            self.assertFalse(s.exec(select(Example).where(Example.style_id == st["id"])).all())

    def test_example_urls(self):
        for bad in ("http://127.0.0.1:8765/api/ai/status", "file:///etc/passwd", "https://tiktok.com.evil.example/x", "ftp://tiktok.com/x"):
            with self.assertRaises(examples.ExampleError):
                examples.check_url(bad)
        self.assertEqual(examples.check_url("www.tiktok.com/@a/video/1"), "https://www.tiktok.com/@a/video/1")

    def test_subtitles(self):
        vtt = "WEBVTT\n\n00:00.000 --> 00:01.000\n<c>Salut</c> &amp; bienvenue\n\n2\n00:01.000 --> 00:02.000\nSalut & bienvenue\nla suite\n"
        self.assertEqual(examples.parse_subtitles(vtt), "Salut & bienvenue\nla suite")
        self.assertEqual(examples.parse_subtitles('{"events":[{"segs":[{"utf8":"a "},{"utf8":"b"}]},{}]}'), "a b")

    # ---------------------------------------------------------------- Rendus

    def test_render_queue(self):
        settings.save(blender_path=str(self.blender))
        self.assertEqual(blender.locate()["version"], "4.5.1")
        x = self.scene("lent", 2)
        r = self.ok("POST", f"/scenes/{x['id']}/render", json={"quality": "final"})
        self.assertEqual(r["output"]["frames"], 60)
        # Même scène demandée deux fois : un seul rendu
        self.assertEqual(self.ok("POST", f"/scenes/{x['id']}/render", json={"quality": "final"})["id"], r["id"])
        with Session(engine) as s:
            folder = renders.frames_dir(s.get(Render, r["id"]))
        for _ in range(1500):
            if len(list(folder.glob("f_*.png"))) >= 5:
                break
            time.sleep(0.1)
        self.ok("POST", f"/renders/{r['id']}/stop")
        find = lambda: next(i for i in self.ok("GET", f"/scenes/{x['id']}")["renders"] if i["id"] == r["id"])
        for _ in range(1500):
            if find()["status"] == "cancelled":
                break
            time.sleep(0.1)
        self.assertEqual(find()["status"], "cancelled")
        kept = {p.name: p.stat().st_mtime_ns for p in sorted(folder.glob("f_*.png"))[:-1]}
        self.assertGreaterEqual(len(kept), 4)
        self.assertLess(len(kept), 59)
        # Reprise : les images déjà faites ne sont pas recalculées
        self.assertEqual(self.ok("POST", f"/scenes/{x['id']}/render", json={"quality": "final"})["id"], r["id"])
        time.sleep(0.6)
        for n, t in kept.items():
            self.assertEqual((folder / n).stat().st_mtime_ns, t)
        for _ in range(1500):
            if find()["status"] in ("ready", "error"):
                break
            time.sleep(0.1)
        done = find()
        self.assertEqual(done["status"], "ready", done["error"])
        info = media.probe(Path(os.environ["MEDIA_DIR"]) / done["file_path"])
        self.assertEqual((info["width"], info["height"], info["fps"]), (240, 426, 30))
        self.assertAlmostEqual(info["duration"], 2, delta=0.05)
        self.assertFalse(folder.exists())
        # Déjà rendu : réponse immédiate, aucun nouveau travail
        self.assertEqual(self.ok("POST", f"/scenes/{x['id']}/render", json={"quality": "final"})["status"], "ready")
        got = ai_tools.call("get_render", {"render_id": r["id"]})
        self.assertEqual(got["content"][-1]["type"], "image")
        self.ok("DELETE", f"/scenes/{x['id']}")
        self.assertIn(r["id"], [i["id"] for i in self.ok("GET", "/renders")])

    def test_render_error_is_shown(self):
        settings.save(blender_path=str(self.blender))
        x = self.scene("panne")
        r = self.ok("POST", f"/scenes/{x['id']}/render", json={})
        for _ in range(1500):
            r = self.ok("GET", f"/scenes/{x['id']}")["renders"][0]
            if r["status"] == "error":
                break
            time.sleep(0.1)
        self.assertIn("Mémoire insuffisante", r["error"])

    def test_without_blender(self):
        settings.save(blender_path=str(self.tmp / "absent"))
        x = self.scene("sans", 0.5)
        r = self.http.post(f"/api/scenes/{x['id']}/render", json={})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(self.http.put("/api/studio/blender", json={"path": sys.executable}).status_code, 422, "un autre programme ne doit pas être accepté")
        # Rendu rapide : les images viennent de la page
        w = self.ok("POST", f"/scenes/{x['id']}/render", json={"engine": "web"})
        self.assertEqual((w["status"], w["output"]["frames"], w["output"]["fps"]), ("recording", 8, 15))
        ff("-f", "lavfi", "-i", f"color=orange:s={w['output']['width']}x{w['output']['height']}", "-frames:v", "1", str(self.tmp / "i.jpg"))
        jpg = (self.tmp / "i.jpg").read_bytes()
        self.assertEqual(self.http.put(f"/api/renders/{w['id']}/frames/0", content=b"<html>").status_code, 409)
        self.assertEqual(self.http.put(f"/api/renders/{w['id']}/frames/99", content=jpg).status_code, 409)
        for i in range(8):
            if i == 7:
                self.assertEqual(self.http.post(f"/api/renders/{w['id']}/finish").status_code, 409)
            self.ok("PUT", f"/renders/{w['id']}/frames/{i}", content=jpg)
        self.ok("POST", f"/renders/{w['id']}/finish")
        for _ in range(1500):
            w = self.ok("GET", f"/scenes/{x['id']}")["renders"][0]
            if w["status"] in ("ready", "error"):
                break
            time.sleep(0.1)
        self.assertEqual(w["status"], "ready", w["error"])

    def test_restart_after_closing(self):
        x = self.scene("fermeture", 0.5)
        r = self.ok("POST", f"/scenes/{x['id']}/render", json={"engine": "web"})
        orphan = renders.FRAMES / "plus-personne"
        orphan.mkdir(parents=True)
        renders.startup()
        self.assertFalse(orphan.exists(), "les images d'un rendu disparu sont effacées")
        self.assertEqual(self.ok("GET", f"/scenes/{x['id']}")["renders"][0]["status"], "cancelled")
        # On peut le relancer
        again = self.ok("POST", f"/scenes/{x['id']}/render", json={"engine": "web"})
        self.assertEqual((again["id"], again["status"]), (r["id"], "recording"))

    # ---------------------------------------------------------------- Montage

    def test_montage(self):
        video, music, photo = (self.upload(self.tmp / n) for n in ("Vidéo d'essai.mp4", "musique.mp3", "photo.png"))
        self.assertEqual([a["kind"] for a in (video, music, photo)], ["video", "audio", "image"])
        m = self.ok("POST", "/montages", json={"title": "L'essai"})
        self.assertEqual(self.http.post(f"/api/montages/{m['id']}/render").status_code, 422, "un montage vide ne se rend pas")
        spec = {
            "segments": [
                {"source": "asset", "id": video["id"], "start": 0.5, "end": 1.5, "duration": 2.5, "effect": "flash", "fit": "blur", "volume": 0.8},  # 1 s répétée 2,5 fois
                {"source": "asset", "id": photo["id"], "duration": 0.5, "fit": "contain"},
                {"source": "asset", "id": video["id"], "speed": 2, "crop_x": 0},
            ],
            "music": {"asset_id": music["id"], "start": 2.5, "volume": 0.4}, "voice": {"asset_id": music["id"], "at": 0.5},
            "captions": {"cues": [{"start": 0, "end": 4, "text": "un *mot* {\\an1} l'été"}]},
        }
        got = self.ok("PATCH", f"/montages/{m['id']}", json={"spec": spec})
        self.assertEqual(got["problems"], [])
        self.assertAlmostEqual(got["duration"], 2.5 + 0.5 + 38 / 30, places=2)
        self.assertEqual([t["loops"] for t in got["timeline"]], [True, False, False])
        self.assertEqual(self.http.patch(f"/api/montages/{m['id']}", json={"review": "approved"}).status_code, 409)
        self.ok("POST", f"/montages/{m['id']}/render?quality=draft")
        done = self.wait(f"/montages/{m['id']}")
        self.assertEqual(done["status"], "ready", done["error"])
        self.assertTrue(done["up_to_date"])
        path = Path(os.environ["MEDIA_DIR"]) / done["file_path"]
        info = media.probe(path)
        self.assertEqual((info["width"], info["height"], info["has_audio"]), (540, 960, True))
        self.assertAlmostEqual(info["duration"], got["duration"], delta=0.06)
        px = lambda t, x, y: subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-vf", f"crop=2:2:{x}:{y},format=rgb24", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout[:3]
        self.assertGreater(min(px(0, 270, 200)), 200, "éclair blanc au début")
        red, blue = px(0.3, 270, 200), px(0.8, 270, 200)
        self.assertTrue(red[0] > 180 > blue[0] and blue[2] > 180, (red, blue))
        self.assertGreater(px(1.3, 270, 200)[0], 180, "la boucle repart du début")
        self.assertLess(max(px(2.8, 270, 40)), 30, "bande noire autour de la photo")
        self.assertGreater(px(2.8, 270, 480)[1], 90)
        # Changer un sous-titre ne recalcule aucun plan
        cached = {p.name: p.stat().st_ino for p in montage.CACHE.iterdir()}
        spec["captions"]["cues"][0]["text"] = "autre"
        self.assertFalse(self.ok("PATCH", f"/montages/{m['id']}", json={"spec": spec})["up_to_date"])
        self.ok("POST", f"/montages/{m['id']}/render?quality=draft")
        self.assertEqual(self.wait(f"/montages/{m['id']}")["status"], "ready")
        self.assertEqual({p.name: p.stat().st_ino for p in montage.CACHE.iterdir()}, cached)
        self.share_and_reveal(m["id"], Path(os.environ["MEDIA_DIR"]) / self.ok("GET", f"/montages/{m['id']}")["file_path"])
        # Version finale, puis validation
        spec["segments"] = spec["segments"][1:2]
        spec["music"] = spec["voice"] = None
        self.ok("PATCH", f"/montages/{m['id']}", json={"spec": spec})
        self.ok("POST", f"/montages/{m['id']}/render?quality=final")
        final = self.wait(f"/montages/{m['id']}")
        self.assertEqual((final["status"], final["quality"]), ("ready", "final"), final["error"])
        self.assertFalse(path.exists(), "l'ancien aperçu est remplacé")
        self.assertEqual(self.ok("PATCH", f"/montages/{m['id']}", json={"review": "approved"})["review"], "approved")
        self.assertTrue(ai_tools.call("save_montage", {"montage_id": m["id"], "title": "x", "spec": {}})["isError"], "Claude ne modifie pas un montage validé")
        self.assertEqual(self.http.delete(f"/api/assets/{photo['id']}").status_code, 409)
        self.assertEqual(ai_tools.call("get_montage", {"montage_id": m["id"]})["content"][-1]["type"], "image")
        self.ok("DELETE", f"/montages/{m['id']}")
        self.ok("DELETE", f"/assets/{photo['id']}")

    def share_and_reveal(self, montage_id, path):
        shared = self.ok("POST", "/share", json={"montage_id": montage_id, "host": "192.168.1.20"})
        self.assertIn(path.name, json.dumps(shared))
        self.assertEqual(self.http.post("/api/share", json={"montage_id": 9999, "host": "192.168.1.20"}).status_code, 404)
        with mock.patch.object(system, "DESKTOP", True), mock.patch.object(system, "open_folder") as opened:
            self.ok("POST", "/system/reveal", json={"montage_id": montage_id})
            self.assertEqual(opened.call_args.args[1].resolve(), path.resolve())
            self.assertEqual(self.http.post("/api/system/reveal", json={"montage_id": 9999}).status_code, 404)

    def test_caption_fonts_are_found(self):
        """Les trois polices sont bien celles demandées, pas une police de secours du système."""
        shots = set()
        for font in montage.FONT_NAMES:
            d = self.tmp / f"police-{font}"
            shutil.copytree(montage.FONTS, d / "polices", dirs_exist_ok=True)
            (d / "s.ass").write_text(montage.ass_file({"style": {**montage.CaptionStyle().model_dump(), "font": font}, "cues": [{"start": 0, "end": 1, "text": "Été 2026"}]}, 1), encoding="utf-8")
            r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "verbose", "-y", "-f", "lavfi", "-i", "color=black:s=540x960", "-ss", "0.5", "-frames:v", "1", "-vf", "subtitles=s.ass:fontsdir=polices,format=gray", "-f", "rawvideo", "o.raw"],
                               cwd=d, capture_output=True, text=True, encoding="utf-8", errors="replace")
            self.assertEqual(r.returncode, 0, r.stderr[-500:])
            picked = [x for x in r.stderr.splitlines() if "fontselect:" in x]
            self.assertTrue(picked and all(font.split("-")[0].lower() in x.split("->")[1].lower() for x in picked), picked)
            raw = (d / "o.raw").read_bytes()
            self.assertGreater(sum(1 for b in raw if b > 200), 500)
            shots.add(raw)
        self.assertEqual(len(shots), 3)

    def test_captions_split(self):
        cues = self.ok("POST", "/montages/captions", json={"text": "Personne n'en parle. Et pourtant tout le monde l'a vu", "start": 1, "end": 4, "words_per_cue": 3})
        self.assertEqual(cues[0]["text"], "Personne n'en parle.")
        self.assertEqual((cues[0]["start"], cues[-1]["end"]), (1, 4))
        self.assertTrue(all(a["end"] == b["start"] for a, b in zip(cues, cues[1:])))

    def test_bad_files(self):
        for name, data in (("x.svg", b"<svg/>"), ("x.exe", b"MZ"), ("x.mp4", b"rien"), ("x.glb", b"glTF" + b"\0" * 40), ("x.mp3", b"")):
            self.assertEqual(self.http.put(f"/api/assets?name={name}", content=data).status_code, 422, name)
        doc = json.dumps({"meshes": [{}], "buffers": [{"uri": "../../secret.bin"}]}).encode()
        doc += b" " * (-len(doc) % 4)
        glb = b"glTF" + (2).to_bytes(4, "little") + (20 + len(doc)).to_bytes(4, "little") + len(doc).to_bytes(4, "little") + b"JSON" + doc
        self.assertIn("autres fichiers", self.http.put("/api/assets?name=a.glb", content=glb).json()["detail"])

    # ---------------------------------------------------------------- Sauvegarde

    def test_pack(self):
        st = self.ok("POST", "/styles", json={"name": "Export"})
        self.ok("PATCH", f"/styles/{st['id']}", json={"sheet": {"hook": "Question directe"}})
        self.ok("POST", "/texts", json={"title": "T", "body": "Mon texte exporté", "style_id": st["id"]})
        self.scene("export")
        pack = self.http.post("/api/studio/export").content
        before = len(self.ok("GET", "/styles"))
        counts = self.ok("PUT", "/studio/import", content=pack)
        self.assertEqual(len(self.ok("GET", "/styles")), before + counts["styles"])
        twin = max((t for t in self.ok("GET", "/texts") if t["title"] == "T"), key=lambda t: t["id"])
        self.assertNotEqual(twin["style_id"], st["id"])
        self.assertEqual(self.ok("GET", f"/styles/{twin['style_id']}")["sheet"]["hook"], "Question directe")
        for bad in (b"nope", self._zip({"studio.json": "{}"}), self._zip({"studio.json": json.dumps({"format": "clipdeck-studio", "version": 1, "styles": [{"id": 1}], "examples": [], "texts": [], "scenes": [], "models": []})})):
            self.assertEqual(self.http.put("/api/studio/import", content=bad).status_code, 422)
        self.assertEqual(len(self.ok("GET", "/styles")), before + counts["styles"])

    @staticmethod
    def _zip(files):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for k, v in files.items():
                z.writestr(k, v)
        return buf.getvalue()

    # ---------------------------------------------------------------- Claude

    def test_tools_catalog(self):
        self.assertEqual(self.http.get("/api/ai/tools").status_code, 401)
        self.assertEqual(self.http.get("/api/ai/tools", headers={"X-Clipdeck-Token": "faux"}).status_code, 401)
        tools = self.ok("GET", "/ai/tools", headers={"X-Clipdeck-Token": connect.token()})["tools"]
        for t in tools:
            self.assertRegex(t["name"], r"^[a-z_]{3,60}$")
            self.assertEqual(t["inputSchema"]["type"], "object")
            self.assertGreater(len(t["description"]), 10)
            self.assertNotRegex(t["name"], "delete|remove|publish")
        # Une méthode ne cite que des outils et des champs qui existent
        names = {t["name"] for t in tools}
        for topic in skills.TOPICS:
            meta = skills.meta(topic)
            self.assertLessEqual(len(meta["name"]), 64)
            self.assertLessEqual(len(meta["description"]), 1024)
            import re

            cited = set(re.findall(r"`((?:get|list|save|start|import|create|search|make)_[a-z_]+)`", skills.body(topic)))
            self.assertLessEqual(cited, names, topic)
            for block in re.findall(r"```json\n(.*?)```", skills.body(topic), re.S):
                data = json.loads(block)
                montage.validate(data) if topic == "montage" else scene_spec.validate(data)
        for task in ai_api.TASKS.values():
            self.assertLessEqual(set(task["tools"]), names)
        z = zipfile.ZipFile(io.BytesIO(skills.archive("3d")))
        self.assertEqual(z.namelist(), ["clipdeck-3d/SKILL.md"])

    def test_scene_tools(self):
        settings.save(blender_path=str(self.blender))
        t = json.loads(ai_tools.call("get_scene", {"scene_id": "template:tunnel"})["content"][0]["text"])
        saved = json.loads(ai_tools.call("save_scene", {"name": "Mon tunnel", "spec": t["spec"]})["content"][0]["text"])
        self.assertTrue(saved["saved"])
        self.assertIn("objects", ai_tools.call("save_scene", {"name": "x", "spec": {"objects": []}})["content"][0]["text"])
        self.assertTrue(ai_tools.call("start_render", {"scene_id": saved["id"], "quality": "final"})["isError"], "le rendu final reste à l'utilisateur")
        self.assertTrue(ai_tools.call("save_scene", {"name": "x", "spec": {"objects": [{"type": "model", "asset_id": 999}]}})["isError"])

    @unittest.skipUnless(shutil.which("node") or shutil.which("deno"), "node ou deno nécessaire")
    def test_extension(self):
        """Vraie extension, vrai serveur : le dialogue complet d'une application Claude."""
        import threading

        import uvicorn

        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=18797, log_level="error", lifespan="off"))
        threading.Thread(target=server.run, daemon=True).start()
        while not server.started:
            time.sleep(0.05)
        try:
            z = zipfile.ZipFile(io.BytesIO(connect.bundle("http://127.0.0.1:18797")))
            folder = base.ROOT / "extension"
            z.extractall(folder)
            manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
            entry = folder / manifest["server"]["entry_point"]
            cjs = entry.with_suffix(".cjs")  # deno lit les .js comme des modules
            shutil.copy(entry, cjs)
            cmd = [shutil.which("node"), str(entry)] if shutil.which("node") else [shutil.which("deno"), "run", "--no-prompt", "--allow-read", "--allow-net", "--allow-env", str(cjs)]

            def talk(*messages):
                raw = "".join(json.dumps(m) + "\n" for m in messages)
                r = subprocess.run(cmd, input=raw, capture_output=True, text=True, encoding="utf-8", timeout=60)
                self.assertEqual(r.returncode, 0, r.stderr[-800:])
                return {m["id"]: m for m in map(json.loads, r.stdout.splitlines())}

            out = talk({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}, {"jsonrpc": "2.0", "method": "notifications/initialized"},
                       {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "create_project", "arguments": {"title": "Depuis Claude é"}}},
                       {"jsonrpc": "2.0", "id": 3, "method": "prompts/list"}, {"jsonrpc": "2.0", "id": 4, "method": "rien"}, {"jsonrpc": "2.0", "id": 5, "method": "constructor"})
            self.assertEqual(out[0]["result"]["protocolVersion"], "2025-06-18")
            self.assertEqual(len(out[1]["result"]["tools"]), len(ai_tools.TOOLS))
            self.assertFalse(out[2]["result"]["isError"], out[2])
            self.assertIn("Depuis Claude é", [p["title"] for p in self.ok("GET", "/projects")])
            self.assertEqual(len(out[3]["result"]["prompts"]), 4)
            self.assertEqual((out[4]["error"]["code"], out[5]["error"]["code"]), (-32601, -32601))
            self.assertEqual(len(out), 6, "une notification ne reçoit pas de réponse")
            prompt = talk({"jsonrpc": "2.0", "id": 1, "method": "prompts/get", "params": {"name": out[3]["result"]["prompts"][0]["name"]}})
            self.assertIn("save_style", prompt[1]["result"]["messages"][0]["content"]["text"])
            # App fermée : la liste reste là, l'appel explique quoi faire
            connect.publish("http://127.0.0.1:9")
            out = talk({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "list_styles"}})
            self.assertEqual(len(out[1]["result"]["tools"]), len(ai_tools.TOOLS))
            self.assertIn("ouvrir", out[2]["result"]["content"][0]["text"])
        finally:
            server.should_exit = True

    def test_api_mode(self):
        """Boucle d'outils avec un faux service : ordre des messages, coût, plafond, refus. Aucun appel réel."""
        N = types.SimpleNamespace
        usage = lambda **k: N(**{"input_tokens": 1000, "output_tokens": 500, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0, "iterations": None, **k})
        thinking = N(type="thinking", thinking="", signature="s")
        script, seen = [], []

        class Fake:
            def __init__(self):
                self.beta = N(messages=N(create=self.create))

            def create(self, **kw):
                seen.append({**kw, "messages": list(kw["messages"])})
                return script.pop(0)

        real, ai_api._client = ai_api._client, lambda key: Fake()
        try:
            self.assertEqual(self.http.post("/api/ai/runs", json={"task": "texts"}).status_code, 422, "sans clé")
            ai_api.configure(key="sk-ant-secret-1234", cap=5)
            state = self.ok("GET", "/ai/status")
            self.assertEqual((state["has_key"], state["key_hint"]), (True, "…1234"))
            self.assertNotIn("secret", json.dumps(state))
            script += [N(content=[thinking, N(type="tool_use", id="t1", name="save_text", input={"title": "Né de l'IA", "body": "Une idée neuve pour ce test précis"}), N(type="tool_use", id="t2", name="save_scene", input={})],
                         stop_reason="tool_use", usage=usage(), model="claude-opus-5-6"),
                       N(content=[thinking, N(type="text", text="C'est fait.")], stop_reason="end_turn", model="claude-opus-5-6",
                         usage=usage(iterations=[N(type="message", model="claude-opus-5-6", input_tokens=1000, output_tokens=0), N(type="fallback_message", model="claude-opus-4-8", input_tokens=1000, output_tokens=1000)]))]
            run = self.wait(f"/ai/runs/{self.ok('POST', '/ai/runs', json={'task': 'texts', 'brief': 'un test'})['id']}", ("pending", "running"))
            self.assertEqual((run["status"], run["answer"]), ("done", "C'est fait."), run["error"])
            self.assertEqual([c["kind"] for c in run["created_items"]], ["text"])
            self.assertAlmostEqual(run["cost"], (1000 * 4 + 500 * 20 + 1000 * 4 + 1000 * 5 + 1000 * 25) / 1e6)
            first, second = seen
            self.assertNotIn("tool_choice", first)
            self.assertNotIn("thinking", first)
            self.assertEqual(first["fallbacks"], "default")
            self.assertEqual({t["name"] for t in first["tools"]}, set(ai_api.TASKS["texts"]["tools"]))
            self.assertIs(second["messages"][1]["content"][0], thinking, "la réflexion est renvoyée telle quelle")
            self.assertEqual([(c["tool_use_id"], c["is_error"]) for c in second["messages"][2]["content"]], [("t1", False), ("t2", True)])
            script.append(N(content=[], stop_reason="refusal", usage=usage(), model="claude-opus-5-6"))
            run = self.wait(f"/ai/runs/{self.ok('POST', '/ai/runs', json={'task': 'scene'})['id']}", ("pending", "running"))
            self.assertIn("refusé", run["error"])
            ai_api.configure(cap=0.2)  # inférieur au coût maximal d'un seul appel
            calls = len(seen)
            run = self.wait(f"/ai/runs/{self.ok('POST', '/ai/runs', json={'task': 'scene'})['id']}", ("pending", "running"))
            self.assertIn("plafond", run["error"])
            self.assertEqual(len(seen), calls, "aucun appel ne doit partir au-delà du plafond")
            self.assertFalse(self.ok("DELETE", "/ai/key")["has_key"])
            self.assertEqual(self.http.put("/api/ai/config", json={"key": "abc"}).status_code, 422)
            if sys.platform != "win32":
                self.assertEqual(settings.PATH.stat().st_mode & 0o077, 0)
        finally:
            ai_api._client = real

    def test_sdk_accepts_our_request(self):
        """Les paramètres envoyés existent bien dans le SDK officiel installé."""
        import inspect

        import anthropic

        known = inspect.signature(anthropic.Anthropic(api_key="x").beta.messages.create).parameters
        for name in ("model", "max_tokens", "system", "tools", "messages", "output_config", "cache_control", "betas", "fallbacks"):
            self.assertIn(name, known)

    def test_cancel_queued_job(self):
        self.assertEqual(self.http.post("/api/jobs/999999/cancel").status_code, 409)
        with Session(engine) as s:
            self.assertFalse(s.exec(select(Job).where(Job.status == "running")).all())


if __name__ == "__main__":
    unittest.main()
