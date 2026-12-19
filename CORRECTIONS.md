# DataCoach · Premier lot de corrections

## Interprétation des résultats

- Les outils de somme, de contribution, de comparaison mensuelle, de sensibilité et de ratio pondéré utilisent la même règle d’additivité que les KPI. Cette règle repose sur le nom normalisé de la mesure. Une mesure inconnue peut nécessiter une correction de correspondance.
- Les impayés et les échecs ont des montants distincts. Les montants absents restent inconnus.
- Le classement des produits ignore les catégories anonymisées ou manquantes. Le dénominateur reste le montant total connu. Le calcul de Pareto est suspendu si des groupes sont masqués ou absents.
- Un inventaire avec plusieurs dates de stock reconnues ou des dates incomplètes affiche le nombre de relevés renseignés et suspend le cumul.
- Au-delà de 24 mois observés, les séries de ventes et d’inscriptions passent aux années puis aux périodes pluriannuelles. Les périodes absentes restent absentes.

## Qualité et contexte

Les répétitions avec des identifiants distincts, au moins deux autres champs connus identiques et les mêmes champs absents déclenchent une alerte. Cette alerte seule ne retire aucune ligne.

Les contrôles de couverture examinent les dimensions métier de 2 à 20 modalités et les mesures numériques incomplètes. Les cinq plus grands écarts admissibles sont affichés. Le scénario simulé distingue les anomalies avant simulation des écarts de couverture recalculés.

La correction des colonnes conserve les messages visibles et ouvre un nouveau contexte de calcul. Le client demande la suppression de la session précédente. Le lanceur local désactive le journal des accès HTTP pour éviter de consigner les identifiants de session dans les URL.

## Validation reproductible

Sous Windows, depuis le dossier du projet, désactiver le fournisseur distant pendant les tests.

```powershell
$env:PYTHON_DOTENV_DISABLED = "1"
$env:FOURNISSEUR = "local"
.venv\Scripts\python.exe -m unittest discover -s tests
.venv\Scripts\python.exe tests/run_frontend.py
```

Le test supplémentaire `tests/run_frontend.py --browser` nécessite Playwright et un navigateur Chromium. Le parcours couvre les formats 1366 × 768 et 390 × 844.

Le premier lot laisse ouverts la revue exhaustive du catalogue, les essais avec fournisseur réel, les limites de charge et la politique d’expiration des sessions.
