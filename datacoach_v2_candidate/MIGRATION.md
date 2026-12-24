# Migration V1 vers V2

1. Garder la V1 intacte pendant la construction du nouveau backend.
2. Reprendre seulement les modules de parsing, calcul ou visualisation dont les
   comportements et dépendances ont été audités; les placer sous
   `backend/validated/datacoach_core/`.
3. Créer des tests V2 autour du contrat et des modules transférés avant de
   supprimer ou remplacer une implémentation V1.
4. Remplacer les sessions en mémoire par des références persistantes projet,
   dataset et version fournies par `backend/storage/`.
5. Raccorder les capacités de l’orchestrateur aux routes API, puis construire
   le workspace frontend.

Les anciens fichiers à la racine de `E:\test` ne sont pas déplacés ou supprimés
par cette migration. La nouvelle application est isolée dans `datacoach_v2/`.
