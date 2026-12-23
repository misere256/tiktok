"""Savoir-faire donnés à Claude. Les mêmes textes servent dans les trois cas : fichier à ajouter dans Claude,
outil `get_guide` de l'extension, et consignes envoyées avec la clé API."""
import io
import re
import zipfile
from pathlib import Path

FOLDER = Path(__file__).resolve().parent.parent / "assets" / "skills"
TOPICS = {"style": "clipdeck-style", "texts": "clipdeck-textes", "3d": "clipdeck-3d", "montage": "clipdeck-montage"}
LABELS = {"style": "Analyser un style", "texts": "Écrire des textes", "3d": "Créer en 3D", "montage": "Monter une vidéo"}


def read(topic: str) -> str:
    return (FOLDER / TOPICS[topic] / "SKILL.md").read_text(encoding="utf-8")


def body(topic: str) -> str:
    """Texte sans l'en-tête réservé au format skill."""
    return re.sub(r"\A---\n.*?\n---\n+", "", read(topic).replace("\r\n", "\n"), flags=re.S)


def meta(topic: str) -> dict:
    head = read(topic).replace("\r\n", "\n").split("---\n")[1]
    fields = dict(line.split(": ", 1) for line in head.strip().split("\n"))
    return {"topic": topic, "name": fields["name"], "description": fields["description"], "label": LABELS[topic]}


def archive(topic: str) -> bytes:
    """Zip à importer dans Claude : le dossier du skill à la racine."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{TOPICS[topic]}/SKILL.md", read(topic).replace("\r\n", "\n"))
    return buf.getvalue()
