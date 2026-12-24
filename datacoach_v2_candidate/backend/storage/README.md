# Stockage V2

`SQLiteStore` fournit un stockage persistant léger pour projets, membres, CSV,
versions, mémoire analytique et opérations. Il active les clés étrangères, WAL,
un délai d’attente sur verrou, des requêtes paramétrées et des écritures
transactionnelles. Le chemin de la base vient de
`DATACOACH_DATABASE_PATH`; le contenu CSV est stocké en BLOB.

L’interface reste remplaçable si le travail du collègue retient un autre moteur.
Prévoir sauvegardes, chiffrement disque/volume, migrations de schéma, rétention
et une base serveur si le déploiement est multi-instance. Ce candidat ne chiffre
pas la base SQLite lui-même.
