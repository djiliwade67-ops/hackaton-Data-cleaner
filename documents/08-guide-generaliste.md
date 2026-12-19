# Analyse généraliste

## Partir du tableau actif

Chaque fichier possède ses propres colonnes. Décrire leurs types, valeurs manquantes et cardinalités avant de choisir une analyse. Un identifiant sert à compter des entités distinctes et ne doit pas être additionné. Une colonne numérique peut représenter une catégorie, comme une classe.

Le point d’entrée Python `outils.charger_tableau` accepte un chemin ou un flux CSV ou Excel et une feuille Excel. Installer les dépendances avec `python -m pip install -r requirements-excel.txt`.

## Construire un plan

Choisir les colonnes réellement présentes. Préciser les mesures, opérations, groupes, filtres et périodes. Une proportion exige une modalité au numérateur et un dénominateur défini. Une moyenne doit exclure les valeurs manquantes et signaler son effectif lorsque celui-ci est utile.

## Comparer et interpréter

Comparer des groupes sur la même mesure et des périodes de couverture comparable. Un écart ou une corrélation décrit une association observée. Les causes demandent des éléments supplémentaires. Une base nulle ne permet pas de calculer une variation relative classique.

## Calculs dérivés

Une différence, un produit ou un ratio peuvent être calculés à partir de colonnes numériques compatibles. Vérifier les unités et les dénominateurs. Si le sens des colonnes reste incertain, demander une précision.

## Limites

Les noms et types ne suffisent pas toujours à identifier le sens métier. Éviter de supposer une devise, une unité, une population ou un événement. Les fiches commerciales sont des références facultatives pour les questions commerciales.
