# Workspace V2

L’interface de démarrage est servie à `/workspace`. Elle permet de créer et
choisir un projet, importer un CSV/TSV/XLSX/XLS, choisir une feuille Excel,
demander une inspection et envoyer une question à l’agent. Le jeton d’accès est fourni à la session API en mémoire
uniquement; il n’est pas écrit dans `localStorage` ni dans un cookie frontend.
Le bouton de déconnexion ferme le WebSocket et libère cette session en mémoire.
Le workspace reprend la police SG, les couleurs, le thème clair/sombre et les
cartes de la V1 fournie sous `E:/test/static`.
Les réponses sont présentées en texte lisible; les preuves, sorties structurées
et extraits du code sont consultables, et les graphiques validés sont rendus en
SVG local. L’alignement visuel précis avec la V1 sera ajusté après comparaison
avec son dossier frontend.

`workspace/api_client.js` expose création/liste des projets, import/liste des
datasets, téléchargement du CSV canonique autorisé et ouverture WebSocket. `workspace_runtime.js`
assemble ce transport avec Pyodide, DuckDB-WASM et `BrowserExecutionClient`.

Le sélecteur de source distingue les versions source et préparées. Le bouton
« Profil et qualité » ouvre le profil sans lancer d’analyse; les actions de
préparation demandent confirmation puis sélectionnent la nouvelle version.
Les clés des fournisseurs restent dans le backend; l’interface ne lance pas le
code généré sur le serveur.

L’appelant fournit la session d’application à `WorkspaceApiClient`; aucun token
n’est enregistré dans ce module. Le serveur candidate attend un bearer HTTP et
un cookie `datacoach_session` pour le WebSocket. L’émission du cookie doit venir
du véritable système d’identité.

Le contrôle local des deux moteurs est disponible à
`/frontend/workspace/runtime_smoke.html`; il calcule une moyenne de fixture avec
Pyodide puis DuckDB-WASM et affiche PASS/FAIL. L’API locale sert `/frontend/` et
`/vendor/` depuis cette origine.
