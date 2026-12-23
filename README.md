# DataCoach 2.3.0 — Decision Intelligence (KPI et visualisations adaptatifs)

Projet de hackathon universitaire. DataCoach transforme un fichier CSV ou Excel en
analyse métier traçable : indicateurs utiles, constats, options de décision et rapport.
L'utilisateur conserve le contrôle du contexte et de ses décisions.

## Correctifs en cours pour la version 2.4

Le [journal du premier lot](CORRECTIONS.md) décrit les nouvelles règles de calcul et leur validation sous Python 3.13. Les fichiers CSV supplémentaires du dossier `data` apparaissent aussi dans la liste des exemples.

## 1. Démarrer sur Windows

Prérequis : Python 3.11 ou 3.12, installé avec l'option « Add Python to PATH ».

Ouvrir un terminal dans le dossier décompressé `DataCoach_Stable_2_3_0`, puis :

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe app.py
```

Le navigateur ouvre **http://127.0.0.1:8000**. Si nécessaire, saisir cette adresse.
Il n'y a pas de compilation JavaScript, de serveur Node ni de dépendance CDN.
Ne pas ouvrir directement `static/index.html` : il dépend de l'API Python.

Avec l’environnement Python activé, le lancement se fait directement avec

```powershell
python app.py
```

## Organisation de l’interface

- `static/index.html` décrit la structure des écrans.
- `static/css/app.css` rassemble les styles locaux. Les fichiers de styles sont séparés par thème, conversation, tableau de bord, graphiques, qualité et rapport.
- `static/js/views.js` gère la navigation et le volet de conversation. Les autres modules JavaScript gèrent les échanges, le rendu et les appels à l’API.
- `server.py` expose l’API et sert les fichiers statiques. Les calculs restent dans `datacoach/` et `agent.py`.

Le chat s’ouvre en volet sur le tableau de bord. Le bouton **Plein écran**
ouvre le fil de conversation complet. **Voir les résultats** permet de revenir
au tableau de bord.

Sur macOS/Linux, remplacer `.venv\Scripts\python.exe` par `.venv/bin/python`.

## 2. Tester le parcours

1. Ouvrir DataCoach en mode clair ou sombre.
2. Joindre un CSV/XLSX/XLS, ou choisir un exemple du hackathon.
3. Saisir éventuellement une question ou un objectif, puis envoyer.
4. Consulter la synthèse, les graphiques adaptés, les contrôles de qualité.
5. Dans Qualité, vérifier et corriger les correspondances des colonnes, puis appliquer. Corriger le secteur si la détection est erronée. Si des doublons suspects
   existent, comparer le scénario d'exclusion au scénario observé.
6. Ouvrir DataCoach via le bouton flottant, interroger l'analyse ou
   agrandir la conversation en plein écran.
7. Ouvrir Rapport pour consulter et imprimer le document (choisir « Enregistrer
   au format PDF » dans le navigateur). Le CSV nettoyé est téléchargeable depuis
   Qualité.

### Continuer une conversation avec plusieurs fichiers

Le bouton **Ajouter** joint une autre source au fil ouvert. Le sélecteur de fichier restaure les correspondances, le secteur et le scénario de chaque import. Deux fichiers de même nom ont des numéros distincts. Utilisez **Reprendre ma dernière question** pour la copier dans le champ de saisie avant l’envoi.

- « Combien de lignes dans le fichier 1 ? » sélectionne la source indiquée.
- « Et sur le deuxième fichier ? » réapplique le dernier calcul local compatible.
- « Moyenne de quantité pour Paris ? » puis « Et pour Lyon ? » reprennent la même mesure dans le fichier actif.
- « Combien de lignes dans chaque fichier ? » exécute le calcul séparément en local. **Comparer** donne une synthèse des fichiers sans fusionner les lignes.

**Rapprocher avec…** compare deux sources en local. On peut aussi écrire « Rapproche les fichiers 1 et 2 ». Les ventes et les règlements utilisent la référence de vente. Les ventes et les fiches clients utilisent la référence client. Vérifiez que les deux fichiers partagent le même système de références. Les identifiants absents ou ambigus restent à vérifier. Les sommes ne sont comparées que pour des devises explicites identiques, des totaux déclarés et des règlements confirmés sans ambiguïté. Les résultats restent dans le fil et ne modifient pas les exports.

Le fil actif reste temporaire. Dans **Mémoire**, « Enregistrer une copie » sauvegarde les fichiers importés, les messages, le thème, les objectifs, les correspondances et les sélections épinglées dans IndexedDB sur cet appareil. Les exemples sont relus par leur nom. La copie reste disponible dans le même navigateur à la même adresse jusqu’à sa suppression ou l’effacement des données du site. Les copies sont indépendantes, sans chiffrement supplémentaire. Après une modification, enregistrez une nouvelle copie. La restauration recalcule localement les rapports, les suggestions IA peuvent donc évoluer.

Dans le tableau de bord, cliquez sur un indicateur pour voir ses explications. Les filtres temporaires concernent les indicateurs et graphiques uniquement. Pour personnaliser les priorités, écrivez « Adapte mon tableau de bord pour comparer les produits » ou épinglez un résultat du chat. Une nouvelle sélection remplace la précédente pour ce fichier. Le rapprochement peut aussi comparer la couverture de catégories communes sans fusionner les lignes.

 Les requêtes ordinaires utilisent seulement les messages du fichier actif depuis le dernier changement de secteur, de scénario ou de correspondance. L’interface envoie jusqu’à 20 messages et le fournisseur configuré en reçoit au maximum 12. Les comparaisons restent locales.

**Retirer** efface la session choisie, ses messages et les comparaisons du fil. **Nouvelle conversation** retire toutes les sessions de ce fil. Après rechargement, les sessions peuvent rester dans la mémoire du serveur jusqu’à leur remplacement ou son arrêt. La limite de 12 sessions est partagée entre les onglets.

### Questions par groupe

Le chat peut regrouper les lignes selon les colonnes autorisées du fichier. Il reconnaît les noms d’origine et les rôles corrigés. Une mesure inconnue peut être comparée par moyenne, médiane, minimum ou maximum. Les sommes exigent une mesure reconnue comme additive.

Essayez « Nombre de lignes par finition », « Brillance moyenne par finition », puis « Et le graphique ? ». Si une seule colonne de date convient, « Nombre de lignes par mois » produit une série chronologique. Le chat présente au plus 50 groupes, en indiquant quand la liste est limitée. Les colonnes sensibles, les identifiants et les textes libres ne sont pas des axes de regroupement.

### Exemples inclus

| Fichier | Décisions à éclairer |
|---|---|
| 01_clients.csv | Concentration géographique et qualité du registre |
| 02_ventes.csv | Dépendance aux produits et sensibilité aux doublons |
| 03_produits.csv | Écarts d'inventaire, ruptures et contrôle des références |
| 04_paiements.csv | Opérations à examiner et montants connus |
| 05_commandes.csv | Commandes ouvertes et fiabilité des statuts |

Ces données fictives, reprises du projet de départ, contiennent des anomalies.
Sur les ventes, le montant connu observé est de 167 550 FCFA. L'exclusion
simulée d'un doublon suspect de 30 000 FCFA donne 137 550 FCFA. Il ne s'agit
pas d'une perte confirmée.

### Montants de vente calculés

Un fichier de vente peut fournir un total déclaré ou des colonnes quantité et
prix unitaire. En l'absence de total déclaré, DataCoach calcule le montant brut
sur les paires numériques valides dans la copie de travail. Le fichier original
reste intact. Les lignes non calculables sont signalées; aucun montant manquant
n'est imputé. La devise n'est pas supposée. Un total déclaré reste prioritaire.
Un montant brut calculé n'est ni un encaissement confirmé ni un bénéfice.

### Analyse d'un secteur inédit

Les profils métier historiques restent prioritaires lorsqu'ils disposent de
mesures exploitables. Pour un autre schéma, le nettoyage reconnaît aussi certains
formats numériques et dates inconnus. Le type détecté ne confirme jamais une
unité ou une signification métier.

Si un fournisseur IA est configuré, une requête à l'import lui transmet un
catalogue borné (en-têtes autorisés, types, unités connues, effectifs et objectif
saisi). Le modèle propose jusqu'à trois opérations JSON et éventuellement un
secteur hypothétique. Python valide les colonnes et opérations, puis calcule
les résultats. Le plan reste attaché à la session; le changement de scénario
recalcule les résultats sans nouvel appel de planification. Un changement des
correspondances crée une nouvelle session et un nouveau plan.

Opérations disponibles : comparaison de médianes entre catégories ou périodes,
association de rangs et comparaison des quartiles, ratio pondéré conditionnel,
contribution conditionnelle. Les ratios et contributions proposés par IA
restent des hypothèses métier jusqu'à confirmation des unités, de l'additivité
et du périmètre. Les comparaisons excluent les groupes trop petits ou trop
incomplets; aucun seuil de performance n'est inventé.

Sans IA ou en cas d'échec de la planification, les comparaisons et associations
locales restent disponibles si les données le permettent. Si les en-têtes,
unités ou dimensions sont trop ambigus, le rapport demande du contexte. Pour
une dimension inconnue, utiliser Qualité > correspondances et confirmer le
rôle groupe. Cela ne rend pas tous les fichiers interprétables automatiquement.

Essais manuels : importer les fichiers fictifs dans `tests/fixtures/` (hors
exemples de l'accueil), avec puis sans le modèle configuré.

## 3. Activer un modèle conversationnel (facultatif)

Quand un modèle est configuré, il reçoit les questions en priorité, choisit les outils autorisés et interprète les résultats calculés par Python. Les regroupements, les séries temporelles et l'inspection des colonnes suivent ce parcours. Les opérations de gestion des fichiers et les confirmations d'actions restent gérées par l'application. En cas de panne, les résultats disponibles restent accessibles avec la mention Local.

Sans configuration, le moteur local fonctionne : calculs, graphiques, rapport
et réponses limitées aux sujets d'analyse reconnus. Il ne comprend pas toutes
les questions libres complexes et l'interface indique « Mode local ».

Pour exploiter des questions libres, connecter un modèle compatible avec les
appels d'outils. Copier `.env.exemple` en `.env`, puis modifier le fichier.

Pour DeepSeek (clé API personnelle) :

```dotenv
FOURNISSEUR=deepseek
MODELE=deepseek-flash
DEEPSEEK_API_KEY=votre_cle
```

DeepSeek Flash utilise les appels d'outils locaux de DataCoach avec le mode de
raisonnement désactivé pour limiter la latence et la consommation de jetons.

Pour Groq (clé personnelle, modèle disponible pour votre compte) :

```dotenv
FOURNISSEUR=groq
MODELE=qwen/qwen3.8-27b
GROQ_API_KEY=votre_cle
```

Pour Ollama, lancer Ollama et installer un modèle prenant en charge les outils,
puis préciser son nom exact dans la configuration, par exemple :

```dotenv
FOURNISSEUR=ollama
MODELE=qwen2.5:3b
```

Redémarrer le serveur. La présence de la configuration indique « IA configurée »,
pas une garantie de connexion. En cas d'erreur du fournisseur, l'assistant indique
le retour au mode local. Ne jamais placer une vraie clé dans le dépôt Git.

Le modèle reçoit des agrégats, le schéma des champs autorisés et la conversation.
Il peut appeler six outils Python : agrégations filtrées, contribution/Pareto, ratios
pondérés, comparaison mensuelle, sensibilité aux doublons et contrôle qualité.
Il ne dispose pas d'un outil d'accès aux lignes brutes ni d'exécution de code arbitraire.
Les appels réels au fournisseur n'ont pas été vérifiés dans cet environnement.
Vérifier la disponibilité et la compatibilité du modèle avant la soutenance.

## 4. Fonctionnement des analyses

```text
Fichier -> Lecture et normalisation
        -> Copie de travail + journal des anomalies
        -> Détection du profil métier (corrigeable)
        -> Calculs, interprétation, graphiques, limites
        -> Tableau de bord et rapport
        -> Conversation en contexte + outil d'agrégation Python
