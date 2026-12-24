# Exécution isolée

Le projet a retenu des runners WASM dans le navigateur. Python utilise Pyodide;
SQL utilise DuckDB-WASM. `backend/execution/` expose le contrat et le broker
éphémère entre l’API et le navigateur. Le calcul avant/après filtre est fait
avant de supprimer la table source de session.

La politique Python n’autorise pas les imports ni le pont JavaScript de Pyodide.
Le code reçoit uniquement `df`, `pd`, `np`, `stats`, `params`, `result` et
`charts`; les constructions Python et méthodes sont vérifiées par AST. Le
worker est détruit au délai maximal, la mémoire WASM est bornée, le dataset
CSV et la sortie ont des limites de taille, et les filtres demandés sont
appliqués et retournés. SQL n’accepte que SELECT/WITH et désactive l’accès
externe après l’import local du dataset.

Le serveur contrôle la référence, le code retourné, son hash et les filtres,
mais un navigateur contrôlé par son utilisateur peut falsifier les résultats.
Ce mode ne fournit pas d’attestation cryptographique du calcul.

Les actifs Pyodide sont servis localement dans
`frontend/vendor/pyodide/314.0.8/full/` et DuckDB-WASM 1.32.0 dans
`frontend/vendor/duckdb/1.32.0/`
(voir le README vendor). Les workers
ne doivent pas permettre au code d’analyse d’importer `js`, d’ouvrir des fichiers
ou d’accéder aux APIs réseau. Il traite actuellement CSV, Python restreint et SQL
en lecture seule. Formats supplémentaires, identité réelle, migrations de
stockage et validation multi-navigateur restent à raccorder. Les routes doivent
contrôler les accès au projet et expirer les tâches en attente.
