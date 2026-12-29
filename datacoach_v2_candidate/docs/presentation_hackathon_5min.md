# Data Cleaner AI — présentation du hackathon (5 minutes maximum)

## L’idée à faire retenir

**Data Cleaner AI relie l’agent à un dataset réel et à son travail d’analyse : il inspecte, calcule, montre le code, puis laisse l’utilisateur modifier et relancer le calcul.** Pour un data scientist, le parcours est réutilisable et contrôlable. Pour les autres profils, la question peut être posée en français et la méthode reste visible.

## Démonstration proposée

Utiliser le fichier local `wfp_food_prices_sen.csv`, fourni par le PAM. Il contient 52 021 observations et 16 colonnes : dates, régions, marchés, produits, unités et prix. On y trouve 29 produits suivis dans 67 marchés. Pour éviter une comparaison trompeuse, la démo se limite au mil (`Millet`), vendu au kilo (`KG`), en XOF, sur une seule année complète (2025).

Question conseillée à l’agent :

> Dans ce dataset du PAM, limite l’analyse aux observations de 2025 pour Millet, en KG et en XOF. Calcule la médiane du prix par région (admin1), indique le nombre d’observations par région et représente les médianes dans un graphique. Signale les régions avec peu d’observations. Ne tire pas de conclusion causale.

**Préparation :** importer le CSV et ouvrir l’agent avant le chronomètre. Après le graphique de médianes, ouvrir son code et changer l’agrégation de `median()` à `mean()`; répéter cette modification sur le code réellement généré. Montrer le changement du graphique et la nouvelle trace. La relance doit être essayée avant le jury.

## Script — 5 minutes maximum

### 0:00–1:40 — Moi : la data et le problème

« Bonjour à toutes et à tous. Nous sommes l’équipe Data Cleaner AI d’ISI Siège : Wade et moi sommes en L2 Data Science et Big Data, et Sokhna est en L1 Cybersécurité.

Imaginez un instant : vous pilotez une entreprise et vous devez décider où investir demain. Vous avez des chiffres plein vos tableurs, mais aucune idée claire de ce qu’ils racontent. C’est exactement là que la data intervient. La data, ce sont les informations que nous collectons et organisons pour comprendre le monde qui nous entoure et éclairer nos décisions. Elle répond à quatre questions décisives : **Que s’est-il passé ? Pourquoi ? Que va-t-il se passer ? Et que pouvons-nous faire ?**

Prenons un exemple concret. Une boutique constate une baisse de ses ventes. La data peut aider à repérer quand la chute a commencé, à chercher pourquoi elle est survenue — rupture de stock, campagne ratée ou changement de comportement des clients —, à prévoir si elle risque de s’aggraver, puis à choisir une action. Quatre questions qui transforment un problème flou en décision plus claire.

Mais pour obtenir ces réponses, il faut d’abord savoir explorer les données. Pour un profil data, cela veut dire filtrer les variables, observer l’évolution des graphiques et des KPI, puis retrouver le chemin exact qui a mené à chaque résultat. Sans carnet d’analyse ni trace des exécutions, vérifier une conclusion ou reprendre le travail devient un vrai casse-tête. C’est comme chercher une aiguille dans une botte de foin : le foin, ce sont les données, et l’aiguille, la preuve de la conclusion.

C’est précisément ce problème que Data Cleaner AI vient résoudre. »

### 1:40–2:10 — Sokhna : la solution et l’exemple PAM

« Ce problème, Data Cleaner AI le prend de front : il relie le dataset au carnet d’analyse. Concrètement, on filtre les variables, on voit les graphiques et les KPI évoluer sous nos yeux, puis on peut retrouver le code et la trace de chaque exécution. L’agent aide à préparer l’analyse, et Python réalise le calcul directement dans le navigateur.

Pour vous le montrer, nous avons choisi un fichier du PAM sur les prix des denrées au Sénégal — 52 021 observations, 29 produits, 67 marchés. Wade va répondre à une question simple : le prix du mil est-il le même dans toutes les régions ? »

### 2:10–4:40 — Wade : démonstration

**[Montrer le fichier PAM déjà importé.]**

« Pour que la comparaison soit juste, je garde seulement les relevés de 2025 pour le mil vendu au kilo et en XOF. Je demande le prix médian et le nombre de relevés dans chaque région. »

**[Envoyer la question préparée. Montrer brièvement le travail de l’agent.]**

« Regardez : Data Cleaner AI repère les colonnes utiles et prépare l’analyse. Python calcule les médianes et les effectifs par région. »

**[Montrer le graphique. Lire une médiane et son effectif réels à l’écran. Signaler Sedhiou si son effectif de six relevés apparaît.]**

« Voici ce que racontent les relevés : le graphique compare les prix médians, et les effectifs indiquent combien d’observations soutiennent chaque valeur. On décrit ici les prix enregistrés; ce résultat ne suffit pas à expliquer pourquoi ils diffèrent. »

« Maintenant, je veux voir ce qui change si j’utilise la moyenne. J’ouvre le code de l’analyse. »

**[Remplacer seulement `median()` par `mean()` dans la ligne repérée pendant la répétition, puis cliquer sur “Exécuter”.]**

« Je change la mesure et je relance le calcul sur les mêmes données. Comme la moyenne est plus sensible aux prix extrêmes, le graphique peut montrer une comparaison différente. »

**[Montrer le graphique actualisé et la trace de la nouvelle exécution.]**

« Je peux comparer les deux résultats, examiner le code et retrouver la trace de l’exécution. Le carnet me permet de comprendre l’effet de mon choix et de vérifier la méthode derrière le résultat. »

### 4:40–5:00 — Moi : conclusion

« Voilà la force de Data Cleaner AI : l’analyse ne s’arrête pas à un chiffre. On peut explorer, comparer, vérifier le calcul et reprendre le fil de son travail. Le profil data garde la maîtrise de sa méthode, et chacun peut avancer d’une question vers un résultat compréhensible. Merci. »

## Points à ne pas sur-vendre

- Ne pas dire que l’édition de Python ou l’OCR sont uniques dans l’absolu. La valeur montrée est leur intégration au dataset, aux résultats et à l’historique d’analyse.
- Ne pas présenter une différence de prix comme une cause. Ce fichier permet des comparaisons descriptives.
- Le fichier du PAM rend le cas concret au Sénégal, mais ne prouve pas à lui seul qu’un utilisateur a demandé Data Cleaner AI. Si vous avez une observation réelle d’un analyste ou d’un autre profil, ajoutez une phrase exacte et courte.
- L’OCR d’une image produit actuellement des lignes de texte (`ligne`, `texte`), pas automatiquement un tableau structuré.
- Répéter la question, l’import et le changement de code avec le modèle et le dataset prévus pour la finale. Garder la démo sous cinq minutes.
