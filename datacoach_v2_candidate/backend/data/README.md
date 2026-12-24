# Données du workspace

`inspector.py` prend en charge l’import CSV/TSV UTF-8 et délègue XLSX/XLS à
`parsers/excel.py`. Limites communes : 50 Mo, un million de lignes et 500
colonnes. Les lignes irrégulières et en-têtes identiques sont refusés. Le
classeur source est conservé; la feuille choisie est convertie vers la
représentation tabulaire canonique. Pour un classeur multi-feuilles, l’API
demande une feuille explicite. Le choix de la ligne d’en-tête permet d’ignorer
les titres et lignes de présentation au-dessus des données. Les cellules de formule XLSX sont lues avec leur
valeur calculée mise en cache lorsqu’elle existe.

L’inspection infère les types à partir d’un échantillon borné, puis calcule les
manquants, cardinalités exactes jusqu’à 2 000 valeurs distinctes, et bornes et
moyennes numériques. Les rôles sémantiques sont des suggestions heuristiques
avec raison et confiance indicative. Les manquants et les cardinalités bornées
sont exposés comme problèmes qualité descriptifs. Les exemples sont désactivés
par défaut; le profil sans exemples est conservé en SQLite par version.

`preparation.py` prend en charge les opérations explicites `trim_text` et
`remove_exact_duplicates`. Chaque appel crée une nouvelle version enfant, garde
les octets de la source originale et enregistre l’acteur, l’heure, les
paramètres et les comptes avant/après.

Le statut de résolution des problèmes qualité n’est pas encore modifiable via
l’API. JSON/Parquet, les documents TXT/PDF, l’OCR et les sources SQL restent à
intégrer.
