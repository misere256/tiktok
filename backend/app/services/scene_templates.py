"""Scènes 3D prêtes à l'emploi. Toutes bouclent sans raccord visible, sauf « titre » qui est une apparition."""


def _p(kind, label, value, **extra):
    return {"type": kind, "label": label, "value": value, **extra}


RED, DARK = "#e5484d", "#08080a"

TEMPLATES: dict[str, dict] = {
    "titre": {
        "name": "Titre qui claque",
        "description": "Un mot en métal arrive en tournant devant un anneau lumineux. Pour une accroche.",
        "spec": {
            "duration": 3, "fps": 30, "bloom": 0.4,
            "params": {
                "mot": _p("text", "Mot", "NUIT"), "taille": _p("number", "Taille", 1.2, min=0.4, max=2.5, step=0.05),
                "metal": _p("color", "Lettres", "#f2f2f2"), "accent": _p("color", "Lumière", RED), "fond": _p("color", "Fond", DARK),
            },
            "background": {"color": "$fond", "ambient": 0.35},
            "camera": {"position": [0, -10, 0.6], "fov": 40, "keys": [{"t": 0, "position": [0, -13, 0.6]}, {"t": 0.7, "position": [0, -10, 0.6], "ease": "out"}, {"t": 3, "position": [0, -9.3, 0.4], "ease": "linear"}]},
            "lights": [{"type": "area", "position": [4, -6, 6], "power": 6, "size": 4}, {"type": "area", "position": [-4, -5, -2], "power": 1.5, "size": 5},
                       {"type": "area", "position": [-3, 4, 3], "color": "$accent", "power": 16, "size": 2}],
            "objects": [
                {"type": "text", "name": "mot", "text": "$mot", "scale": "$taille", "depth": 0.35, "bevel": 0.12, "material": {"color": "$metal", "metal": 1, "rough": 0.22},
                 "keys": [{"t": 0, "rotation": [0, 0, -80], "position": [0, 0, 0]}, {"t": 0.7, "rotation": [0, 0, 0], "ease": "back"}, {"t": 3, "rotation": [0, 0, 8], "ease": "linear"}]},
                {"type": "torus", "name": "anneau", "position": [0, 1.5, 0], "thickness": 0.07, "rotation": [90, 0, 0], "material": {"color": "$accent", "glow": 5},
                 "keys": [{"t": 0, "scale": 0.2}, {"t": 0.6, "scale": 4.2, "ease": "out"}, {"t": 3, "scale": 4.5, "ease": "linear"}]},
            ],
        },
    },
    "anneaux": {
        "name": "Anneaux lumineux",
        "description": "Des anneaux imbriqués tournent autour d'une sphère chromée. Fond d'ambiance, boucle parfaite.",
        "spec": {
            "duration": 4, "fps": 30, "bloom": 0.5,
            "params": {"accent": _p("color", "Anneaux", "#5b9cf5"), "coeur": _p("color", "Sphère", "#d8d8e0"), "fond": _p("color", "Fond", "#050508"), "eclat": _p("number", "Éclat", 4, min=0, max=12, step=0.5)},
            "background": {"color": "$fond", "ambient": 0.5},
            "camera": {"position": [0, -11, 1.5], "fov": 40},
            "lights": [{"type": "area", "position": [4, -5, 5], "power": 5, "size": 4}, {"type": "area", "position": [-4, 3, 2], "color": "$accent", "power": 12, "size": 2}],
            "objects": [
                {"type": "sphere", "name": "sphère", "scale": 1.3, "material": {"color": "$coeur", "metal": 1, "rough": 0.08}, "bob": {"axis": "z", "amplitude": 0.12, "period": 4}},
                {"type": "torus", "name": "anneaux", "scale": 2.4, "thickness": 0.05, "rotation": [70, 0, 0], "spin": [90, 0, 90], "material": {"color": "$accent", "glow": "$eclat"},
                 "repeat": {"mode": "line", "count": 4, "offset": [0, 0, 0], "rotation": [25, 40, 0], "scale": 1.15}},
            ],
        },
    },
    "tunnel": {
        "name": "Tunnel néon",
        "description": "La caméra avance sans fin dans un couloir de cadres lumineux. Boucle parfaite, idéale sous des paroles.",
        "spec": {
            "duration": 3, "fps": 30, "bloom": 0.5,
            "params": {"neon1": _p("color", "Néon 1", RED), "neon2": _p("color", "Néon 2", "#7c5cff"), "sol": _p("color", "Sol", "#15151a"), "eclat": _p("number", "Éclat", 5, min=0, max=12, step=0.5)},
            "background": {"color": "#030305", "ambient": 0.15},
            "camera": {"position": [0, -4, 0], "target": [0, 20, 0], "fov": 65, "keys": [{"t": 0, "position": [0, -4, 0], "target": [0, 20, 0]}, {"t": 3, "position": [0, 2, 0], "target": [0, 26, 0], "ease": "linear"}]},
            "lights": [],
            "objects": [
                {"type": "torus", "name": "néons 1", "scale": [4, 6.5, 4], "thickness": 0.04, "rotation": [90, 0, 0], "material": {"color": "$neon1", "glow": "$eclat"}, "repeat": {"mode": "line", "count": 14, "offset": [0, 6, 0]}},
                {"type": "torus", "name": "néons 2", "position": [0, 3, 0], "scale": [4, 6.5, 4], "thickness": 0.04, "rotation": [90, 0, 0], "material": {"color": "$neon2", "glow": "$eclat"}, "repeat": {"mode": "line", "count": 14, "offset": [0, 6, 0]}},
                {"type": "plane", "name": "sol", "position": [0, 40, -2.6], "scale": [30, 120, 1], "material": {"color": "$sol", "metal": 0.6, "rough": 0.25}},
            ],
        },
    },
    "disque": {
        "name": "Disque qui tourne",
        "description": "Un vinyle incliné avec une étiquette colorée et ton texte au-dessus. Pour présenter un morceau.",
        "spec": {
            "duration": 4, "fps": 30, "bloom": 0.15,
            "params": {"titre": _p("text", "Texte", "SIDE A"), "etiquette": _p("color", "Étiquette", "#f5b83d"), "disque": _p("color", "Disque", "#101012"), "fond": _p("color", "Fond", "#1a1416")},
            "background": {"color": "$fond", "ambient": 0.5},
            "camera": {"position": [0, -10, 5], "target": [0, 0, 0.6], "fov": 40},
            "lights": [{"type": "area", "position": [5, -3, 6], "power": 7, "size": 3}, {"type": "area", "position": [-5, 2, 4], "color": "$etiquette", "power": 6, "size": 3}],
            "objects": [
                {"type": "cylinder", "name": "disque", "scale": [3.8, 3.8, 0.05], "material": {"color": "$disque", "rough": 0.18}},
                {"type": "torus", "name": "sillons", "position": [0, 0, 0.02], "scale": [1.7, 1.7, 0.3], "thickness": 0.02, "material": {"color": "#2a2a30", "metal": 0.8, "rough": 0.25}, "repeat": {"mode": "line", "count": 9, "offset": [0, 0, 0], "scale": 1.09}},
                {"type": "cylinder", "name": "étiquette", "position": [0, 0, 0.01], "scale": [1.3, 1.3, 0.06], "material": {"color": "$etiquette", "rough": 0.5}},
                {"type": "cube", "name": "repères", "position": [0, 0, 0.05], "scale": [0.08, 0.3, 0.02], "spin": [0, 0, 180], "material": {"color": "$disque"}, "repeat": {"mode": "circle", "count": 2, "radius": 0.45}},
                {"type": "text", "name": "titre", "text": "$titre", "position": [0, 0.5, 2.3], "scale": 0.7, "depth": 0.15, "bevel": 0.05, "material": {"color": "#f4efe6", "rough": 0.35}, "bob": {"axis": "z", "amplitude": 0.08, "period": 4}},
            ],
        },
    },
    "gemmes": {
        "name": "Gemmes en orbite",
        "description": "Des pierres taillées tournent lentement autour de la scène. Ambiance luxe, boucle parfaite.",
        "spec": {
            "duration": 4, "fps": 30, "bloom": 0.25,
            "params": {"pierre": _p("color", "Pierres", "#3dd68c"), "or": _p("color", "Centre", "#f5c451"), "fond": _p("color", "Fond", "#07090a"), "nombre": _p("number", "Nombre", 8, min=3, max=16, step=1)},
            "background": {"color": "$fond", "ambient": 0.6},
            "camera": {"position": [0, -10, 3], "fov": 40},
            "lights": [{"type": "area", "position": [4, -5, 6], "power": 7, "size": 3}, {"type": "area", "position": [-4, 3, -1], "color": "$pierre", "power": 8, "size": 2}],
            "objects": [
                {"type": "gem", "name": "pierres", "scale": [0.5, 0.5, 0.75], "spin": [0, 0, 90], "bob": {"axis": "z", "amplitude": 0.35, "period": 4}, "material": {"color": "$pierre", "metal": 0.7, "rough": 0.08},
                 "repeat": {"mode": "circle", "count": "$nombre", "radius": 1.6, "delay": 0.25}},
                {"type": "gem", "name": "centre", "scale": 1.4, "spin": [0, 0, 90], "material": {"color": "$or", "metal": 1, "rough": 0.15}},
            ],
        },
    },
    "classement": {
        "name": "Numéro de classement",
        "description": "Un grand numéro tombe sur une vague de cubes. Pour les vidéos « top 5 ».",
        "spec": {
            "duration": 3, "fps": 30, "bloom": 0,
            "params": {"rang": _p("number", "Numéro", 1, min=1, max=99, step=1), "accent": _p("color", "Numéro (couleur)", "#f5b83d"), "cubes": _p("color", "Cubes", "#2a2d3a"), "fond": _p("color", "Fond", "#0e1016")},
            "background": {"color": "$fond", "ambient": 0.5},
            "camera": {"position": [0, -11, 3], "target": [0, 0, 0.5], "fov": 40, "keys": [{"t": 0, "position": [0, -11, 3]}, {"t": 3, "position": [0, -10, 2.4], "ease": "out"}]},
            "lights": [{"type": "area", "position": [5, -6, 7], "power": 7, "size": 4}, {"type": "area", "position": [-4, 4, 3], "color": "$accent", "power": 9, "size": 2}],
            "objects": [
                {"type": "text", "name": "numéro", "text": "#${rang}", "scale": 2, "depth": 0.3, "bevel": 0.08, "material": {"color": "$accent", "rough": 0.3, "metal": 0.2},
                 "keys": [{"t": 0, "position": [0, 0, 7], "rotation": [0, 0, -20]}, {"t": 0.55, "position": [0, 0, 0.9], "rotation": [0, 0, 0], "ease": "back"}]},
                {"type": "cube", "name": "vague", "position": [-3, 0, -1.6], "scale": [0.5, 2.5, 0.5], "bevel": 0.08, "bob": {"axis": "z", "amplitude": 0.18, "period": 1.5}, "material": {"color": "$cubes", "rough": 0.4},
                 "repeat": {"mode": "line", "count": 13, "offset": [0.5, 0, 0], "delay": 0.1}},
            ],
        },
    },
}
