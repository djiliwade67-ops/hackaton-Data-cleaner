# Protection des données personnelles

## Protection ajoutée pour l’agent

Avant chaque appel à un fournisseur IA, DataCoach applique un filtre local aux
messages, à l’historique de conversation, aux profils et aux résultats d’outils.
Le filtre :

- repère les colonnes identifiantes personnelles (nom, prénom, courriel,
  téléphone, adresse, identifiants de personne/compte ou de pièce tels que
  `client_id`, `user_id`, `customer_id`, sans masquer à tort les identifiants
  de référence publics comme `market_id` ou `commodity_id`) ;
- remplace les valeurs trouvées par des pseudonymes stables (la même valeur
  reçoit le même pseudonyme dans le dataset) ;
- pseudonymise les valeurs des colonnes identifiantes dans les résultats
  structurés transmis au modèle ;
- masque aussi les courriels et des motifs courants de numéros de téléphone
  (9+ chiffres pour éviter de confondre les montants en FCFA) et de carte ;
- laisse l’analyse continuer et affiche un avertissement si le fichier ne peut
  pas être entièrement vérifié ou contient beaucoup de valeurs à masquer ;
- enregistre la question masquée dans l’historique local.

Les analyses du tableau sont exécutées localement dans le navigateur. Le filtre
vise les messages transmis au fournisseur IA ; il ne chiffre pas le fichier
stocké sur l’ordinateur et ne remplace pas l’authentification, HTTPS ou les
contrôles d’accès.

Les pseudonymes permettent au modèle de reconnaître que deux valeurs masquées
sont identiques, sans connaître leur véritable contenu. Une analyse locale peut
donc repérer les répétitions et doublons tout en gardant les noms originaux
dans le fichier local.

## Limites à expliquer

La détection automatique dépend des noms de colonnes et de motifs connus. Elle
peut manquer une colonne personnelle appelée autrement ou une donnée sensible
incluse dans un texte libre. Elle peut aussi masquer certains nombres utiles.
Pour des données réelles, vérifier les colonnes détectées et tester avec des
données fictives avant d’activer l’analyse. Ne pas présenter cette protection
comme une garantie d’anonymisation complète. Si une vérification échoue, l’agent
ne bloque pas l’appel : il affiche un avertissement et ne masque que les motifs
qu’il sait reconnaître.

## Démonstration pour le jury

1. Créer un CSV fictif avec `nom`, `email` et une colonne d’analyse.
2. Lancer l’application et poser une question qui mentionne une valeur fictive.
3. Montrer dans la réponse que les identifiants sont remplacés par des marqueurs.
4. Présenter le code de `backend/security/privacy.py` et ce document.

Ne pas utiliser de vrais noms, numéros ou dossiers personnels pour la
démonstration.
