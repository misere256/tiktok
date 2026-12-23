"""Calcul d'une scène 3D à un instant donné. Python pur, sans dépendance : ce fichier est utilisé par l'app
ET par Blender (blender_runner.py). frontend/src/scene/evaluate.ts en est le jumeau pour l'aperçu en direct ;
backend/tests/scene_cases.json vérifie que les deux donnent les mêmes valeurs.

Conventions : mètres, secondes, degrés, axe Z vers le haut, l'avant de la scène regarde vers -Y.
"""
import math

AXES = {"x": 0, "y": 1, "z": 2}


def ease(kind, x):
    if kind == "linear":
        return x
    if kind == "in":
        return x * x * x
    if kind == "out":
        return 1 - (1 - x) ** 3
    if kind == "back":  # dépasse légèrement puis revient
        return 1 + 2.70158 * (x - 1) ** 3 + 1.70158 * (x - 1) ** 2
    if kind == "hold":
        return 0.0 if x < 1 else 1.0
    return x * x * (3 - 2 * x)  # smooth


def _mix(a, b, k):
    if isinstance(a, (list, tuple)):
        return [x + (y - x) * k for x, y in zip(a, b)]
    return a + (b - a) * k


def animate(keys, field, base, t):
    """Valeur de `field` à l'instant t. Les clés qui ne citent pas ce champ sont ignorées."""
    pts = [k for k in keys if k.get(field) is not None]
    if not pts:
        return base
    if t <= pts[0]["t"]:
        return pts[0][field]
    for a, b in zip(pts, pts[1:]):
        if t < b["t"]:
            span = b["t"] - a["t"]
            return _mix(a[field], b[field], ease(b.get("ease") or "smooth", (t - a["t"]) / span if span > 0 else 1.0))
    return pts[-1][field]


def vec(v):
    return [float(v)] * 3 if isinstance(v, (int, float)) else [float(x) for x in v]


def object_at(obj, t):
    """(position, rotation en degrés, échelle) d'un objet, sans ses répétitions."""
    keys = [{**k, "scale": vec(k["scale"])} if k.get("scale") is not None else k for k in obj.get("keys") or []]
    pos = list(animate(keys, "position", vec(obj["position"]), t))
    rot = list(animate(keys, "rotation", vec(obj["rotation"]), t))
    scale = list(animate(keys, "scale", vec(obj["scale"]), t))
    spin = obj.get("spin")
    if spin:
        rot = [r + s * t for r, s in zip(rot, spin)]
    bob = obj.get("bob")
    if bob:
        i = AXES[bob["axis"]]
        pos[i] += bob["amplitude"] * math.sin(2 * math.pi * (t / bob["period"] + bob.get("phase", 0)))
    return pos, rot, scale


def copies(obj, t):
    """Toutes les copies d'un objet (repeat) à l'instant t."""
    rep = obj.get("repeat")
    if not rep or rep["count"] <= 1:
        return [object_at(obj, t)]
    out = []
    for i in range(rep["count"]):
        pos, rot, scale = object_at(obj, t - i * rep.get("delay", 0))
        if rep["mode"] == "circle":
            a = 2 * math.pi * i / rep["count"]
            pos = [pos[0] + rep["radius"] * math.cos(a), pos[1] + rep["radius"] * math.sin(a), pos[2]]
            rot = [rot[0], rot[1], rot[2] + math.degrees(a)]
        else:
            pos = [p + o * i for p, o in zip(pos, rep["offset"])]
        rot = [r + s * i for r, s in zip(rot, rep["rotation"])]
        scale = [s * rep["scale"] ** i for s in scale]
        out.append((pos, rot, scale))
    return out


def camera_at(cam, t):
    keys = cam.get("keys") or []
    pos = list(animate(keys, "position", vec(cam["position"]), t))
    target = list(animate(keys, "target", vec(cam["target"]), t))
    fov = animate(keys, "fov", cam["fov"], t)
    orbit = cam.get("orbit")
    if orbit:  # tourne autour de la cible, en degrés par seconde
        a = math.radians(orbit * t)
        dx, dy = pos[0] - target[0], pos[1] - target[1]
        pos[0] = target[0] + dx * math.cos(a) - dy * math.sin(a)
        pos[1] = target[1] + dx * math.sin(a) + dy * math.cos(a)
    shake = cam.get("shake")
    if shake:
        pos[0] += shake * 0.05 * (math.sin(t * 17.3) + math.sin(t * 31.7 + 1))
        pos[2] += shake * 0.05 * (math.sin(t * 23.1 + 2) + math.sin(t * 13.9))
    return pos, target, fov
