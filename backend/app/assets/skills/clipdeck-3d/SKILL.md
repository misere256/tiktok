---
name: clipdeck-3d
description: Crée et règle des scènes 3D animées pour TikTok dans Clipdeck (objets, matières, lumières, caméra, texte 3D, boucles), rendues par Blender ou directement dans l'app. À utiliser pour toute demande de rendu 3D, d'animation, de décor, de logo ou de texte en 3D, ou pour refaire l'ambiance visuelle d'un style.
---

# Créer une scène 3D

Une scène est un objet JSON, jamais du code. `save_scene` la valide et répond avec l'erreur exacte si besoin.

## Étapes

1. `get_style` si un style est concerné : `visual`, `palette` et `rhythm` guident la scène.
2. `list_scenes` : partir d'un modèle proche (`get_scene`) va plus vite et donne un meilleur résultat.
3. `save_scene`, puis `start_render` : toujours un **aperçu**. Le rendu final se lance dans l'app, par l'utilisateur.
4. `get_render` avec `wait_seconds` : regarde la planche d'images et corrige. Vérifie que le sujet est dans le cadre,
   lisible, bien éclairé, et que le mouvement avance d'une image à l'autre.
5. Deux ou trois allers-retours suffisent le plus souvent. Dis ce que tu as changé.

Si Blender n'est pas installé, `start_render` l'indique : l'utilisateur peut faire le rendu rapide depuis la page de
la scène.

## Repères

- Mètres, secondes, degrés. **Z vers le haut**, la caméra par défaut est en -Y et regarde l'origine.
- Image verticale 1080×1920. `fov` est l'angle **vertical** : la largeur visible n'est que 0,56 fois la hauteur.
  À la distance d, hauteur visible = 2 × d × tan(fov/2). Avec fov 40 et d = 10 : 7,3 m de haut, 4,1 m de large.
- Chaque forme mesure 1 m (côté ou diamètre) avant `scale`. Le texte est debout, centré, face à la caméra, et ses
  majuscules mesurent 1 m : `scale` donne donc leur hauteur. Un mot de 6 lettres en Anton fait environ 2,6 fois sa hauteur.
- Garde les éléments importants entre 15 % et 75 % de la hauteur : l'interface de TikTok couvre le bas et la droite.

## Format

```json
{
  "duration": 4, "fps": 30, "look": "vivid", "bloom": 0.4,
  "params": {
    "titre": {"type": "text", "label": "Titre", "value": "NUIT"},
    "accent": {"type": "color", "label": "Couleur", "value": "#e5484d"}
  },
  "background": {"color": "#08080a", "ambient": 0.3},
  "camera": {"position": [0, -10, 1], "target": [0, 0, 0], "fov": 40,
             "keys": [{"t": 0, "position": [0, -14, 1]}, {"t": 4, "position": [0, -9, 1], "ease": "out"}]},
  "lights": [{"type": "area", "position": [4, -5, 6], "power": 6, "size": 4},
             {"type": "area", "position": [-4, 4, 3], "color": "$accent", "power": 14, "size": 2}],
  "objects": [
    {"type": "text", "text": "$titre", "scale": 1.2, "depth": 0.3, "bevel": 0.1,
     "material": {"color": "#f2f2f2", "metal": 1, "rough": 0.2},
     "keys": [{"t": 0, "rotation": [0, 0, -60]}, {"t": 0.8, "rotation": [0, 0, 0], "ease": "back"}]},
    {"type": "torus", "scale": 3.6, "thickness": 0.1, "rotation": [90, 0, 0], "spin": [0, 0, 45],
     "material": {"color": "$accent", "glow": 4}}
  ]
}
```

- Objets : `cube`, `sphere`, `cylinder`, `cone`, `torus`, `plane`, `gem`, `text`, `model` (fichier .glb importé,
  `asset_id` donné par `list_assets`, ramené à 1 m).
- Matière : `color`, `metal`, `rough` (0 = miroir), `glow` (lumière émise) et `glow_color`, `glass`, `opacity`.
- Mouvement : `keys` (position, rotation, scale), `spin` en degrés par seconde, `bob` (va-et-vient). `ease` règle
  l'arrivée sur la clé : `linear`, `smooth`, `in`, `out`, `back` (dépasse puis revient), `hold` (saute).
- `repeat` : `line` ou `circle`, avec `delay` pour un effet de vague. Bien moins coûteux que des objets séparés.
- Caméra : `keys` (position, target, fov), `orbit` en degrés par seconde, `shake` de 0 à 1 pour un effet porté.
- Lumière : `power` 5 est normale, 0 éteint. La distance est déjà compensée.
- `params` : réglages que l'utilisateur modifiera sans toi. `"$nom"` remplace une valeur entière, `"${nom}"` s'insère
  dans un texte. Expose le texte, les couleurs et une vitesse, pas plus de 8 réglages.

## Ce qui donne un rendu soigné

- Trois lumières : une principale large sur le côté, une faible en face, une colorée derrière qui détache le contour.
- Un seul sujet, deux ou trois couleurs, un fond sombre et uni. Des matières contrastées (mat contre métal).
- Toujours un mouvement de caméra, même très lent. Accélérations avec `smooth` ou `out`, rarement `linear`.
- `bloom` entre 0,3 et 0,6 avec des objets `glow`, sinon 0.

## Coût

Le temps de rendu suit le nombre d'images. Préfère une **boucle de 2 à 4 secondes**, répétée au montage : pour qu'elle
se referme, `spin` × durée doit faire un tour complet (ou une symétrie de l'objet), `duration` doit être un multiple
de `bob.period`, et la caméra finit là où elle a commencé. Évite le verre en grand nombre.
