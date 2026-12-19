# DataCoach · Essai sur Kaggle

3/3 parcours import, rapport et export cohérents en nombre de lignes. 19/19 réponses chiffrées correctes, 0 incorrectes, 0 sans calcul, 0 autres cas.

Mode local, sans fournisseur distant. Chaque question démarre sans historique. Les références sont calculées séparément avec le module CSV de Python sur les fichiers originaux. Le contrôle vérifie aussi la présence de cm pour les longueurs et largeurs. Il porte sur les réponses numériques simples, pas sur la pertinence des recommandations. Une réponse sans calcul peut être une demande de précision légitime.

Pour reproduire le test, placer chaque archive dans `tests/kaggle-data/<auteur>.zip` puis exécuter `python tests/kaggle_eval.py`.

## [uciml/iris](https://www.kaggle.com/datasets/uciml/iris/versions/2)

CC0 · Iris.csv · 150 lignes · import en 0.07 s

Empreinte SHA-256 du CSV `600ac44f23c2e6e0ae37daac8ceb2baba4df963efa580eb31b3b576b28e34c55`

**Première question du rapport** — Quelles espèces sont représentées ?

150 observations pour 3 espèces renseignées.

Secteur proposé — Botanique · mesures par espèce. 150 lignes analysées et 150 exportées.

Contrôles signalés — 1. sepallengthcm 150/150, sepalwidthcm 150/150, petallengthcm 150/150, petalwidthcm 150/150

| Question | Référence CSV | Résultat lu | Verdict |
|---|---:|---:|---|
| Combien de lignes ? | 150 | 150.0 | Correct |
| Quelle est la moyenne de SepalLengthCm ? | 5.843333333 | 5.843333333 | Correct |
| Quelle est la longueur moyenne des sépales en cm ? | 5.843333333 | 5.843333333 | Correct |
| Quelle est la médiane de PetalWidthCm ? | 1.3 | 1.3 | Correct |
| Quel est le maximum de PetalLengthCm pour Iris-setosa ? | 1.9 | 1.9 | Correct |
| Combien de lignes pour Iris-virginica ? | 50 | 50.0 | Correct |

## [kyanyoga/sample-sales-data](https://www.kaggle.com/datasets/kyanyoga/sample-sales-data/versions/1)

CC0 · sales_data_sample.csv · 2823 lignes · import en 0.64 s

Empreinte SHA-256 du CSV `6a20c7e5ce9d8a2d196f8247b6d92c1e2dc8716c5c135d737cd2465e801ca7c1`

Le fichier distingue 307 commandes pour 2823 lignes. ORDERNUMBER est un identifiant. Les commandes peuvent comporter plusieurs articles.

**Première question du rapport** — Quel montant faut-il vérifier avant de publier le total ?

60 lignes annulées dans le fichier. Ce total ne mesure pas les encaissements.

Secteur proposé — Commerce · ventes. 2823 lignes analysées et 2823 exportées.

Contrôles signalés — 1. quantite 2823/2823, prix_unitaire 2823/2823, montant_total 2823/2823, msrp 2823/2823, date_commande 2823/2823

| Question | Référence CSV | Résultat lu | Verdict |
|---|---:|---:|---|
| Combien de lignes ? | 2823 | 2823.0 | Correct |
| Quelle est la somme de SALES ? | 10032628.85 | 10032628.85 | Correct |
| Quel est le total des ventes ? | 10032628.85 | 10032628.85 | Correct |
| Quelle est la moyenne de PRICEEACH ? | 83.6585441 | 83.6585441 | Correct |
| Quelle est la somme de SALES pour France ? | 1110916.52 | 1110916.52 | Correct |
| Combien de lignes pour Paris ? | 70 | 70.0 | Correct |
| Combien de lignes pour la ville de VilleInexistante ? | 0 | 0.0 | Correct |

## [shivamb/netflix-shows](https://www.kaggle.com/datasets/shivamb/netflix-shows/versions/5)

CC0 · netflix_titles.csv · 8807 lignes · import en 1.65 s

Empreinte SHA-256 du CSV `df1f4ad2027a5a14c3a33932ef0d4054565ff88adf92b7f263601b70fdc6f3f3`

Dates d’ajout lisibles indépendamment — 8797. Reconnues par DataCoach — 8797. Le CSV utilise des noms de mois anglais. Les questions sur release_year sont vérifiées séparément.

**Première question du rapport** — Comment se compose le catalogue ?

8807 entrées. Les sorties renseignées vont de 1925 à 2021.

Secteur proposé — Audiovisuel · catalogue. 8807 lignes analysées et 8807 exportées.

Contrôles signalés — 1. release_year 8807/8807, date_added 8797/8807

| Question | Référence CSV | Résultat lu | Verdict |
|---|---:|---:|---|
| Combien de lignes ? | 8807 | 8807.0 | Correct |
| Combien de lignes pour Movie ? | 6131 | 6131.0 | Correct |
| Combien de lignes pour TV Show ? | 2676 | 2676.0 | Correct |
| Combien de lignes pour les films ? | 6131 | 6131.0 | Correct |
| Quelle est la médiane de release_year ? | 2017 | 2017.0 | Correct |
| Quelle est la plus ancienne année de sortie ? | 1925 | 1925.0 | Correct |
