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

OUTILS_RECOMMANDATIONS = [
    {"type":"function", "function":{"name":"recommander_actions",
        "description":"Classe les actions à examiner selon les données et l’objectif. Fournit justification, limites et identifiants.",
        "parameters":{"type":"object", "properties":{
            "objectif":{"type":"string"}, "limite":{"type":"integer","minimum":1,"maximum":10}},
            "required":[], "additionalProperties":False}}},
    description("expliquer_recommandation", "Explique une recommandation à partir de son identifiant retourné par recommander_actions.",
                ["id","objectif"], ["id"]),
    description("planifier_action", "Prépare les étapes d’une recommandation existante à valider. Responsable et échéance facultatifs, fournis par l’utilisateur.",
                ["id","objectif","responsable","echeance"], ["id"]),
    description("comparer_recommandations", "Compare le classement des recommandations avec et sans répétitions suspectes. Le retrait reste hypothétique.",
                ["objectif"], []),
    {"type":"function", "function":{"name":"comparer_scenarios",
        "description":"Compare les totaux du scénario courant et du scénario sans répétitions suspectes. Une mesure additive est facultative, sinon compte les lignes.",
        "parameters":{"type":"object", "properties":{"measure":{"type":"string"}}, "required":[], "additionalProperties":False}}},
    {"type":"function", "function":{"name":"evaluer_cible",
        "description":"Compare un indicateur décisionnel observé à une cible explicite de l’utilisateur. L’identifiant est de la forme indicateur-0 dans recommander_actions.",
        "parameters":{"type":"object", "properties":{"id":{"type":"string"}, "cible":{"type":"number"},
            "sens":{"type":"string","enum":["minimum","maximum"]}, "unite":{"type":"string"}, "objectif":{"type":"string"}},
            "required":["id","cible","sens","unite"], "additionalProperties":False}}},
]
OUTILS += OUTILS_RECOMMANDATIONS

def executer(donnees, nom, args, scenario="current"):
    if not isinstance(args,dict):
        raise ValueError("Les paramètres doivent être un objet.")
    if scenario not in {"current","without"}:
        raise ValueError("Scénario inconnu.")
    df = donnees.propre.drop(index=donnees.suspects,errors="ignore") if scenario=="without" else donnees.propre
    if nom == "comparer_recommandations":
        from .analyse import analyser
        from .recommandations import construire_recommandations, comparer_classements
        objectif = args.get("objectif", "")
        if not isinstance(objectif, str) or len(objectif) > 1000:
            raise ValueError("Objectif invalide.")
        rapports = [analyser(donnees, "données", scenario=s, objectif=objectif) for s in ("current", "without")]
        return comparer_classements(*(construire_recommandations(r, objectif, 10) for r in rapports))
    if nom == "comparer_scenarios":
        mesure = args.get("measure") or None
        if mesure is not None and not isinstance(mesure, str):
            raise ValueError("Mesure invalide.")
        resultat = sensibilite(donnees, mesure)
        return {**resultat, "scenarios":["current", "without"],
                "limite":"Simulation du retrait des répétitions suspectes, sans modification du fichier ni estimation d’un effet futur."}
    if nom in {"recommander_actions", "expliquer_recommandation", "planifier_action", "evaluer_cible"}:
        from .analyse import analyser
        from .recommandations import construire_recommandations, planifier_action, evaluer_cible
        objectif = args.get("objectif", "")
        limite = args.get("limite", 5)
        if not isinstance(objectif, str) or len(objectif) > 1000 or type(limite) is not int or not 1 <= limite <= 10:
            raise ValueError("Objectif ou limite invalide.")
        rapport = analyser(donnees, "données", scenario=scenario, objectif=objectif)
        resultat = construire_recommandations(rapport, objectif, 10 if nom != "recommander_actions" else limite)
        if nom == "evaluer_cible":
            import re
            ident = args.get("id")
            m = re.fullmatch(r"indicateur-(\d+)", ident) if isinstance(ident, str) else None
            mesures = rapport.get("decision_metrics", [])
            if not m or int(m[1]) >= len(mesures):
                raise ValueError("Identifiant d’indicateur inconnu.")
            indicateur = mesures[int(m[1])]
            if not args.get("unite") or args["unite"] != indicateur.get("unit"):
                raise ValueError("L’unité doit correspondre à celle de l’indicateur.")
            return evaluer_cible(indicateur, args.get("cible"), args.get("sens"))
        if nom in {"expliquer_recommandation", "planifier_action"}:
            choix = next((r for r in resultat["recommandations"] if r["id"] == args.get("id")), None)
            if not choix:
                raise ValueError("Recommandation inconnue pour ce scénario et cet objectif.")
            if nom == "planifier_action":
                return planifier_action(choix, args.get("responsable", ""), args.get("echeance", ""))
            return {"recommandation":choix, "scenario":scenario, "methode":resultat["methode"], "limite":resultat["limite"]}
        return resultat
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
