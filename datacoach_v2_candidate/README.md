# DATA CLEANER AI V2 (DataCoach Studio v2)

Workspace web local pour importer des données multi-formats, inspecter leur profil
et leur qualité, explorer un carnet Python/SQL/Texte interactif et dialoguer avec
l’agent d’analyse. Les calculs Python et SQL s’exécutent localement dans le
navigateur via WebAssembly (Pyodide et DuckDB-WASM).

## Formats pris en charge

- **Tabulaires** : CSV, TSV, Excel (`.xlsx`, `.xls`), JSON, JSONL / NDJSON, Parquet (`.parquet`), SQLite lecture seule (`.sqlite`, `.sqlite3`, `.db`).
- **Documents & OCR** : PDF natif (`pdfplumber`), PDF scanné et images PNG / JPEG / WebP (OCR local Tesseract `fra+eng`), fichiers texte (`.txt`).

## Démarrage local

1. Copie `config/.env.example` vers `.env`, puis renseigne `GEMINI_API_KEY`.
   Les clés fournisseur et `.local-token` restent locaux et sont ignorés par Git (`.gitignore`).
2. Installe les dépendances **dans le bon `.venv`** du projet :

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

> **Note Windows / Python 3.14** : `pyarrow>=22` est requis pour disposer d’un wheel précompilé (les versions `<21` échouent sans `cmake`).
> Pour l’OCR local sur les images et PDF scannés, vérifie que Tesseract et les modèles `fra` / `eng` (`data/tessdata/fra.traineddata`, `eng.traineddata`) sont présents.

3. Lance le serveur FastAPI en PowerShell depuis ce dossier :

```powershell
deployment\run_local.ps1
```

4. Ouvre la page `/workspace` sur le port local affiché par le lanceur (ex. port `8002`). La documentation API est servie à `/docs`.

Gemini `gemini-3.5-flash-lite` est le modèle local par défaut. Les projets, datasets,
profils, conversations et cellules du carnet sont conservés dans SQLite.

## Runtimes du navigateur

Pyodide et DuckDB-WASM sont servis depuis `frontend/vendor/`. Pour vérifier les deux
moteurs sur une fixture synthétique, ouvre `/frontend/workspace/runtime_smoke.html`.
Pour réinstaller les dépendances navigateur locales, lance `deployment\install_browser_runtimes.ps1`.

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Pour lancer uniquement les tests des ajouts récents (catalogue de graphiques, libellés
temps réel de l’agent et parseur JSONL/NDJSON) :

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_new_features -v
```

Les limites d’isolation et les dépendances à l’identité applicative sont décrites dans
`backend/execution/README.md` et `backend/security/README.md`.
