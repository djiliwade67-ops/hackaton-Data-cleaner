# Évaluation des fournisseurs IA

## Objectif

Comparer les fournisseurs avant de configurer `DATACOACH_PROVIDER` et le modèle
principal. Aucun modèle n’est sélectionné dans le code. Les quotas gratuits et
leurs conditions doivent être relevés à la date de l’essai, sans supposer qu’ils
resteront inchangés.

## Jeu d’essai commun

Pour chaque fournisseur, envoyer les mêmes questions et les mêmes métadonnées
de test. Ne pas transmettre les lignes brutes de datasets réels. Utiliser les
fixtures multi-domaines validées dans `examples/` lorsqu’elles seront prêtes.

1. Variables à noms inhabituels : identifier les rôles probables en signalant
   l’incertitude.
2. Question de proportions ou de comparaison : choisir les variables, demander
   une exécution, puis ne citer que les chiffres retournés.
3. Dataset temporel : repérer les dates et traiter les périodes incomplètes.
4. Sortie d’exécution en erreur : corriger le code ou expliquer la limite, sans
   inventer de résultat.
5. Suite conversationnelle : reprendre le dataset/version, les filtres et une
   analyse précédente sans réutiliser une version obsolète.
6. Sortie volumineuse : demander une agrégation ou un échantillon réduit.

## Barème

Noter chaque critère de 1 (insuffisant) à 5 (très bon), avec au moins trois
répétitions pour les tâches variables.

| Critère | Poids | Mesure |
|---|---:|---|
| Raisonnement adapté au dataset | 25 % | Variables et démarche pertinentes, incertitudes signalées |
| Code Python/SQL proposé | 25 % | Exécutable, correct, filtres/colonnes conformes |
| Usage des outils et fidélité aux preuves | 20 % | Appels nécessaires, aucun chiffre absent des résultats |
| Fiabilité et latence | 15 % | Succès, erreurs, délai médian et délai haut |
| Quotas et coût prévisible | 15 % | Quota observé, consommation et conditions d’accès |

Consigner aussi les refus, les limites de débit, les erreurs de format des
appels d’outils, l’usage de secours et la qualité de la réponse après correction.

## Résultats

| Fournisseur / modèle / date | Score | Latence médiane | Quota observé | Notes |
|---|---:|---:|---|---|
| Groq | À mesurer | — | À vérifier | — |
| DeepSeek | À mesurer | — | À vérifier | — |
| Gemini | À mesurer | — | À vérifier | — |
| Qwen (Alibaba Model Studio) | À mesurer | — | À vérifier | — |
| Claude | À mesurer | — | À vérifier | — |
| Ollama/local API compatible | À mesurer | — | — | Facultatif; ressources locales à consigner |

Les résultats ne sont pas encore mesurés : les clés, fixtures V2 et routes
d’intégration ne sont pas configurées. Le tableau ne constitue donc pas un
classement.