```

Les profils couvrent ventes, paiements, commandes, stocks, clients, industrie,
énergie et un mode générique prudent. Chaque profil définit explicitement ses
mesures et les conditions de calcul. Les visualisations résultent des données
observées : évolution mensuelle, distribution ou comparaison. Pas de KPI inventé.

- La source est conservée en mémoire séparément de la copie de travail.
- Les espaces, formats numériques et dates sont normalisés selon des règles
  documentées. L'interprétation des milliers FCFA est une convention signalée.
- Les valeurs numériques/date ambiguës restent manquantes ; aucune moyenne
  n'est utilisée pour remplacer une donnée.
- Seuls les doublons strictement identiques avec une clé de ligne reconnue et renseignée sont supprimés.
  Sans clé, une répétition peut être légitime : elle est conservée et marquée suspecte.
  Une clé répétée avec des données différentes est signalée. Valider la granularité.
- Les contrôles repèrent certains écarts (prix × quantité, stocks négatifs,
  formats ambigus). Les différences de couverture entre groupes (minimum trois lignes,
  écart de 20 points) sont signalées à titre exploratoire, pas comme une preuve de biais.
  Les seuils sont des choix techniques, non des normes sectorielles.
  Les devises mélangées reconnues ne sont pas agrégées. Aucun taux de change inventé.
- Le moteur évite de confondre CA, encaissement et marge, ou de déduire des
  causalités à partir d'une corrélation. Les objectifs exprimés en texte
  priorisent les thèmes reconnus (qualité, concentration, périodes, rentabilité, opérations).
  Leur interprétation libre nécessite le modèle IA. Sans données suffisantes, aucune conclusion n'est inventée.

## 5. Organisation du projet

```text
DataCoach_Stable/
├── app.py                         Lanceur local
├── server.py                      Routes de l'API FastAPI
├── agent.py                       Rôle, modèle et outil conversationnel
├── requirements.txt               Dépendances Python directes
├── .env.exemple                    Configuration facultative
├── datacoach/
│   ├── lecture.py                 Lecture CSV/Excel et limites
│   ├── formats.py                 Conversions prudentes
│   ├── schema.py                  Rôles des colonnes
│   ├── nettoyage.py               Copie de travail et contrôles
│   ├── profils.py                 Détection du secteur
│   ├── analyse.py                 Orchestration
│   ├── mapping.py                 Synonymes et corrections métier
│   ├── diagnostic.py              Couverture et signaux de biais
│   ├── doublons.py                Règles prudentes de déduplication
│   ├── devises.py / statuts.py      Normalisation métier
│   ├── comparaisons.py            Pareto, ratios, périodes, scénarios
│   ├── approfondissement.py       Enrichissement du rapport
│   ├── objectifs.py               Indicateurs par rapport à une cible
│   ├── objectif_rapport.py         Priorité selon l'objectif textuel
│   ├── registre.py                Outils autorisés
│   ├── routes_analyse.py           API avancée et mapping
│   ├── reponse_locale.py           Réponses fondées sur les preuves
│   ├── ventes.py                  Analyse commerciale
│   ├── operations.py              Stocks, commandes, paiements, clients
│   ├── secteurs.py                Industrie, énergie, mode générique
│   ├── resultats.py               Format partagé
│   ├── visualisation.py           Agrégations pour graphiques
│   ├── questions.py               Questions pertinentes selon l'analyse
│   ├── outils.py                  Agrégateur borné pour le modèle
│   └── sessions.py                Sessions isolées en mémoire
├── static/
│   ├── index.html                 Maquette V5 intégrée
│   ├── css/                       Styles de V5 et adaptations
│   └── js/                        API, DOM, conversation, graphiques, navigation
├── data/                          Les cinq exemples d'origine
└── tests/                         Tests moteur et API
```

Pour ajouter un profil spécialisé (facultatif) : définir les colonnes et unités nécessaires dans
`schema.py`, créer un module d'analyse avec le contrat de `resultats.py`, ajouter
le profil à `profils.py` et le brancher dans `analyse.py`. Créer un test contenant
des données connues avant de modifier l'interface. Les calculs ne sont jamais
effectués par le JavaScript.

Pour explorer les routes, aller sur http://127.0.0.1:8000/docs (Swagger).

## 6. Confidentialité et limites

Déploiement local seulement : pas d'authentification ni de stockage persistant.
Au maximum 12 sessions en mémoire, effaçables via Nouvelle conversation. Le
redémarrage du serveur efface toutes les sessions. Les fichiers ne sont pas
enregistrés par DataCoach. Import : 20 Mo, 100 000 lignes et 100 colonnes.
Excel : première feuille uniquement. Fichier source et résultats ne sont pas
conçus pour traiter des données sensibles sans revue de confidentialité.
Les noms de champs et les catégories métier ne garantissent pas l'anonymat.
La planification IA envoie aussi les noms de champs, les effectifs et l'objectif; ne pas importer de données sensibles avec un fournisseur distant sans revue.
Ne pas envoyer de données sensibles dans la conversation ou les catégories
avec un fournisseur distant. Utiliser le mode local si nécessaire.

Ne pas exposer ce serveur directement sur Internet. Ajouter avant production :
authentification, contrôle d'accès, protection des imports, limites de mémoire,
journaux de sécurité et politique de conservation. L'analyse ne remplace pas
la validation des responsables métier. Les profils actuels sont explicitement
bornés, pas un moteur universel de compréhension de tous les fichiers.
Le scénario de doublons est une simulation ; l'export CSV suit le scénario
sélectionné. Par défaut, il conserve les doublons suspects. Les questions libres nécessitent un modèle configuré.

## 7. Vérification

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Les tests couvrent les cinq jeux d'origine, les imports CSV et XLSX, l'export,
la qualité, les calculs de ventes, le taux de défaut pondéré, les scénarios,
le chat local, les routes et la suppression de session. Cinquante tests Python réussis lors de la livraison, dont une simulation du protocole d'appel d'outils du modèle et la matrice des cinq exemples, neuf choix de secteur et deux scénarios. JavaScript vérifié syntaxiquement avec Node. Le parcours complet du véritable JavaScript est testé sur un DOM simulé contre un serveur HTTP réel (voir ci-dessous). Le rendu visuel Chromium et la connexion réelle au modèle restent à valider sur la machine de l'équipe.

## 8. Tests d'intégration et recette avant démonstration

Le périmètre de l'interface est conservé. La version 2.1.0 corrige la limite structurelle des profils fixes par un plan adaptatif validé.

**Test JavaScript et API** (Node.js 20+ requis uniquement pour ce test) :

```powershell
.venv\Scripts\python.exe tests/run_frontend.py
```

Ce test lance son propre serveur local avec le mode IA distant désactivé. Il
exécute le vrai code JavaScript avec un DOM simulé; il ne valide pas le rendu graphique.

**Test navigateur optionnel** (sur le PC de l'équipe, une fois) :

```powershell
.venv\Scripts\python.exe -m pip install playwright
.venv\Scripts\python.exe -m playwright install chromium
.venv\Scripts\python.exe tests/run_frontend.py --browser
```

Il vérifie le parcours principal en dimensions ordinateur (1366 × 768) et mobile
(390 × 844). Ce test n'a pas pu être exécuté ici : le moteur Chromium n'est pas
installé dans cet environnement, et le navigateur distant ne peut pas joindre
le serveur local.

Pour vérifier le rapport dans les conditions de soutenance, ouvrir la section
Rapport, cliquer sur Imprimer / PDF, contrôler la pagination et enregistrer.
Vérifier aussi le chat avec le modèle réel choisi par l'équipe, et le mode
dégradé si ce fournisseur est indisponible. Ces deux validations nécessitent
respectivement un navigateur fonctionnel et un fournisseur configuré.

Voir `VALIDATION.md` pour la liste des contrôles et résultats de livraison.

## 9. Analyse adaptée à un secteur inconnu

Dans Qualité → Correspondance des colonnes, associer la colonne réellement mesurée
au rôle `mesure` et la colonne de cible à `cible_minimale` (une valeur plus grande
est souhaitée) ou `cible_maximale` (une valeur plus petite est souhaitée).
Le rôle `groupe` est facultatif. Ce mapping est une déclaration de sens par
l'utilisateur : vérifier que les mesures et cibles ont la même unité.
Les KPI portent sur l'atteinte réelle des objectifs, pas sur des seuils inventés.
Si les deux types de cible sont présents, le moteur ne tranche pas automatiquement.

## 10. API avancée (testable dans Swagger)

| Méthode | Route | Usage |
|---|---|---|
| GET | /api/schema?session_id=... | Dictionnaire des colonnes et rôles disponibles |
| POST | /api/mapping | Crée une session recalculée à partir des données source |
| POST | /api/analyse | Exécute un outil de calcul autorisé sans modèle |

Exemple de corps JSON pour `POST /api/analyse`, après import du fichier ventes :

```json
{
  "session_id": "identifiant_retourne_par_import",
  "outil": "contribution",
  "params": {"measure": "montant_total", "group": "produit"},
  "scenario": "current"
}
```

Les outils sont définis dans `datacoach/registre.py`: `agreger`,
`contribution`, `ratio_pondere`, `comparer_mois`, `sensibilite`,
`controle_qualite`. Le rapport contient désormais `evidence` (méthodes et
résultats calculés), `diagnostic` (couverture et contrôles), `schema` (mapping)
et `objective_status` (prise en compte de l'objectif).
Le mode générique est prudent : le backend ne devine pas la signification
de colonnes arbitraires. Le rapport automatique est déterministe ; le modèle
facultatif complète la conversation et exploite les outils, sans se substituer
aux calculs. Le moteur n'effectue ni prévision universelle ni inférence causale.

## Nouveau en 2.2.0 — Questions libres sur le fichier actif

Le chat n'est plus limité aux indicateurs du tableau de bord. Il exploite le
schéma du fichier importé et peut appeler des outils locaux contrôlés :
- recherche de modalités réelles (insensible à la casse et aux accents) ;
- min/max contextualisés, ex æquo, moyenne, médiane, somme, comptage et distincts ;
- regroupements par catégories et dates au jour/mois/année, filtres texte,
  numériques et dates, classements ascendants/descendants ;
- colonnes métier reconnues, mesures inférées et catégories inconnues répétées
  (les champs ambigus peuvent être associés manuellement via Qualité).
Les résultats proviennent de toutes les lignes du scénario actif, pas seulement
des vingt premiers groupes. Les limites d'affichage et exclusions sont indiquées.
Les unités ou monnaies différentes doivent être séparées avant une comparaison.

Les questions simples clairement reconnues peuvent être traitées sans modèle
génératif. Pour les autres, le modèle configuré choisit des outils JSON; Python
calcule et ne transmet que des résultats bornés, jamais le fichier complet.
Avec Groq, le chat demande un plan JSON en texte. Python vérifie le nom de chaque
calcul, les types et les paramètres obligatoires. Il ignore les options nulles.
Après le calcul, une requête indépendante sert à rédiger la réponse. En cas de
refus à cette étape, le chat restitue les indicateurs ou les séries disponibles
en local. Si les colonnes sont ambiguës, il peut demander une précision.
Avec Ollama, le chat conserve le protocole natif d’appel de fonctions.
Les outils ne font pas d'exécution de code arbitraire. La détection automatique
de champs sensibles reste heuristique : utiliser des fichiers anonymisés.

## Nouveau en 2.3.0 — KPI décisionnels sur structure inédite

Avec Ollama, le fichier `PROMPT_DECISION.md` est envoyé au modèle avec le catalogue
exécutable et les outils JSON. Le modèle peut sélectionner des opérations à
l'import et composer plusieurs appels dans le chat. Le backend calcule et
valide les résultats, y compris les graphiques, sur le scénario actif.
La sélection locale reste possible sans IA et conserve les profils métier
historiques; le rapport privilégie jusqu'à trois familles complémentaires.

Indicateurs retenus: HHI, part dominante, CR4, Shannon, Gini des contributions,
évolution absolue/relative, volatilité des transitions, IQR, valeurs atypiques,
CV conditionnel, disparités médianes, Pearson/Spearman, V de Cramér,
ratios pondérés conditionnels, atteinte d'objectif, part de statut, couverture,
validité de format et répétitions suspectes. Le catalogue est un ensemble
d'options, pas une liste à afficher systématiquement.

Les graphiques comprennent courbes avec lacunes explicites, Pareto, boîtes à
moustaches, nuages de points agrégés, chaleur de tableaux croisés, anneaux et
barres. Les réponses du chat peuvent joindre des KPI et graphiques provenant
directement des outils. Le rapport inclut formule, interprétation, action,
effectif et exclusions. Les seuils de criticité métier restent à confirmer.

Les calculs de rétention, attrition, saisonnalité, transitions et scores globaux
arbitraires ne sont pas activés sans définition/outil et données adaptées.
Un indicateur de dispersion ne démontre pas une anomalie métier; un lien
statistique ne démontre pas une cause. Les données mixtes doivent être filtrées.
Les questions très complexes nécessitent un fournisseur IA configuré et
compatible avec les appels d'outils. Aucune prédiction n'est réalisée.

# Outils conversationnels de Gemini

Le chat propose à Gemini les fonctions `lire_heure` et `rechercher_wikipedia`,
même sans fichier importé. Les outils d’analyse du fichier restent disponibles
lorsqu’un fichier est actif. Les demandes explicites sur l’heure ou Wikipédia
peuvent aussi être traitées directement par le serveur local.

Pour utiliser Gemini, renseignez `FOURNISSEUR=gemini`, `MODELE` et
`GEMINI_API_KEY` dans `.env`, puis redémarrez le serveur. Wikipédia nécessite
une connexion Internet. Les fuseaux horaires utilisent `tzdata` sur Windows.

## Recommandations décisionnelles

Le chat accepte « Quelles sont les recommandations ? » puis
« Explique la recommandation doublons » ou l’identifiant affiché dans la liste.
Le registre et `POST /api/analyse` proposent `recommander_actions` avec les
paramètres facultatifs `objectif` et `limite` (de 1 à 10), ainsi que
`expliquer_recommandation` avec `id` et `objectif` facultatif.
Les résultats indiquent la priorité, la justification et les limites. Le classement
privilégie la fiabilité des données, les priorités du rapport et la correspondance
avec l’objectif. Les identifiants dépendent du scénario et de l’objectif utilisés.

Les outils complémentaires sont disponibles dans le registre et pour Gemini.

- `planifier_action` prépare les étapes d’un identifiant avec un responsable et une échéance facultatifs.
- `comparer_scenarios` compare les totaux avec et sans répétitions suspectes, sur une mesure additive facultative.
- `comparer_recommandations` compare les rangs des actions entre ces deux scénarios.
- `evaluer_cible` compare un indicateur à une cible fournie avec son unité et le sens `minimum` ou `maximum`.

La réponse de `recommander_actions` fournit les identifiants des indicateurs et leurs unités.
Les plans restent à valider. Les simulations ne modifient aucune donnée source.

## Relances du chat

Les suggestions utilisent les mesures, dimensions et dates disponibles dans le
scénario actif. Après une réponse chiffrée, elles reprennent les filtres et
proposent un autre regroupement, calcul ou graphique. Les questions adaptatives
renvoient aux résultats qui les ont produites. Les calculs proposés sont validés
par le moteur local et les suggestions déjà posées sont écartées.

## Mémoire de conversation

Le chat transmet un `conversation_id` par fil. La mémoire conserve le calcul actif,
les plans précédents et les préférences de présentation pour chaque scénario.
Elle reste en mémoire du serveur pendant la durée de vie de la session du fichier.

Exemples de relances prises en charge

- « Et pour celui-là ? » reprend le premier groupe du classement si sa valeur est unique.
- « Et pour les autres ? » exclut ce groupe du périmètre.
- « Annule le dernier filtre » et « Reviens au calcul précédent » restaurent le périmètre.
- « Compare avec le mois précédent » compare les deux derniers mois consécutifs observés.
- « Réponds brièvement » conserve la réponse complète dans un volet dépliable.

Les détails du calcul affichent les filtres, le scénario et les effectifs disponibles.
Les périodes incomplètes et les causes des écarts restent à vérifier.
