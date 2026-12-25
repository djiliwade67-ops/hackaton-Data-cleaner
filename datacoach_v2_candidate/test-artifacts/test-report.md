# Vérification DataCoach — correctifs suite à la capture

## Réussites

- Le chat de suivi réutilise le profil en cache : deux tours ne déclenchent qu’une inspection.
- Le gateway factice remonte `gemini-3.5-flash-lite` jusqu’à l’API, confirmant la transmission de l’étiquette de modèle.
- Les spécifications de graphiques courantes sont normalisées (`column chart`, `data`, `labels/values`, `doughnut`) avant rendu.
- Si Gemini renvoie moins de quatre graphiques affichables, les vues locales complètent les graphiques valides du modèle.
- KPI et graphes du modèle ont priorité sur le secours local; les preuves sont repliées à l’ouverture.
- Syntaxe JavaScript/Python, contrôle des KPI/graphes et `git diff --check`.

## Limites

- La suite pytest n’a pas pu tourner : pytest est absent du venv.
- Aucun appel réel au service Gemini ni capture navigateur n’a été réalisé dans cet environnement.
