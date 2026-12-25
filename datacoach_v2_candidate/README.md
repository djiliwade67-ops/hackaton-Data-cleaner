# DATA CLEANER AI V2

Workspace web pour importer un CSV, inspecter son profil et demander des
analyses à l’agent. Les calculs Python et SQL s’exécutent dans les runtimes
WebAssembly locaux du navigateur.

## Démarrage local

1. Copie `config/.env.example` vers `.env`, puis renseigne `GEMINI_API_KEY`.
   Les clés fournisseur restent dans `.env`, ignoré par Git.
2. Dans PowerShell, depuis ce dossier, lance `deployment\run_local.ps1`.
3. Ouvre `http://127.0.0.1:8000/`. Le workspace ouvre automatiquement une
   session locale; aucun jeton n’est demandé à l’utilisateur.

Gemini `gemini-3.5-flash-lite` est le modèle local par défaut. Au premier
démarrage, le lanceur crée et conserve dans `.env` un secret de session local.
La page web principale est servie à `/workspace`; la documentation de l’API
reste accessible à `/docs`.

Les imports PDF texte utilisent pdfplumber. Les PDF scannés utilisent Tesseract
local pour l’OCR, avec les langues française et anglaise installées.

Les projets, datasets, profils et conversations sont conservés dans la base
SQLite locale configurée par le lanceur. Le navigateur mémorise aussi le projet
et le dataset actifs et restaure leur conversation et leur tableau de bord au
retour; un dataset déjà importé n’a pas besoin d’être téléversé de nouveau.

## Runtimes du navigateur

Pyodide et DuckDB-WASM sont servis depuis `frontend/vendor/`. Pour vérifier les
deux moteurs sur une fixture synthétique, ouvre
`/frontend/workspace/runtime_smoke.html`. Pour réinstaller les dépendances
locales, lance `deployment\install_browser_runtimes.ps1` avec l’accès réseau.

## Tests API

```powershell
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Les limites d’isolation et les dépendances à l’identité applicative sont
décrites dans `backend/execution/README.md` et `backend/security/README.md`.
Le suivi des fonctionnalités et les consignes de reprise figurent dans
`docs/CODEX_HANDOFF.md`.
