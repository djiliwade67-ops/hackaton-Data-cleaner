# Exécuteurs navigateur Python et SQL

`BrowserExecutionClient` reçoit les tâches `execution.requested` sur un
transport bidirectionnel, récupère le CSV par référence projet/dataset/version,
puis appelle `PyodideRunner` ou `SqlRunner`. Il renvoie `execution.completed` avec le même
identifiant, le code, son SHA-256, les résultats, filtres, exclusions, durée et
limites de ressources.

Le branchement SQL utilise `new DuckDbWasmSessionFactory().createSession()`
comme fonction `createSession` de `SqlRunner`. Les URLs d’actifs peuvent être
configurées si le serveur les place ailleurs.

## Actifs locaux

Servir la distribution officielle Pyodide **314.0.8** depuis :

```text
frontend/vendor/pyodide/314.0.8/full/
```

Le dossier doit contenir les fichiers de runtime, lockfile et wheels nécessaires
à `numpy`, `pandas`, `scipy`, `matplotlib` et `seaborn`. Matplotlib et Seaborn sont
chargés depuis ces actifs locaux, sans installer de paquet à l’exécution. Ces actifs ne sont pas inclus dans le dépôt de
travail. Le runner échoue si le runtime n’est pas disponible; il ne télécharge
pas de code d’exécution au moment de l’analyse.

## Limites

Le code d’analyse ne peut pas utiliser `import`, `open`, les introspections
Python dunder, ni le pont JS de Pyodide. Le worker est arrêté après 20 secondes
par défaut; la mémoire WASM, les entrées et les sorties sont bornées. Les
résultats de table sont limités à 500 lignes/100 colonnes. Les boucles Python ne
sont pas autorisées dans le sous-ensemble AST initial.

SQL passe par `SqlRunner` et une session DuckDB-WASM dédiée. Une requête
`SELECT`/`WITH` est permise; les fonctions de lecture de fichiers, DDL, DML,
réseau, extensions et commandes de configuration sont refusées. Le dataset est
chargé par le code de confiance dans la table `dataset`, les filtres sont
appliqués avant la requête et l’accès externe DuckDB est désactivé ensuite.
La session est arrêtée au délai maximal.

Le serveur contrôle la référence, le code retourné, son hash et les filtres,
mais un navigateur contrôlé par son utilisateur peut falsifier les résultats.
Ce mode protège les secrets serveur et le système de fichiers contre le code
d’analyse; il ne constitue pas une attestation cryptographique du calcul.

Les graphiques simples utilisent `chart_type`, `title`, `x_label`, `y_label`,
`unit` et des points `{x, y}`. Les figures Matplotlib/Seaborn sont capturées en
SVG dans le worker, puis filtrées par une liste d’éléments et d’attributs SVG sûrs
avant affichage. Le schéma Pydantic côté backend valide le conteneur des graphiques.
Le renderer est dans
`frontend/visualization/chart_renderer.js` et les styles dans `chart.css`.

Les runners traitent CSV pour le moment. Les actifs Pyodide 314.0.8 et
DuckDB-WASM 1.32.0 sont servis depuis `frontend/vendor/`.
La persistance/traçabilité serveur n’est pas encore raccordée.
