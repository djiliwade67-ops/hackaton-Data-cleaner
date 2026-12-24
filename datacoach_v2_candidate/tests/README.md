# Tests V2 — smoke API candidate

Depuis la racine `datacoach_v2_candidate/`, exécuter :

```powershell
python -m unittest discover -s tests -v
```

`test_api_smoke.py` couvre import CSV, profilage, téléchargement avec
autorisation, refus d’un autre utilisateur, cookie/origine WebSocket, redirection
vers `/docs`, schéma bearer OpenAPI et parcours agent complet avec passerelle
modèle et résultat worker simulés. Il utilise une base temporaire et des jetons
synthétiques; aucune clé fournisseur ni ligne réelle n’est nécessaire.

Les tests navigateur Pyodide/DuckDB-WASM nécessitent encore les actifs locaux
documentés sous `frontend/vendor/`.
