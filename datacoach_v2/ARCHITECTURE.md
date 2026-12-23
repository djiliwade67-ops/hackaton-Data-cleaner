# DataCoach V2 — architecture de travail

Cette arborescence prépare la V2 décrite dans `message.txt`. Les fichiers marqués « à construire » ne contiennent que leur rôle ; les composants copiés depuis la V1 sont isolés dans `backend/validated/` et ne définissent pas l’architecture de l’agent.

```text
datacoach_v2/
  backend/
    api/                 API des projets, datasets, analyses et rapports.
    agent/               Agent central : contexte, planification, outils polyvalents et fournisseurs.
    data/                Import, profilage, compréhension sémantique et qualité.
    execution/           Environnements isolés Python et SQL avec limites.
    storage/             Projets, versions, opérations et résultats persistants.
    security/            Isolation, permissions, secrets et minimisation des données.
    validated/            Briques V1 sélectionnées, conservées comme moteurs de calcul réutilisables.
  frontend/               Workspace de projets, exploration, conversation et rapports.
  examples/               Jeux d’exemple et fixtures multi-domaines.
  docs/                   Spécifications V2 et références métier de la V1.
  tests/                  Emplacement des tests V2 et régression des composants conservés.
  deployment/             Consignes de développement local et futur déploiement.
```

Flux visé : dataset versionné → profil et carte sémantique → plan de l’agent → exécution contrôlée → vérification → résultat traçable.

Cette préparation ne met pas en œuvre les capacités encore à coder et ne prétend pas fournir un bac à sable sécurisé.
