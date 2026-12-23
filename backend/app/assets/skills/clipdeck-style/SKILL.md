---
name: clipdeck-style
description: Analyse des vidéos TikTok d'exemple dans Clipdeck et en tire une fiche de style réutilisable (accroche, façon de parler, structure, rythme, couleurs, caméra). À utiliser quand l'utilisateur donne des exemples, parle d'un style, d'une inspiration ou d'un format à reprendre.
---

# Tirer un style de vidéos d'exemple

But : décrire **pourquoi** ces vidéos marchent, assez précisément pour en créer d'autres sans les revoir.
Une fiche décrit une recette, jamais un contenu : aucune phrase, punchline ni nom propre des exemples.

## Étapes

1. `list_styles`, puis `get_style`. Si le style n'existe pas, `save_style` avec un nom et une fiche vide.
2. Ajoute les liens avec `import_example`. Vise 5 à 10 exemples ; en dessous de 3, préviens que la fiche sera fragile.
   L'analyse prend une minute environ : `get_example` avec `wait_seconds`.
3. Lis chaque `get_example` en entier : transcription, durée des plans, couleurs, planche d'images (12 images dans
   l'ordre, de gauche à droite puis de haut en bas).
4. Compare les exemples **entre eux**. Ce qui revient dans la plupart est le style ; ce qui n'apparaît qu'une fois
   est du contenu, laisse-le de côté. Si les statistiques diffèrent beaucoup, cherche ce que les plus vues ont en plus.
5. Enregistre avec `save_style`. Si l'outil signale une phrase reprise, reformule en règle générale.
6. Résume à l'utilisateur les 3 à 5 points forts et ce dont tu n'es pas sûr.

## Remplir la fiche

- `hook` : mécanique des 3 premières secondes (question, contradiction, image forte, promesse), pas la phrase.
- `voice` : adresse (tu, vous, on), longueur des phrases, niveau de langue, humour, ponctuation orale, pauses.
- `vocabulary` : mots ou tournures de 1 à 3 mots, courants dans ce registre.
- `structure` : temps forts dans l'ordre, avec leur durée réelle en secondes.
- `rhythm` et `average_shot` : pars des mesures de l'analyse, pas d'une impression.
- `palette` : couleurs vues dans plusieurs exemples, au format #rrggbb.
- `visual` : cadrage, mouvements de caméra, lumière, matières, objets 3D, transitions. Assez concret pour refaire
  l'ambiance en 3D : « travelling avant lent, objet chromé au centre, fond noir, contre-jour rouge ».
- `strengths` : ce qui serait perdu si on l'enlevait. C'est la partie la plus utile.
- `avoid` : ce qui casserait le style.

Sans transcription, ne devine pas la façon de parler : dis-le et propose à l'utilisateur de la coller dans l'app.
