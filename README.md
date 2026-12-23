# DataCoach V2

Le dossier [`datacoach_v2/`](datacoach_v2/) contient l’architecture de travail pour la deuxième version, alignée sur `message.txt`.

Les briques réutilisables de préparation et de calcul de la V1 sont isolées dans `datacoach_v2/backend/validated/datacoach_core/`. Les exemples, les fixtures de parsing et les références métier ont été copiés dans la V2. Les anciens fichiers de l’application et son interface ont été retirés après validation ; le détail est dans `datacoach_v2/MIGRATION.md`.

Les modules de l’agent central, de l’exécution isolée, du stockage de projet et de l’interface V2 restent à coder par l’équipe. Consulter `datacoach_v2/MIGRATION.md` pour le tri effectué.
