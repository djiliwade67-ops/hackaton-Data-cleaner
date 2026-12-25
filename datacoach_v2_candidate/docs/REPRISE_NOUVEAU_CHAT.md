# Reprise DataCoach V2

## Consignes de collaboration

Travaille avec moi en français, une étape à la fois. Je ne suis pas développeur : explique brièvement quoi faire, pourquoi, pourquoi c’est utile au projet et dans quel fichier. Quand tu as besoin que je teste, donne une seule consigne claire puis attends mon retour. Ne prétends pas qu’un test manuel est réussi avant mon retour.

Le dossier autorisé est `C:\Users\admin\Documents\datacoach\datacoach_v2_candidate`. Ne touche pas au dossier où travaille mon collègue. Préserve les nouveautés déjà intégrées par Git et les changements présents dans le working tree. Ne fais pas de reset, de suppression, de commit ou de push sans demande explicite.

## Projet

DataCoach V2 est une application locale d’analyse de données. Le backend Python sert l’interface web et stocke projets, datasets, profils et mémoire analytique en SQLite. Le lanceur `deployment/run_local.ps1` utilise `data/datacoach-local.sqlite3` dans le dossier candidat. Le workspace s’ouvre sur `http://127.0.0.1:8000/workspace`.

L’utilisateur veut retrouver chaque projet et dataset dans l’état où il les a laissés, y compris après fermeture du navigateur, sans téléverser de nouveau un dataset déjà importé. Les projets doivent rester isolés dans l’interface.

## État Git et working tree

- Branche `main`, dernier commit poussé `fc22f5e` (`Améliore l’analyse et la reprise des projets`). Les changements du working tree ci-dessous sont en attente du prochain commit.

## Changements présents à vérifier

- Import JSON tabulaire rétabli dans `backend/data/parsers/json_table.py` et relié à `backend/data/inspector.py`. Enveloppes acceptées : `data`, `records`, `ventes`, `sales`; tableaux d’objets et objet simple aussi. Déclaré dans OpenAPI et accepté par le sélecteur de fichiers.
- En-tête Excel détecté parmi les 30 premières lignes quand la ligne 1 n’est pas exploitable, dans `backend/data/parsers/excel.py`.
- Lors d’un changement de projet ou dataset, l’ancienne analyse est effacée de l’écran et une réponse d’analyse en cours ne doit pas revenir dans le nouveau contexte (`frontend/workspace/workspace.js`).
- Le projet actif et le dataset actif sont conservés dans `localStorage` par projet. Le tableau de bord garde son réglage par référence dataset/version.
- Nouvelle API `GET /api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/session` pour récupérer la conversation et les opérations persistées, avec contrôle d’accès et cache désactivé. Le workspace recharge le profil et reconstruit le tableau de bord au retour.
- Le cache navigateur ne contient que la configuration du tableau de bord; l’historique et les opérations proviennent de SQLite.
- Les vues Stitch raccordées au backend sont activées dans `frontend/workspace/index.html` et `frontend/workspace/stitch_views.js` : projets, import, workspace, exploration, qualité, carte sémantique, agent, détail, rapport, historique et réglages.
- Les conversations sont séparées par version de dataset. Les fils, opérations, graphiques et KPI par message sont persistés en SQLite; création, sélection et suppression sont raccordées aux routes API.
- Les rôles sémantiques, unités et descriptions confirmés sont conservés par colonne et version. Les datasets peuvent être renommés, supprimés, comparés à leur parent, et les imports identiques sont signalés.
- Le rapport HTML autonome inclut les SVG, le profil, les opérations et les empreintes. Les graphiques permettent l’exploration par clic.

## Vérifications déjà faites

À la dernière vérification, les 37 tests Python passent (1 test Playwright optionnel ignoré, Playwright n’étant pas installé). Les 6 tests Node passent. `node --check` sur `workspace.js`, `stitch_views.js`, `api_client.js` et `chart_renderer.js`, `compileall` Python et `git diff --check` passent aussi.

Le test manuel dans Chrome a été tenté. Uvicorn démarre sur le port 8001, mais le navigateur n’arrive pas à joindre `localhost` (`ERR_CONNECTION_TIMED_OUT`). Le port 8000 est déjà réservé dans l’environnement de lancement. La reprise multi-projet et après réouverture reste donc à valider dans un navigateur qui peut joindre le serveur local.

Les PDF sont maintenant pris en charge : extraction de texte/tableaux et OCR français/anglais avec Tesseract. Le test de PDF scanné passe avec le modèle français installé sous `data/tessdata`. Le tableau de bord et le chat utilisent déjà des graphiques SVG locaux, sans HTML du modèle.

La vérification des affirmations numériques n’accepte que les résultats d’exécutions réussies et leurs KPI/graphiques. Elle tient compte du libellé de la mesure, rejette un nombre qui correspond à une autre mesure, et compare les pourcentages aux proportions (ex. `25 %` et `0,25`).

Le message d’envoi sans dataset liste tous les formats pris en charge (CSV, TSV, Excel, JSON tabulaire et PDF). Le dépôt d’un fichier par glisser-déposer affiche une zone de dépôt, et l’ajout d’un fichier depuis le tableau de bord ramène au formulaire de conversation. La limite de 50 Mo est contrôlée dès la sélection du fichier. Le changement de projet/dataset affiche l’état de reprise ou un message expliquant qu’aucune conversation n’est encore enregistrée. Les versions de cache des ressources modifiées ont été incrémentées.

## Prochaine étape

1. Relire l’état Git et les fichiers modifiés sans restaurer des anciennes versions.
2. Relancer les tests Python et les vérifications syntaxiques après les derniers changements.
3. Me guider pour redémarrer le serveur depuis le dossier candidat, puis tester :
   - importer/analyser un JSON de ventes;
   - ouvrir un autre projet puis revenir au projet Python;
   - fermer et rouvrir l’onglet (ou le navigateur) et vérifier que projet, dataset, conversation et tableau de bord reviennent sans réimport.
4. Corriger tout problème observé avant de passer à la prochaine fonction.

Ensuite, reprendre la revue de l’expérience utilisateur et les autres formats d’import au besoin. La vérification des chiffres reste une règle heuristique basée sur les libellés, pas une preuve formelle du sens de chaque phrase. Le test manuel du navigateur reste bloqué sur l’accès local au serveur et devra être retenté depuis un environnement où Chrome voit le processus Uvicorn.
