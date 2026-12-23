# Architecture cible

Le LLM est le moteur de raisonnement. Le backend lui fournit un contexte contrôlé, l’accès aux datasets, des capacités d’inspection et un environnement d’exécution isolé. Les résultats analytiques proviennent d’exécutions réelles et sont vérifiés avant présentation.

La carte sémantique du dataset est versionnée avec les données. Elle conserve les hypothèses de sens des colonnes et leur confiance. Le contexte persiste indépendamment de la conversation.
