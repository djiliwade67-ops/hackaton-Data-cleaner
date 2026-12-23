# Utiliser DataCoach

DataCleaner aide à comprendre un fichier de données en français simple. Le parcours est : charger un fichier, demander un diagnostic, nettoyer si souhaité, puis poser une question sur les données.

Les fichiers doivent se trouver dans le dossier data/ du projet. Le chat actuel ne propose pas de bouton de téléversement. Le chargement par nom de fichier dépend de la fonction charger_fichier(chemin) du module nettoyeur.py.

Le nettoyage est fait en mémoire. L'original sur disque reste intact. L'agent ne prétend pas exporter un résultat.

Exemples : « Charge data/02_ventes.csv », « Fais le diagnostic », « Nettoie le fichier », « Quel est le montant total des ventes ? »
