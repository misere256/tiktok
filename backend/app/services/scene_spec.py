"""Format d'une scène 3D : uniquement des données, validées ici avant d'être enregistrées ou rendues.

Claude (ou l'utilisateur) décrit la scène ; aucun code fourni de l'extérieur n'est jamais exécuté.
Une valeur « $nom » désigne un réglage de `params`, ce qui fait d'une scène un modèle réutilisable.
"""
import hashlib
import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from .scene_eval import copies

VERSION = 1
MAX_SECONDS = 60
MAX_INSTANCES = 3000
MAX_KEYS = 200_000  # objets animés × images
HEX = r"^#[0-9a-fA-F]{6}$"

Vec3 = tuple[float, float, float]
Ease = Literal["linear", "smooth", "in", "out", "back", "hold"]
Color = Field(pattern=HEX)


class SceneError(ValueError):
    """Scène invalide, message lisible par l'utilisateur et par Claude."""


class _Base(BaseModel):
    # Un champ inconnu est refusé : une faute de frappe ne passe pas inaperçue
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Key(_Base):
    t: float = Field(ge=0, le=MAX_SECONDS)
    ease: Ease = Field("smooth", description="façon d'arriver sur cette clé")
    position: Vec3 | None = None
    rotation: Vec3 | None = None
    scale: float | Vec3 | None = None


class Bob(_Base):
    axis: Literal["x", "y", "z"] = "z"
    amplitude: float = Field(0.1, ge=0, le=20)
    period: float = Field(2, ge=0.05, le=60)
    phase: float = 0


class Repeat(_Base):
    mode: Literal["line", "circle"] = "line"
    count: int = Field(2, ge=1, le=400)
    offset: Vec3 = Field((1, 0, 0), description="mode line : décalage entre deux copies")
    radius: float = Field(3, ge=0, le=200, description="mode circle")
    rotation: Vec3 = (0, 0, 0)
    scale: float = Field(1, gt=0, le=2, description="facteur d'une copie à la suivante")
    delay: float = Field(0, ge=0, le=10, description="retard d'animation entre deux copies, en secondes")


class Material(_Base):
    color: str = Field("#cccccc", pattern=HEX)
    metal: float = Field(0, ge=0, le=1)
    rough: float = Field(0.5, ge=0, le=1)
    glow: float = Field(0, ge=0, le=50, description="lumière émise")
    glow_color: str | None = Field(None, pattern=HEX)
    glass: float = Field(0, ge=0, le=1)
    opacity: float = Field(1, ge=0, le=1)


class Object(_Base):
    type: Literal["cube", "sphere", "cylinder", "cone", "torus", "plane", "gem", "text", "model"]
    name: str = Field("", max_length=60)
    position: Vec3 = (0, 0, 0)
    rotation: Vec3 = (0, 0, 0)
    scale: float | Vec3 = 1
    material: Material = Field(default_factory=Material)
    bevel: float = Field(0, ge=0, le=0.5, description="arêtes arrondies (cube, text)")
    thickness: float = Field(0.25, gt=0, le=1, description="torus : épaisseur du tube")
    text: str | None = Field(None, max_length=80)
    font: Literal["Anton", "BebasNeue", "Montserrat-ExtraBold"] = "Anton"
    depth: float = Field(0.2, ge=0, le=5, description="text : épaisseur")
    asset_id: int | None = Field(None, description="model : id d'un fichier .glb importé")
    keys: list[Key] = Field(default_factory=list, max_length=60)
    spin: Vec3 | None = Field(None, description="rotation continue, degrés par seconde")
    bob: Bob | None = None
    repeat: Repeat | None = None

    @model_validator(mode="after")
    def _check(self):
        if self.type == "text" and not (self.text or "").strip():
            raise ValueError("un objet « text » a besoin du champ text")
        if self.type == "model" and self.asset_id is None:
            raise ValueError("un objet « model » a besoin de asset_id")
        self.keys = sorted(self.keys, key=lambda k: k.t)
        return self


class Light(_Base):
    type: Literal["sun", "point", "area"] = "area"
    position: Vec3 = (3, -3, 5)
    target: Vec3 = (0, 0, 0)
    color: str = Field("#ffffff", pattern=HEX)
    power: float = Field(5, ge=0, le=100, description="0 = éteinte, 5 = normale, 20 = très forte")
    size: float = Field(2, gt=0, le=50, description="area : grande = ombres douces")


class CameraKey(_Base):
    t: float = Field(ge=0, le=MAX_SECONDS)
    ease: Ease = "smooth"
    position: Vec3 | None = None
    target: Vec3 | None = None
    fov: float | None = Field(None, ge=5, le=120)


class Camera(_Base):
    position: Vec3 = (0, -10, 2)
    target: Vec3 = (0, 0, 0)
    fov: float = Field(40, ge=5, le=120, description="angle vertical en degrés")
    keys: list[CameraKey] = Field(default_factory=list, max_length=60)
    orbit: float = Field(0, ge=-360, le=360, description="tourne autour de la cible, degrés par seconde")
    shake: float = Field(0, ge=0, le=5)

    @model_validator(mode="after")
    def _sort(self):
        self.keys = sorted(self.keys, key=lambda k: k.t)
        return self


class Background(_Base):
    color: str = Field("#0c0c0e", pattern=HEX)
    ambient: float = Field(0.4, ge=0, le=5, description="lumière d'ambiance")


class Param(_Base):
    type: Literal["color", "number", "text", "choice"]
    label: str = Field("", max_length=60)
    value: str | float
    min: float | None = None
    max: float | None = None
    step: float | None = Field(None, gt=0)
    options: list[str] = Field(default_factory=list, max_length=20)


