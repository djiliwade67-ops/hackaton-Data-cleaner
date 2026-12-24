# DATA CLEANER AI V2

Workspace web pour importer un CSV, inspecter son profil et demander des
analyses à l’agent. Les calculs Python et SQL s’exécutent dans les runtimes
WebAssembly locaux du navigateur.

## Démarrage local

1. Renseigne `GEMINI_API_KEY` dans `.env` ou laisse la valeur vide pour la saisir
   dans le champ masqué du terminal au démarrage. `.env` est ignoré par Git.
2. Dans PowerShell, depuis ce dossier, lance `.deployment\run_local.ps1`.
3. Ouvre `http://127.0.0.1:8000/` et colle le jeton temporaire affiché par le
   lanceur dans la page de connexion.

Gemini `gemini-3.5-flash-lite` est le modèle local par défaut. Le lanceur
affiche le jeton temporaire à chaque démarrage; garde-le local. La page web
principale est servie à `/workspace`; la documentation de l’API reste accessible
à `/docs`.

## Runtimes du navigateur

Pyodide et DuckDB-WASM sont servis depuis `frontend/vendor/`. Pour vérifier les
deux moteurs sur une fixture synthétique, ouvre
`/frontend/workspace/runtime_smoke.html`. Pour réinstaller les dépendances
locales, lance `.deployment\install_browser_runtimes.ps1` avec l’accès réseau.

## Tests API

```powershell
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Les limites d’isolation et les dépendances à l’identité applicative sont
décrites dans `backend/execution/README.md`, `backend/security/README.md` et
`PROGRESSION.md`.
