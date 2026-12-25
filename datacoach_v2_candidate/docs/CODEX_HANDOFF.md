# DataCoach V2 — journal de reprise

Dernière mise à jour : 2026-12-24

Ce document sert de point de reprise pour les prochaines sessions Codex/LLM. Lire ce journal et `git status --short` avant toute modification. Le projet contient déjà des changements de travail non commités : ne pas les écraser, les réinitialiser ou les remplacer par une ancienne version.

## Objectif produit

Construire le frontend DataCoach en suivant la maquette validée (`frontend/maquette-agent.html`, les références dans `../design/` et les images jointes à la conversation). Préserver les fonctions backend et le flux existants. L’accueil commence par la conversation et l’import ; l’analyse mène au tableau de bord ; la conversation de suivi ne réimporte ni ne réinspecte le dataset. Les résultats calculés localement doivent être distingués de ceux du modèle. Les clés et secrets restent dans `.env` et ne doivent jamais être copiés dans le code, les journaux ou les réponses.

## État fonctionnel

Les points 1 à 4 du cahier des charges ont déjà été travaillés dans la session précédente :

1. **Accueil et conversation** — conversation d’accueil, envoi des questions, conversation flottante et suivi lié au dataset actif. Une question de suivi garde le dataset chargé et évite une nouvelle inspection.
2. **Import et profil** — import et nom du fichier, profil de colonnes, qualité, signalements et comparaison avec/sans lignes suspectes. La source reste conservée.
3. **Tableau de bord** — ouverture après analyse, KPI filtrables recalculés localement, onglets conversation/données/rapport et vue sans lignes suspectes.
4. **Graphiques** — barres, lignes, aires, secteurs, histogrammes et nuages de points ; sélection des variables, création, contrôle des configurations invalides, axes/titres et code Python visible près du graphique.
5. **Exploration interactive KPI/graphes** — clic KPI/graphique, choix de mesure et de dimension, sélection d’une colonne/valeur de filtre, aperçu du code, recalcul commun des KPI et graphiques, filtres actifs et aperçu des lignes filtrées dans l’onglet Données. Le compteur de lignes retenues et l’échantillon (jusqu’à 20 lignes, 12 colonnes) viennent du même calcul local.
6. **Code Python** — aperçu du code depuis l’exploration KPI et la création graphique ; le code suit les contrôles, filtres, titres et choix configurés. Chaque résultat de graphique expose aussi le code réellement exécuté. Le bouton « Code de la dernière action agent » ouvre le calcul agent correspondant, son statut et ses résultats structurés dans les preuves.
7. **Lecture et recommandations** — résumé déterministe fondé sur le profil observé, les KPI calculés et les graphiques d’opérations réussies ; signaux qualité ; observations et boutons d’approfondissement ; limites descriptives et de périmètre. Le texte libre du modèle n’est pas repris dans le résumé du dashboard ni du rapport afin de ne pas présenter ses chiffres non vérifiés comme des résultats. Il reste consultable dans la conversation.
8. **Données et rapport** — l’onglet Données montre un extrait de la version active, le profil, l’historique du nettoyage et des exemples avant/après ou lignes dupliquées retirées, avec la raison et un extrait de code Python équivalent. On peut télécharger la version active ou la source originale. Le rapport reprend les KPI, graphiques, filtres, périmètre, profil, historique de nettoyage, résultats structurés, statuts et avertissements de la vue active. « Imprimer / PDF » ouvre la seule page de rapport avant impression.

## Architecture et fichiers principaux

- `frontend/workspace/index.html` — structure du workspace, contrôles des KPI/graphiques/filtres et dialogues.
- `frontend/workspace/workspace.js` — conversation, état de session, rendu du dashboard, exploration et filtres.
- `frontend/workspace/dashboard_analysis.js` — sélection de mesures/dimensions et génération du code pandas exécuté dans Pyodide.
- `frontend/visualization/chart_renderer.js` et `chart.css` — validation et rendu SVG des graphiques.
- `frontend/execution/pyodide_worker.js` — politique d’exécution sûre et résultat structuré.
- `backend/` — API, inspection, sécurité et orchestrateur. Garder les changements de cette couche intacts sauf besoin clairement relié à la tâche.
- `.env` — secrets locaux, ignoré par Git. Ne jamais afficher son contenu.

## Reprise recommandée

1. Lire ce fichier, puis examiner `git status --short` et `git diff --stat` depuis `datacoach_v2_candidate`.
2. Lire les fonctions `renderDashboard`, `renderGroundedReading`, `updateDashboardView`, `openIndicatorDialog`, `selectedIndicatorConfig` et `buildDashboardCode` avant de reprendre le prochain point.
3. Les points 1 à 8 sont terminés et vérifiés. Reprendre au prochain point du cahier des charges fourni par l’utilisateur, sans redemander la maquette ou les exigences déjà consignées ici.
4. Garder l’analyse de suivi dans le dashboard et ne jamais réimporter le fichier pour une question de chat.
5. Après chaque point, mettre ce journal à jour avec les fichiers changés, décisions et commandes réellement exécutées.

## Démarrage et vérifications

Depuis le dossier du projet, lancer `deployment\run_local.ps1`. Le script utilise `.env`; renseigner `GEMINI_API_KEY` pour le fournisseur Gemini. L’interface est servie localement, sans demander un jeton à l’utilisateur.

Commandes de vérification déjà utilisées :

```powershell
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
..\.venv\Scripts\python.exe test-artifacts\api_integration.py
node --check frontend/workspace/workspace.js
node --check frontend/workspace/dashboard_analysis.js
node --check frontend/visualization/chart_renderer.js
git diff --check
```

Dernière vérification après le point 8 : les 13 tests unitaires passent, dont deux contrôles de nettoyage qui vérifient les exemples avant/après, les lignes dupliquées retirées et la préservation de la source. `test-artifacts/api_integration.py` passe avec une inspection unique sur deux questions de suivi ; les fichiers JS passent `node --check` et `git diff --check` passe. Les calculs pandas des sept types de graphiques ont été exécutés sur fixtures synthétiques ; un calcul filtré a confirmé la synchronisation KPI/graphique/aperçu. Aucun test visuel avec navigateur ni screenshot n’a été produit dans cet environnement ; ne pas annoncer de validation visuelle avant de l’avoir réellement faite.

## Note sur les modifications en attente

Les modifications affichées par Git appartiennent à la session de travail et ne sont pas nécessairement limitées au point 8. Ne pas supprimer les fichiers non suivis (`frontend/workspace/dashboard_analysis.js`, `frontend/maquette-agent.html`, `test-artifacts/` et `../design/`) sans vérifier leur rôle et leur état avec l’utilisateur.
