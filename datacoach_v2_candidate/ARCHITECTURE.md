# DATA CLEANER AI V2 — architecture de travail

## Rôles

- `backend/agent/` : interface fournisseur, contexte, mémoire abstraite, orchestration, capacités et vérification.
- `backend/data/` : import, profilage, inspection et carte sémantique.
- `frontend/execution/` : Python dans Pyodide et SQL dans DuckDB-WASM; `backend/execution/` : protocoles et broker.
- `backend/security/` : autorisation, secrets et réduction des données.
- `backend/storage/` : persistance des projets, versions, opérations et mémoire.
- `backend/api/` : routes et assemblage des services.
- `backend/validated/datacoach_core/` : briques V1 réutilisées après validation explicite.
- `frontend/` : workspace client.

## Frontière agent / données / exécution

Les contrats partagés sont dans `backend/agent/contracts.py`. Chaque requête
d’inspection ou d’exécution porte `project_id`, `dataset_id` et `version_id`.
L’agent raisonne et formule une demande; le module de données fournit profil et
carte; l’exécuteur reçoit une demande non fiable, vérifie sa politique, exécute
dans un worker Pyodide/WebAssembly du navigateur et renvoie une preuve structurée. L’API et le stockage
conservent le résultat et le code exact.

L’orchestrateur asynchrone remet les tâches au `BrowserExecutionBroker`; l’API
les envoie au workspace autorisé, qui retourne le résultat. Le broker valide la
référence, le code, l’empreinte et les filtres avant de le redonner au
raisonnement. Il reste en mémoire seulement; la persistance est déléguée à
`backend/storage/`.

Le modèle ne doit annoncer un chiffre que s’il existe dans une exécution réussie
associée à la référence de dataset/version active. La validation conservatrice
des chiffres est dans `backend/agent/verification.py`.
Les graphiques traversent le contrat `ChartSpec` puis sont dessinés en SVG local;
aucune chaîne HTML ou script du modèle n’est injectée dans la page.

## Fournisseurs

`backend/agent/model_gateway.py` expose une interface `Gateway`. Groq, DeepSeek,
Gemini, Qwen et Ollama utilisent l’adaptateur compatible Chat Completions; Claude
utilise son format Messages API. Aucun fournisseur n’est configuré par défaut.
La décision du fournisseur principal doit suivre une évaluation représentative;
un secours est configurable et les secrets restent dans l’environnement serveur.
L’orchestrateur remonte les jetons rapportés par le fournisseur et le ou les
modèles utilisés, sans enregistrer les clés.
Le protocole et le barème sont décrits dans `docs/evaluation-fournisseurs.md`;
aucun résultat comparatif n’est renseigné avant les essais communs.

## État actuel

L’agent, les contrats, le broker et les runners Pyodide/DuckDB-WASM sont amorcés.
L’exécuteur SQL compte maintenant les lignes avant et après filtres avant de
supprimer sa table source temporaire.
Dans cette copie candidate, l’import CSV, l’inspection, SQLite, les routes API
et l’assemblage frontend des runners sont présents. Les runtimes WASM et leurs
packages Python sont vendored localement. L’identité est encore un bootstrap
par jetons statiques et la carte sémantique est heuristique. Le workspace client, le fournisseur d’identité,
les migrations/sauvegardes et les validations navigateur restent à intégrer.
Cette candidate n’est pas encore validée pour la production.
