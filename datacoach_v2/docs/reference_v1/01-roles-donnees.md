# Rôles des données

## Niveau de détail

Une ligne peut représenter une vente, une ligne de commande, un client ou un produit. Le nombre de lignes ne correspond au nombre de transactions que si une transaction occupe une ligne. Vérifier la présence d’un identifiant et ses répétitions avant de compter des transactions distinctes.

## Mesure et dimension

Une mesure est une valeur calculable, par exemple un montant ou une quantité. Une dimension sert à répartir les mesures, par exemple produit, région ou catégorie. Un identifiant désigne une entité et ne doit pas être additionné. Une date permet de définir une période.

## Relations

Une quantité multipliée par un prix unitaire peut expliquer un montant si les unités sont compatibles. Remises, taxes et retours peuvent créer des écarts. Vérifier les colonnes disponibles avant de supposer cette relation.

## Unités

Une colonne de montant peut contenir du texte avec FCFA et des séparateurs. Vérifier la conversion et les valeurs ambiguës. Ne pas supposer une devise pour une colonne dont l’unité est inconnue. Un zéro observé et une cellule vide ont des sens différents.
