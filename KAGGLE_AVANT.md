# DataCoach · Essai sur Kaggle

3/3 parcours import, rapport et export cohérents en nombre de lignes. 14/19 réponses chiffrées correctes, 0 incorrectes, 5 sans calcul, 0 autres cas.

Mode local, sans fournisseur distant. Chaque question démarre sans historique. Les références sont calculées séparément avec le module CSV de Python sur les fichiers originaux. Le contrôle automatique porte sur les réponses numériques simples, pas sur la pertinence des recommandations. Une réponse sans calcul peut être une demande de précision légitime.

Pour reproduire le test, placer chaque archive dans `tests/kaggle-data/<auteur>.zip` puis exécuter `python tests/kaggle_eval.py`.

## [uciml/iris](https://www.kaggle.com/datasets/uciml/iris/versions/2)

CC0 · Iris.csv · 150 lignes · import en 0.10 s

Empreinte SHA-256 du CSV `600ac44f23c2e6e0ae37daac8ceb2baba4df963efa580eb31b3b576b28e34c55`

**Première question du rapport** — Que changerait le retrait des doublons possibles ?

Le fichier nettoyé contient 150 lignes. Il en resterait 147 après retrait des répétitions possibles.

Secteur proposé — Exploration adaptative · secteur à confirmer. 150 lignes analysées et 150 exportées.

Contrôles signalés — 1. sepallengthcm 150/150, sepalwidthcm 150/150, petallengthcm 150/150, petalwidthcm 150/150

| Question | Référence CSV | Résultat lu | Verdict |
|---|---:|---:|---|
| Combien de lignes ? | 150 | 150.0 | Correct |
| Quelle est la moyenne de SepalLengthCm ? | 5.843333333 | 5.843333333 | Correct |
| Quelle est la longueur moyenne des sépales en cm ? | 5.843333333 | — | Sans calcul |
| Quelle est la médiane de PetalWidthCm ? | 1.3 | 1.3 | Correct |
| Quel est le maximum de PetalLengthCm pour Iris-setosa ? | 1.9 | 1.9 | Correct |
| Combien de lignes pour Iris-virginica ? | 50 | 50.0 | Correct |

## [kyanyoga/sample-sales-data](https://www.kaggle.com/datasets/kyanyoga/sample-sales-data/versions/1)

CC0 · sales_data_sample.csv · 2823 lignes · import en 0.85 s

Empreinte SHA-256 du CSV `6a20c7e5ce9d8a2d196f8247b6d92c1e2dc8716c5c135d737cd2465e801ca7c1`

Le fichier distingue 307 commandes pour 2823 lignes. ORDERNUMBER est un identifiant. Vérifier toute recommandation fondée sur sa valeur numérique.

**Première question du rapport** — Comment varie « ordernumber » selon « statut » ?

La valeur du milieu est de 10 423 pour « in process » (41 relevés) et de 10 250,5 pour « cancelled » (60 relevés).

Secteur proposé — Exploration adaptative · secteur à confirmer. 2823 lignes analysées et 2823 exportées.

Contrôles signalés — 0. ordernumber 2823/2823, quantityordered 2823/2823, priceeach 2823/2823, orderlinenumber 2823/2823, sales 2823/2823, msrp 2823/2823

| Question | Référence CSV | Résultat lu | Verdict |
|---|---:|---:|---|
| Combien de lignes ? | 2823 | 2823.0 | Correct |
| Quelle est la somme de SALES ? | 10032628.85 | 10032628.85 | Correct |
| Quel est le total des ventes ? | 10032628.85 | 10032628.85 | Correct |
| Quelle est la moyenne de PRICEEACH ? | 83.6585441 | 83.6585441 | Correct |
| Quelle est la somme de SALES pour France ? | 1110916.52 | 1110916.52 | Correct |
| Combien de lignes pour Paris ? | 70 | 70.0 | Correct |
| Combien de lignes pour la ville de VilleInexistante ? | 0 | — | Sans calcul |

## [shivamb/netflix-shows](https://www.kaggle.com/datasets/shivamb/netflix-shows/versions/5)

CC0 · netflix_titles.csv · 8807 lignes · import en 1.55 s

Empreinte SHA-256 du CSV `df1f4ad2027a5a14c3a33932ef0d4054565ff88adf92b7f263601b70fdc6f3f3`

Dates d’ajout lisibles indépendamment — 8797. Reconnues par DataCoach — 0. Le CSV utilise des noms de mois anglais. La colonne release_year est exclue des mesures par la règle sur year.

**Première question du rapport** — Que peut-on conclure de ces données ?

Les en-têtes ne permettent pas d'identifier une mesure métier fiable.

Secteur proposé — Non déterminé. 8807 lignes analysées et 8807 exportées.

Contrôles signalés — 2. date_added 0/8807

| Question | Référence CSV | Résultat lu | Verdict |
|---|---:|---:|---|
| Combien de lignes ? | 8807 | 8807.0 | Correct |
| Combien de lignes pour Movie ? | 6131 | 6131.0 | Correct |
| Combien de lignes pour TV Show ? | 2676 | 2676.0 | Correct |
| Combien de lignes pour les films ? | 6131 | — | Sans calcul |
| Quelle est la médiane de release_year ? | 2017 | — | Sans calcul |
| Quelle est la plus ancienne année de sortie ? | 1925 | — | Sans calcul |
