"""Outils DataCoach reliés aux moteurs écrits par l'équipe."""
from importlib import import_module
from pathlib import Path

RACINE = Path(__file__).resolve().parent
DATA = (RACINE / "data").resolve()
DOCS = (RACINE / "documents").resolve()
_ETAT = {"tableau": None, "nom": None, "journal": []}

def _fonction(module, nom):
    cible = getattr(import_module(module), nom, None)
    if not callable(cible):
        raise RuntimeError(f"La fonction {module}.{nom} n'est pas encore définie.")
    return cible

def _texte(valeur):
    if isinstance(valeur, str):
        return valeur
    if isinstance(valeur, dict):
        return "\n".join(f"{k}: {v}" for k, v in valeur.items())
    if isinstance(valeur, (list, tuple)):
        return "\n".join(map(str, valeur))
    return str(valeur)

def charger_fichier(chemin="data/02_ventes.csv"):
    """Charge le CSV/Excel dans data/ avec le chargeur de l'analyseur."""
    chemin = chemin or "data/02_ventes.csv"
    fichier = (RACINE / str(chemin)).resolve()
    if not fichier.is_relative_to(DATA):
        return "Par sécurité, le fichier doit être dans le dossier data/."
    if not fichier.is_file():
        return f"Fichier introuvable dans data/ : {fichier.name}"
    if fichier.suffix.lower() not in (".csv", ".xlsx", ".xls"):
        return "Format accepté : CSV ou Excel."
    try:
        # analyseur.charger_fichier détecte aussi le séparateur des CSV (dont ;).
        tableau = _fonction("analyseur", "charger_fichier")(str(fichier))
        if tableau is None or tableau.empty:
            return "Le fichier ne contient aucune donnée."
        _ETAT.update(tableau=tableau, original=tableau.copy(deep=True),
                     nom=fichier.name, journal=[])
        return f"Fichier chargé : {_ETAT['nom']} ({len(tableau)} lignes, {len(tableau.columns)} colonnes)."
    except Exception as erreur:
        return f"Chargement impossible ({type(erreur).__name__}). Vérifie le format du fichier."

def diagnostic_donnees():
    """Profil du tableau avec l'analyseur et le contrôle du nettoyeur."""
    if _ETAT["tableau"] is None:
        charger_fichier()
    df = _ETAT["tableau"]
    try:
        analyse = _fonction("analyseur", "analyser_donnees")(df)
        nettoyage = _fonction("nettoyeur", "diagnostiquer")(df)
        return "Fichier : " + _ETAT["nom"] + "\n" + _texte({
            "analyse": analyse, "contrôle_qualité": nettoyage})
    except Exception as erreur:
        return f"Diagnostic impossible ({type(erreur).__name__})."

def nettoyer_donnees():
    """Nettoie le tableau avec le nettoyeur et garde son journal."""
    if _ETAT["tableau"] is None:
        charger_fichier()
    if _ETAT["tableau"] is None:
        return "Aucun tableau n'a pu être chargé."
    try:
        propre, journal = _fonction("nettoyeur", "nettoyer_donnees")(_ETAT["tableau"])
        _ETAT.update(tableau=propre, journal=journal)
        return "Nettoyage terminé en mémoire; le fichier original est intact. Corrections : " + _texte(journal)
    except Exception as erreur:
        return f"Nettoyage impossible ({type(erreur).__name__})."

def questionner_donnees(question):
    """Calcule une réponse chiffrée avec analyseur.repondre_question."""
    if _ETAT["tableau"] is None:
        charger_fichier()
    if _ETAT["tableau"] is None:
        return "Le fichier de démonstration n'a pas pu être chargé."
    try:
        resultat = _fonction("analyseur", "repondre_question")(
            _ETAT["tableau"], question
        )
        return _texte(resultat)
    except Exception as erreur:
        return f"Analyse impossible ({type(erreur).__name__})."


