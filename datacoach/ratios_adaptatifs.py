"""Calculs conditionnels proposés par IA, avec contraintes de cohérence."""
from .comparaisons import ratios, contribution
from .resultats import nom, kpi, constat, fr
from .visualisation import graphique

def _pas_additif(nom):
    mots = ("taux","ratio","percent","pourcent","prix","price","score","note",
            "temperature","moyenne","average","median","stock","compteur","counter",
            "duree","duration","rendement","yield","vitesse","speed","rate")
    return any(mot in nom for mot in mots)

def ratio(df, donnees, choix):
    num, den = choix["measure"], choix["denominator"]
    if _pas_additif(num) or _pas_additif(den):
        return None
    # Sans unité explicite, seules les mesures entières sont candidates à un ratio de comptages.
    if not donnees.unites.get(num):
        if any(not df[c].dropna().mod(1).eq(0).all() for c in (num,den)):
            return None
    p = ratios(df,donnees,num,den,choix.get("group"))
    t = p["total"]
    if t["rate"] is None or t["used"]<3 or t["used"]<len(df)*0.6:
        return None
    note = ("Hypothèse proposée : le numérateur est un sous-ensemble du dénominateur, "
            "unités/périmètre à confirmer. Paires négatives, absentes ou incohérentes exclues.")
    groupes = [x for x in p["rows"] if x["used"]>=3 and x["rate"] is not None]
    return {
        "metric":kpi(f"Part de « {nom(num)} » dans « {nom(den)} »",t["rate"],"%",f"Calcul sur {t['used']} lignes sur {len(df)}. Vérifiez que le premier nombre fait partie du second."),
        "chart":graphique(f"Ratio {num} / {den} par groupe",
            [{"label":x["label"],"value":x["rate"]} for x in groupes[:7]],"%","bar",note) if len(groupes)>=2 else None,
        "finding":constat("Ratio pondéré à confirmer",
            f"Somme {num} ({fr(t['numerator'])}) / somme {den} ({fr(t['denominator'])}) : {fr(t['rate'])} %. {p['excluded']} lignes exclues."),
        "action":constat("Vérifier la définition du ratio",note),
        "evidence":{"id":"ratio_adaptatif","method":note,"result":p},
        "question":{"question":f"Que révèle le ratio {num} / {den} et quelles hypothèses faut-il vérifier avant de l'utiliser ?",
                    "context":"Ratio pondéré sur paires valides, définition métier à confirmer."}
    }

def part(df, donnees, choix):
    mesure, groupe = choix["measure"], choix["group"]
    if _pas_additif(mesure):
        return None
    p = contribution(df,donnees,mesure,groupe)
    if p["used"]<3 or p["used"]<len(df)*0.6 or p["categories"]<2:
        return None
    # Évite les résultats nominatifs sur de très petits groupes.
    if df.loc[df[mesure].notna(),groupe].value_counts(dropna=False).min()<3:
        return None
    x = p["rows"][0]
    note = "Hypothèse : la mesure est additive et les catégories ne se chevauchent pas. À confirmer."
    return {
        "metric":kpi(f"Première catégorie pour « {nom(mesure)} »",x["share"],"%",f"« {x['label']} » arrive en tête. Vérifiez que les valeurs peuvent être additionnées."),
        "chart":graphique(f"Contribution de {mesure} par {groupe}",
            [{"label":x["label"],"value":x["share"]} for x in p["rows"][:7]],"%","bar",note),
        "finding":constat("Concentration conditionnelle",f"{x['label']} représente {fr(x['share'])} % du total connu; {p['categories_80']} catégories sur {p['categories']} couvrent 80 %."),
        "action":constat("Examiner la dépendance aux catégories dominantes",note),
        "evidence":{"id":"contribution_adaptative","method":note,"result":p},
        "question":{"question":f"Quels risques de concentration de {mesure} dans {groupe} faut-il examiner ?",
                    "context":"Parts calculées; additivité et périmètre à confirmer."}
    }
