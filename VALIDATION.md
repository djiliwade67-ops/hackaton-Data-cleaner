# DataCoach 2.1.0 — Contrôle de stabilisation

## Périmètre

Conservation du frontend V5 et des analyses historiques. Correction de la limite structurelle des profils fixes : plan adaptatif validé, calculs locaux.

## Corrections vérifiées

| Problème constaté | Correction | Vérification |
|---|---|---|
| Le scénario du tableau de bord n'était pas celui du CSV exporté | L'export utilise le scénario actif | Montant et nombre de lignes identiques au rapport pour les deux scénarios |
| CSV irrégulier à points-virgules accepté comme une seule colonne | Validation des séparateurs, lignes irrégulières et guillemets | Rejet des exemples incorrects |
| Contexte du modèle potentiellement obsolète après correction du secteur ou scénario | Seuls les messages du contexte actif sont transmis, historique visible conservé | Parcours JavaScript et appel HTTP inspecté |
| Mise à jour simultanée et réinitialisation | Verrouillage des commandes pendant les opérations et restauration de l'état en cas d'échec | Parcours JavaScript |
| Statut de secteur automatique confondu avec le secteur sélectionné | Détection et sélection distinctes dans le contrat JSON | Changement de secteur et libellé testés |
| Valeur manquante représentée par zéro dans la sensibilité | Valeurs inconnues nulles, graphique omis lorsque non calculable | Régression dédiée |
| Questions suggérées non couvertes en mode local | Réponse basée sur les preuves ou synthèse métier disponible | Questions des cinq exemples |
| Réponse modèle invalide pouvait casser le chat | Retour au mode local explicite | Fournisseur simulé |
| Affichage sur petits écrans et impression | Corrections CSS ciblées, sans nouveau design | Syntaxe vérifiée; rendu réel à confirmer |

| Un CSV de ventes sans total ne déclenchait pas de KPI | Détection par produit, quantité et prix; calcul brut documenté et série journalière adaptée | Nouveau schéma testé, montant identique dans le tableau de bord, le rapport, les outils et l'export |

## Validation de la généralisation (2.1.0)

| Données fictives inédites | Résultat calculé |
|---|---|
| Agriculture | 100 unités source d'écart de rendement médian entre deux cultures |
| Transport | 30 unités source d'écart d'attente médiane entre deux routes |
| Éducation | Ratio pondéré conditionnel de 65,83 % (79 / 120), plan IA simulé |
| Capteurs | Association de rangs de 1 sur douze paires, sans causalité |
| Identifiants / schéma ambigu | Aucun KPI inventé |
| Fournisseur indisponible | Rapport local conservé |
| Plan invalide | Opérations inconnues et colonnes interdites ignorées |

Le plan IA est validé et conservé en session. Les chiffres proviennent uniquement
des calculs Python. Le scénario, le rapport et la conversation réutilisent les
mêmes données. Le test JavaScript inclut un import agricole non spécialisé.
Les quatre fichiers fictifs sont disponibles dans `tests/fixtures/`.

## Tests exécutés

- 50 tests Python réussis (calculs, import CSV/XLSX, scénarios, export, API,
  mapping, contrôles qualité et modèle simulé).
- 90 combinaisons incluses dans le test des rapports : 5 exemples × 9 choix
  de secteur (auto + 8 profils) × 2 scénarios.
- Parcours JavaScript exécuté avec Node sur le DOM simulé et le vrai serveur
  HTTP FastAPI : exemple, chargement, dashboard, scénario, chat latéral et
  plein écran, rapport, qualité, export, mapping, thème, réinitialisation,
  import incorrect puis import correct.
- Vérification syntaxique des modules JavaScript.
- Archive ZIP vérifiée.

## Limites explicitement non validées

- Chromium réel, mise en page desktop/mobile et impression PDF : le navigateur
  distant ne peut pas joindre le serveur local; le binaire Chromium Playwright
  n'est pas installé. Le script de recette est inclus pour le poste de l'équipe.
- Appels réels Groq/Ollama : aucun fournisseur réel ni clé utilisés; protocole
  d'appels d'outils et fallback testés par simulation. Le mode local est testé.
- Classeur XLS réel : le lecteur est présent; un XLS corrompu est rejeté, mais
  le test de classeur valide porte sur XLSX.
- Les tests ne constituent pas une garantie d'absence de défaut dans toutes
  les données possibles. Les règles métiers et la représentativité restent
  à confirmer pour les fichiers réels.

## Lancement

Décompresser le ZIP. Dans DataCoach_Stable_2_1_0 :

```powershell
python -m venv .venv
.venv\\Scripts\\python.exe -m pip install -r requirements.txt
.venv\\Scripts\\python.exe app.py
```

Les commandes de recette sont dans README.md. La connexion IA est facultative.

## 2.2.0 — Validation du chat générique

Régression sur le scénario de marché simulé (28 dates + deux minima ex æquo,
catégorie multilingue, autre produit moins cher exclu). Vérifications sur
capteurs, transport, éducation, recherche de catégorie, catégorie inconnue,
filtres numériques et dates, distincts, devises et refus de champ personnel.
Simulation du fournisseur IA : réponse initiale sans outil, relance obligatoire,
calcul effectif de la moyenne et réponse. Le fournisseur réel n'a pas été appelé.
Le fichier WFP réel n'a pas été fourni : les données du test sont fictives.

## 2.3.0 — KPI décisionnels et graphiques

Tests sur données fictives inédites : HHI/CR4/Pareto, IQR/boxplot, variation
temporelle avec période manquante, corrélation/nuage agrégé, Cramér/heatmap,
ratios pondérés avec filtres, cible explicite, rejet des unités mélangées,
sélection sur objectif, réponse enrichie locale et composition multi-outils
par fournisseur simulé. Le modèle externe et le fichier WFP réel n'ont pas
été testés en conditions réelles.

Résultat final : 66 tests Python réussis, parcours JavaScript + API HTTP réussi.
Le test navigateur graphique n'a pas pu démarrer (binaire Chromium absent);
le rendu des graphiques a été contrôlé via la structure DOM et les données.
