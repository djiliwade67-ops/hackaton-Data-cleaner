# API du workspace

`app.py` assemble le premier parcours data et expose `create_app` ainsi que
l’instance ASGI `app`. Le parcours implémenté couvre l’authentification bearer,
la création et la liste des projets, l’import CSV/TSV/XLSX/XLS, l’aperçu des
feuilles Excel, la liste des versions, l’inspection, le profil persisté, la
préparation, le contenu normalisé et la source originale.

L’import conserve les octets originaux et une représentation CSV canonique
distincte. Les deux empreintes sont renvoyées; une inspection sans échantillons
est persistée avec la référence exacte projet/dataset/version. Les accès aux
projets et versions sont vérifiés côté API.

La préparation `trim_text` / `remove_exact_duplicates` crée une version enfant
avec acteur, heure, comptes et paramètres consignés.

La session cookie HttpOnly authentifie le WebSocket de même origine. Les routes
`POST /api/agent/chat` et `WS /api/agent/workspace` sont raccordées à
l’orchestrateur. Le navigateur exécute les calculs Python/SQL et renvoie les
résultats par le broker; le serveur conserve la mémoire et les preuves. Le
fournisseur et le modèle se configurent avec `DATACOACH_PROVIDER`,
`DATACOACH_MODEL` et la clé correspondante, par exemple `GEMINI_API_KEY`.
JSON/Parquet et les documents TXT/PDF ne sont pas encore pris en charge à
l’import.