def visualiser_donnees(type_graphique, colonne_x, colonne_y="", titre=""):
    """Crée une figure avec la fonction creer_graphique de l'analyseur."""
    if _ETAT["tableau"] is None:
        charger_fichier()
    if _ETAT["tableau"] is None:
        return "Aucun tableau n'a pu être chargé."
    alias = {"barres": "barres", "ligne": "ligne", "histogramme": "histogramme"}
    try:
        figure = _fonction("analyseur", "creer_graphique")(
            _ETAT["tableau"], colonne=colonne_x, mesure=colonne_y or None,
            type_graphique=alias.get(type_graphique, type_graphique))
        _ETAT["graphique"] = figure
        return f"Graphique créé pour {colonne_x}" + (f" et {colonne_y}" if colonne_y else "") + "."
    except Exception as erreur:
        return f"Graphique impossible ({type(erreur).__name__}). Vérifie les colonnes et le type de graphique."

def chercher_dans_documents(mots):
    """Recherche des paragraphes dans les fiches locales."""
    cles = [m.lower() for m in str(mots).split() if len(m) > 2]
    resultats = []
    for f in DOCS.glob("*"):
        if f.suffix.lower() not in (".md", ".txt") or not f.is_file():
            continue
        try:
            paragraphes = f.read_text(encoding="utf-8-sig").split("\n\n")
        except (OSError, UnicodeError):
            continue
        for paragraphe in paragraphes:
            score = sum(paragraphe.lower().count(m) for m in cles)
            if score:
                resultats.append((score, f.name, paragraphe.strip()))
    resultats.sort(key=lambda x: (-x[0], x[1]))
    return "\n---\n".join(f"[{nom}] {paragraphe}" for _, nom, paragraphe in resultats[:4]) or "Aucune fiche correspondante."

def executer(nom, arguments):
    fonction = FONCTIONS.get(nom)
    return fonction(**arguments) if fonction else f"Outil inconnu : {nom}"

DESCRIPTIONS = [
 {"type":"function","function":{"name":"charger_fichier","description":"Charge un CSV ou Excel du dossier data/. Si aucun nom n’est donné, charge automatiquement data/02_ventes.csv; ne demande pas de chemin à l’utilisateur.","parameters":{"type":"object","properties":{"chemin":{"type":"string","description":"Nom/chemin, par exemple data/02_ventes.csv"}},"required":[]}}},
 {"type":"function","function":{"name":"diagnostic_donnees","description":"Utilise analyseur.analyser_donnees et nettoyeur.diagnostiquer pour examiner le tableau : dimensions, valeurs manquantes, doublons et types.","parameters":{"type":"object","properties":{}}}},
 {"type":"function","function":{"name":"nettoyer_donnees","description":"Nettoie en mémoire le tableau chargé avec nettoyeur.nettoyer_donnees. Impute automatiquement les nombres par médiane et les catégories par mode, puis renvoie le journal. À utiliser sur demande explicite.","parameters":{"type":"object","properties":{}}}},
 {"type":"function","function":{"name":"questionner_donnees","description":"Répond aux questions et calcule des résumés statistiques (effectif, moyenne, écart-type, minimum, médiane, maximum et total), y compris pour les montants FCFA.","parameters":{"type":"object","properties":{"question":{"type":"string","description":"Question sur le fichier"}},"required":["question"]}}},
 {"type":"function","function":{"name":"chercher_dans_documents","description":"Recherche une règle dans les fiches locales DataCoach.","parameters":{"type":"object","properties":{"mots":{"type":"string","description":"Mots-clés de la question"}},"required":["mots"]}}},
 {"type":"function","function":{"name":"visualiser_donnees","description":"Crée un graphique à partir du tableau chargé, à la demande de l'utilisateur. Utilise les noms de colonnes exacts obtenus au diagnostic. Types possibles : barres, ligne ou histogramme.","parameters":{"type":"object","properties":{"type_graphique":{"type":"string","enum":["barres","ligne","histogramme"],"description":"Type de graphique souhaité"},"colonne_x":{"type":"string","description":"Nom exact de la colonne pour l'axe horizontal"},"colonne_y":{"type":"string","description":"Nom exact de la colonne numérique à représenter, si nécessaire"},"titre":{"type":"string","description":"Titre court du graphique"}},"required":["type_graphique","colonne_x"]}}},
]
FONCTIONS = {"charger_fichier":charger_fichier, "diagnostic_donnees":diagnostic_donnees,
             "nettoyer_donnees":nettoyer_donnees, "questionner_donnees":questionner_donnees,
             "chercher_dans_documents":chercher_dans_documents,
             "visualiser_donnees":visualiser_donnees}
