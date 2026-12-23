---
name: clipdeck-montage
description: Assemble un TikTok complet dans Clipdeck à partir d'extraits, de rendus 3D, de musique, de voix et de sous-titres, puis prépare sa légende. À utiliser pour toute demande de montage, d'assemblage, de sous-titres ou de TikTok complet.
---

# Monter une vidéo

1. Rassemble la matière : `get_style`, `list_texts`, `list_clips`, `list_renders`, `list_assets`.
   S'il manque des extraits : `search_videos`, `get_video_moments`, puis `create_clip`.
2. Prépare le montage avec `save_montage`. La réponse donne la durée exacte et les problèmes éventuels.
3. `start_montage_preview`, puis `get_montage` avec `wait_seconds` : regarde la planche d'images et corrige.
4. Donne un titre clair et une légende (`caption`), puis préviens l'utilisateur. **Lui seul** lance la version finale,
   la valide et la publie. Rappelle-lui d'activer l'étiquette « contenu généré par IA » de TikTok si l'image paraît réelle.

## Format de `spec`

```json
{
  "fps": 30,
  "segments": [
    {"source": "render", "id": 12, "duration": 3, "effect": "flash"},
    {"source": "clip", "id": 40, "start": 2.0, "end": 6.5, "fit": "cover", "crop_x": 0.5, "volume": 0.6}
  ],
  "music": {"asset_id": 3, "volume": 0.4, "start": 12.5, "duck": true},
  "voice": {"asset_id": 5, "at": 0},
  "captions": {
    "style": {"font": "Montserrat-ExtraBold", "size": 84, "highlight": "#f5b83d", "position": 0.7},
    "cues": [{"start": 0.2, "end": 1.1, "text": "Personne n'en *parle*"}]
  }
}
```

- `duration` plus long que la source répète le plan en boucle : idéal pour une courte boucle 3D.
- `fit` : `cover` recadre, `blur` met un fond flouté, `contain` laisse des bandes noires.
- `*mot*` colore un mot : un seul par sous-titre, le plus important.
- Sous-titres : 2 à 5 mots, 0,5 à 2 secondes, jamais deux à la fois. `make_captions` répartit un texte sur la durée ;
  ajuste ensuite.

## Rythme

- Le premier plan montre tout de suite quelque chose de fort ; l'accroche écrite apparaît avant 0,3 seconde.
- Suis `average_shot` du style. Coupe sur un mot ou un temps de la musique, et varie la durée des plans.
- Un extrait repris doit être commenté, transformé ou mis en contexte : TikTok ne recommande pas les reprises brutes.
