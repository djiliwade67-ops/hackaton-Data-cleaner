# DataCoach

Assistant d’analyse de données et d’aide à la décision (CSV, XLSX, XLS) avec calculs locaux déterministes en Python et interface web FastAPI.

## Architecture

- `app.py` : lanceur local (`http://127.0.0.1:8000`).
- `server.py` : API FastAPI (`/api/statut`, `/api/exemples`, `/api/import`, `/api/rapport`, `/api/chat`, `/api/mapping`, `/api/analyse`, `/api/export`, `/api/fichier`).
- `agent.py` : orchestrateur de conversation (outils Python en mode IA via Groq/Ollama, ou repli local déterministe).
- `datacoach/` : moteur d’ingestion, nettoyage, détection de schéma/devises, KPI décisionnels, rapport et outils bornés.
- `static/` : interface web (chat plein écran et latéral, tableau de bord, graphiques SVG, audit qualité, export CSV).
- `data/` : jeux de données d’exemple (`01_clients.csv` à `05_commandes.csv` et `wfp_food_prices_sen.csv`).
- `tests/` : tests unitaires, d’intégration API, de régression et parcours JavaScript bout-en-bout.

*(Les anciens prototypes et tests racine ont été conservés dans `_archive/`.)*

## Installation et lancement

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.exemple .env   # optionnel : sans .env ou avec FOURNISSEUR=local, tout tourne en local
.\venv\Scripts\python.exe app.py
```

Ouvrez ensuite `http://127.0.0.1:8000`.

### Mode IA (optionnel)

- **Groq** : définir `FOURNISSEUR=groq`, `MODELE=openai/gpt-oss-20b` et `GROQ_API_KEY=...` dans `.env`.
- **Ollama** (hors ligne) : installer Ollama, lancer `ollama pull qwen2.5:3b`, puis définir `FOURNISSEUR=ollama` et `MODELE=qwen2.5:3b`.
- **Mode local** (par défaut sans clé) : aucun appel réseau, réponses déterministes fondées uniquement sur les calculs Python.

## Tests

```powershell
$env:PYTHON_DOTENV_DISABLED = "1"
$env:FOURNISSEUR = "local"
.\venv\Scripts\python.exe -m unittest discover -s tests -v
.\venv\Scripts\python.exe tests/run_frontend.py
```

## Notes

- Les fichiers importés ne sont jamais modifiés à la source ; l’export CSV neutralise les formules Excel.
- Ne jamais commiter `.env` ni de données personnelles réelles.
