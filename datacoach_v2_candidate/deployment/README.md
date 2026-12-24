# Déploiement V2 — candidate

Créer l’environnement et installer `requirements.txt`, puis remplir `.env`
pour le lancement local. Le lanceur charge les paramètres Gemini depuis `.env`;
le démarrage direct avec Uvicorn attend les variables déjà présentes dans le processus.
`DATACOACH_ACCESS_TOKENS_JSON` et `DATACOACH_ALLOWED_ORIGINS` sont nécessaires
au démarrage; `DATACOACH_PROVIDER` et `DATACOACH_MODEL` sont nécessaires au
chat. `DATACOACH_COOKIE_SECURE` doit rester `true` derrière HTTPS en production;
seul le développement HTTP local le met à `false`. La candidate refuse de
démarrer si aucun jeton ou aucune origine valide n’est configuré.

Depuis la racine `datacoach_v2_candidate/`, lancer :

```powershell
uvicorn backend.api.app:app --host 127.0.0.1 --port 8000
```

Pour un lancement local rapide, exécuter depuis PowerShell :
`.\deployment\run_local.ps1`. Par défaut,
le script choisit Gemini `gemini-3.5-flash-lite`. Renseigne `GEMINI_API_KEY` dans
`.env` ou saisis-la dans le champ masqué au lancement. La clé n’est jamais
affichée; `.env` est ignoré par Git. Le script crée `.local-token` au premier
démarrage, puis réutilise ce jeton local et ignoré par Git. La page restaure
automatiquement la session depuis le stockage local du navigateur, même après
fermeture de l’onglet. Garde le jeton et
le fichier local privés. La base se trouve dans `data/`.
`/workspace` ouvre l’interface, `/docs` la documentation API.

Le chemin SQLite est défini par `DATACOACH_DATABASE_PATH`; sauvegarder ce
fichier et le volume qui le contient. Avant une exposition réseau, remplacer le
bootstrap par le fournisseur d’identité réel. Le
runtime Pyodide et DuckDB-WASM doit être servi depuis les actifs locaux indiqués
dans `frontend/vendor/README.md`.

Les runtimes peuvent être réinstallés avec
`.\deployment\install_browser_runtimes.ps1`; cette commande nécessite un accès
réseau pendant l’installation. Après lancement du serveur, ouvre
`http://127.0.0.1:8000/frontend/workspace/runtime_smoke.html` pour vérifier les
deux moteurs locaux. Cette page utilise uniquement une petite fixture synthétique.
