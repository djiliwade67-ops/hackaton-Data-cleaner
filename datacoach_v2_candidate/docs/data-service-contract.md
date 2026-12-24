# Contrat d’interface données ↔ service d’analyse

Ce contrat appartient au périmètre données/workspace. Il fixe les références
stables et les métadonnées que le service d’analyse peut recevoir. Il ne décrit
pas l’orchestration ni l’exécution interne du service.

## Référence de dataset

Chaque appel lié aux données porte les trois identifiants suivants :

- `project_id` : projet autorisé;
- `dataset_id` : dataset logique;
- `version_id` : version immuable exacte.

Le service utilise cette référence comme contexte de l’appel. Elle ne donne pas
un accès direct aux tables internes, aux fichiers bruts ou aux secrets.

## Demande d’inspection

Une demande d’inspection contient `ref`, `include_samples` et `sample_limit`.
Par défaut, les exemples sont désactivés et la limite maximale est de 10 lignes.
Le module data retourne :

- la même `ref`;
- le schéma, avec nom physique, type observé et nullabilité;
- le profil agrégé par nom de colonne;
- la carte sémantique avec rôle suggéré, type, méthode, confiance et raison;
- les exemples uniquement si la demande les autorise;
- un indicateur de troncature.

Une suggestion sémantique reste une hypothèse. Le service ne doit pas la traiter
comme un fait validé par l’utilisateur.

## Accès aux données pour une analyse

Pour une analyse, le service reçoit la référence versionnée et le contexte
autorisé par l’API. Si l’analyse a besoin de lignes, l’accès passe par le canal
contrôlé prévu par l’intégration. Le service ne reçoit ni chemin de fichier ni
secret de stockage.

Chaque demande et réponse d’analyse doit conserver la même référence. Le
résultat, son statut, son erreur éventuelle, sa provenance et ses artefacts sont
persistés côté workspace sous cette référence exacte.

## Propriétaires

- `backend/data/contracts.py` : référence dataset et contrat d’inspection;
- `backend/data/inspector.py` : production du profil et de la carte;
- `backend/api/app.py` : authentification, autorisation et transport HTTP;
- le module agent : contrats d’exécution et détails internes de son service.

Les modules data ne définissent pas les contrats internes d’exécution. Le
module agent peut réexporter la référence dataset et la demande d’inspection
depuis `backend.data.contracts` s’il souhaite les utiliser dans ses propres
contrats.
