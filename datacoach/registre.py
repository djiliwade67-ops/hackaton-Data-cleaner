"""Registre des outils : uniquement des fonctions Python prédéfinies."""
from .outils import agreger, OUTIL_AGREGATION
from .requete import requete, chercher, OUTILS_REQUETE
from .kpi_decision import OUTIL_KPI, evaluer
from .comparaisons import (contribution, ratios, comparer_mois, sensibilite,
                           compter_doublons, variation_annuelle_prix,
                           proposer_nettoyage, appliquer_nettoyage)
from .diagnostic import diagnostic, examiner_colonnes
from .association import associer
from .plan_adaptatif import catalogue, valider

def description(nom, texte, champs, obligatoires):
    return {"type":"function","function":{
        "name":nom,"description":texte,
        "parameters":{"type":"object","properties":{c:{"type":"string"} for c in champs},
                      "required":obligatoires,"additionalProperties":False}
    }}

OUTILS = [OUTIL_KPI] + OUTILS_REQUETE + [
    OUTIL_AGREGATION,
    description("associer_mesures", "Association de rangs et médianes des quartiles extrêmes, au moins douze paires complètes; aucune causalité.", ["measure","related"], ["measure","related"]),
    description("contribution", "Analyse Pareto, concentration et contribution cumulée d'une mesure additive non négative.", ["measure","group"], ["measure","group"]),
    description("ratio_pondere", "Compare un taux de sous-ensemble : somme du numérateur divisée par somme du dénominateur sur les mêmes lignes. Les grandeurs doivent avoir même unité et périmètre.", ["numerator","denominator","group"], ["numerator","denominator"]),
    description("comparer_mois", "Compare deux mois observés (AAAA-MM) et décompose l'écart par dimension. Ne présume pas de mois complet.", ["measure","date","before","after","group"], ["measure","date","before","after"]),
    description("sensibilite", "Compare les données observées et sans doublons suspects, sur une mesure additive ou le nombre de lignes.", ["measure"], []),
    description("controle_qualite", "Obtient la couverture des mesures, doublons et contrôles de différences de couverture par groupe.", [], []),
    description("examiner_colonnes", "Liste les colonnes utilisables dans les analyses, leur rôle (mesure, catégorie, date), leur unité, leur disponibilité et leur couverture. À appeler pour les questions sur les colonnes, le schéma ou les variables.", [], []),
    description("compter_doublons", "Compte les lignes identiques sur toutes les colonnes (doublons par défaut), ou sur les colonnes précisées. Retourne le nombre et un aperçu sans modifier les données.", ["colonnes"], []),
    description("variation_annuelle_prix", "Calcule la variation annuelle du prix (médiane par année) pour un lieu, par produit et par unité, et signale les années incomplètes. Ne mélange pas les produits ni les unités.", ["lieu_col","lieu_val","mesure","produit_col","unite_col","date_col"], ["lieu_col","lieu_val","mesure","produit_col","unite_col","date_col"]),
    description("proposer_nettoyage", "Liste les anomalies utiles (doublons, dates invalides, montants ambigus, valeurs non exploitables) et propose les nettoyages à effectuer, sans modifier les données. Demande confirmation avant toute modification.", [], []),
    description("appliquer_nettoyage", "Applique un nettoyage confirmé sur la copie de travail (ex. supprimer les doublons exacts). Requiert confirm=True. Ne modifie pas le fichier source.", ["action","confirm"], ["action","confirm"]),
]

def executer(donnees, nom, args, scenario="current"):
    if not isinstance(args,dict):
        raise ValueError("Les paramètres doivent être un objet.")
    if scenario not in {"current","without"}:
        raise ValueError("Scénario inconnu.")
    df = donnees.propre.drop(index=donnees.suspects,errors="ignore") if scenario=="without" else donnees.propre
    if nom == "evaluer_kpi":
        return evaluer(donnees,args,scenario)
    if nom == "interroger_donnees":
        return requete(donnees,args,scenario)
    if nom == "rechercher_categorie":
        return chercher(donnees,args,scenario)
    if nom == "agreger":
        return agreger(donnees,args,scenario)
    if nom == "contribution":
        return contribution(df,donnees,args["measure"],args["group"])
    if nom == "ratio_pondere":
        return ratios(df,donnees,args["numerator"],args["denominator"],args.get("group"))
    if nom == "comparer_mois":
        return comparer_mois(df,donnees,args["measure"],args["date"],args["before"],args["after"],args.get("group"))
    if nom == "sensibilite":
        return sensibilite(donnees,args.get("measure"))
    if nom == "associer_mesures":
        plan = valider({"analyses":[{"operation":"association",**args}]},catalogue(donnees))
        if not plan or plan[0]["operation"]!="association":
            raise ValueError("Deux mesures différentes et autorisées sont nécessaires.")
        analyse = associer(df,donnees,plan[0])
        if not analyse:
            raise ValueError("Paires exploitables insuffisantes ou sans variation.")
        return analyse["evidence"]["result"]
    if nom == "controle_qualite":
        return diagnostic(df,donnees)
    if nom == "examiner_colonnes":
        return examiner_colonnes(df,donnees)
    if nom == "compter_doublons":
        return compter_doublons(df,donnees,args.get("colonnes"))
    if nom == "variation_annuelle_prix":
        return variation_annuelle_prix(df,donnees,args["lieu_col"],args["lieu_val"],args["mesure"],
                                       args["produit_col"],args["unite_col"],args["date_col"])
    if nom == "proposer_nettoyage":
        return proposer_nettoyage(df,donnees,args.get("colonnes"))
    if nom == "appliquer_nettoyage":
        return appliquer_nettoyage(df,donnees,args["action"],args.get("confirm",False),args.get("colonnes"))
    raise ValueError("Outil non autorisé.")