class SceneSpec(_Base):
    version: Literal[1] = VERSION
    duration: float = Field(4, ge=0.5, le=MAX_SECONDS)
    fps: Literal[24, 25, 30, 60] = 30
    width: int = Field(1080, ge=240, le=2160, multiple_of=2)
    height: int = Field(1920, ge=240, le=3840, multiple_of=2)
    look: Literal["vivid", "film"] = Field("vivid", description="vivid = couleurs fidèles, film = contraste doux")
    bloom: float = Field(0, ge=0, le=1, description="halo autour des zones claires, ajouté à l'encodage")
    background: Background = Field(default_factory=Background)
    camera: Camera = Field(default_factory=Camera)
    lights: list[Light] = Field(default_factory=lambda: [Light()], max_length=12)
    objects: list[Object] = Field(min_length=1, max_length=120)

    @model_validator(mode="after")
    def _budget(self):
        total = sum(o.repeat.count if o.repeat else 1 for o in self.objects)
        if total > MAX_INSTANCES:
            raise ValueError(f"scène trop lourde : {total} objets (maximum {MAX_INSTANCES})")
        moving = sum(o.repeat.count if o.repeat else 1 for o in self.objects if o.keys or o.spin or o.bob)
        if moving * self.duration * self.fps > MAX_KEYS:
            raise ValueError("trop d'objets animés pour cette durée : réduis repeat.count ou duration")
        return self


_REF = re.compile(r"^\$([A-Za-z_][\w-]*)$")
_INLINE = re.compile(r"\$\{([A-Za-z_][\w-]*)\}")


def substitute(node: Any, values: dict[str, Any]) -> Any:
    """Remplace « $nom » par la valeur du réglage, et « ${nom} » à l'intérieur d'un texte."""
    if isinstance(node, dict):
        return {k: substitute(v, values) for k, v in node.items()}
    if isinstance(node, list):
        return [substitute(v, values) for v in node]
    if isinstance(node, str):
        m = _REF.match(node)
        if m:
            if m[1] not in values:
                raise SceneError(f"réglage inconnu : {node}")
            return values[m[1]]

        def inline(m: re.Match) -> str:
            if m[1] not in values:
                raise SceneError(f"réglage inconnu : {m[0]}")
            v = values[m[1]]
            return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)

        return _INLINE.sub(inline, node)
    return node


def _params(raw: Any) -> dict[str, Param]:
    if not isinstance(raw, dict) or len(raw) > 40:
        raise SceneError("params doit être un objet (40 réglages au maximum)")
    out = {}
    for name, p in raw.items():
        if not re.fullmatch(r"[A-Za-z_][\w-]{0,40}", str(name)):
            raise SceneError(f"nom de réglage invalide : {name}")
        param = Param.model_validate(p)
        if param.type == "number":
            if not isinstance(param.value, (int, float)):
                raise SceneError(f"params.{name} : la valeur doit être un nombre")
        elif not isinstance(param.value, str):
            raise SceneError(f"params.{name} : la valeur doit être un texte")
        if param.type == "color" and not re.match(HEX, str(param.value)):
            raise SceneError(f"params.{name} : couleur attendue au format #rrggbb")
        if param.type == "choice" and param.value not in param.options:
            raise SceneError(f"params.{name} : la valeur doit faire partie des options")
        out[name] = param
    return out


def _readable(exc: ValidationError) -> str:
    lines = []
    for e in exc.errors()[:8]:
        where = ".".join(str(x) for x in e["loc"])
        lines.append(f"{where or 'scène'} : {e['msg']}")
    return " ; ".join(lines)


def validate(raw: dict[str, Any], overrides: dict[str, Any] | None = None) -> tuple[dict, dict]:
    """(scène à enregistrer, scène résolue prête à rendre). Lève SceneError avec un message précis."""
    if not isinstance(raw, dict):
        raise SceneError("la scène doit être un objet JSON")
    if len(json.dumps(raw)) > 400_000:
        raise SceneError("scène trop volumineuse")
    try:
        params = _params(raw.get("params") or {})
        for name, value in (overrides or {}).items():
            if name not in params:
                raise SceneError(f"réglage inconnu : {name}")
            params[name] = params[name].model_copy(update={"value": value})
        params = _params({k: {**p.model_dump(exclude={"value"}), "value": p.value} for k, p in params.items()})
        values = {k: p.value for k, p in params.items()}
        body = substitute({k: v for k, v in raw.items() if k != "params"}, values)
        resolved = SceneSpec.model_validate(body).model_dump(mode="json")
    except ValidationError as exc:
        raise SceneError(_readable(exc)) from exc
    stored = {**{k: v for k, v in raw.items() if k != "params"}, "version": VERSION}
    if params:
        stored["params"] = {k: p.model_dump(exclude_none=True, exclude_defaults=False) for k, p in params.items()}
    return stored, resolved


def warnings(resolved: dict) -> list[str]:
    """Remarques non bloquantes, utiles avant de lancer un rendu."""
    out = []
    if not resolved["lights"] and resolved["background"]["ambient"] < 0.2 and not any(o["material"]["glow"] for o in resolved["objects"]):
        out.append("Aucune lumière : l'image sera noire.")
    glass = [o for o in resolved["objects"] if o["material"]["glass"] > 0]
    if sum(o["repeat"]["count"] if o["repeat"] else 1 for o in glass) > 20:
        out.append("Beaucoup d'objets en verre : le rendu sera nettement plus long.")
    if resolved["duration"] > 15:
        out.append("Scène longue : une boucle courte répétée au montage coûte beaucoup moins cher à rendre.")
    if all(max(abs(c) for c in p) > 500 for o in resolved["objects"] for p, _, _ in copies(o, 0)[:1]):
        out.append("Les objets sont très loin du centre de la scène.")
    return out


def fingerprint(*parts: Any) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:24]
