# Sélection V1 → V2

## Transféré comme composants réutilisables

- Lecture CSV/Excel, formats, mapping, nettoyage, dédoublonnage, devises et statuts.
- Inférence de types et schéma prudent ; profil sectoriel gardé uniquement comme dépendance des mesures dérivées V1.
- Primitives d’agrégation et de comparaison, association, diagnostic, résultat et visualisation.
- Exemples CSV, fixtures multi-domaines et guides métier gardés comme références.

Les composants sont dans `backend/validated/datacoach_core/`. Le dossier conserve leur code source d’origine et leurs imports relatifs ; ce n’est pas le nouvel orchestrateur.

## Non transféré comme architecture V2

- Le routeur d’agent V1, les prompts/catalogues fermés, les parsers d’intentions et les sessions RAM.
- L’orchestration de rapports par profils et l’interface V1 dépendante de ses routes.
- Les scripts de démonstration et tests qui ne portent que sur l’ancienne interface ou le fournisseur.

## À reconstruire dans cette architecture

- Agent qui inspecte, planifie et compose les analyses depuis les données réelles.
- Exécution Python/SQL isolée, limites de ressources, validation des sorties et journal du code réel.
- Projets, datasets/versionnement, mémoire analytique persistante et permissions.
- Carte sémantique explicable et tests multi-domaines de l’agent.

## Retrait effectué après validation

Les chemins racine suivants ont été retirés après validation explicite :

- Dossiers racine : `architecture_v3/`, `datacoach/`, `data/`, `documents/`, `static/`, `tests/`, `.pytest_cache/`, `__pycache__/`.
- Fichiers racine : `agent.py`, `app.py`, `server.py`, `requirements.txt`, `.env.exemple`, `Catalogue_KPI_source.txt`, `CORRECTIONS.md`, `KAGGLE_AVANT.md`, `KAGGLE_TESTS.md`, `PROMPT_DECISION.md`, `VALIDATION.md`, `plateforme-garden.html`, `sauvegarde-230.zip`, `server.err`, `server.log`.
- `README.md` et `.gitignore` restent à la racine, adaptés à V2.
- `.env`, `.git/` et `venv/` restent en place ; aucun secret ni environnement local ne sera supprimé.

Les exemples, fixtures, guides et composants conservés sont dans `datacoach_v2/`. `.env`, `.git/` et `venv/` ont été préservés.
