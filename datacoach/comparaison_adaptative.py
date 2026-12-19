"""Comparaisons robustes : une médiane ne suppose pas une mesure additive."""
from .resultats import nom, kpi, constat, fr
from .visualisation import graphique, etiquette_sure

def comparer(df, donnees, choix):
    mesure = choix["measure"]
    temporel = choix["operation"] == "evolution"
    dimension = choix["date"] if temporel else choix["group"]
    if temporel:
        dates = df[dimension]
        jours = dates.dt.strftime("%Y-%m-%d")
        if 2 <= jours.nunique() <= 24:
            etiquettes = jours
        else:
            etiquettes = dates.dt.strftime("%Y-%m")
            if etiquettes.nunique() > 24:
                etiquettes = dates.dt.strftime("%Y")
    else:
        etiquettes = df[dimension].map(
            lambda v: etiquette_sure(v) if isinstance(v,str) else None)
    groupes = df[mesure].groupby(etiquettes)
    stats = groupes.agg(["median","count","size"])
    stats = stats[(stats["count"]>=3)&(stats["count"]/stats["size"]>=0.6)]
    if len(stats)<2 or len(stats)>30:
        return None
    if temporel:
        stats = stats.sort_index()
        if len(stats)>24:
            return None
        bas, haut = stats.iloc[0], stats.iloc[-1]
        delta = float(haut["median"]-bas["median"])
        titre = f"Changement de « {nom(mesure)} »"
        detail = f"De {stats.index[0]} à {stats.index[-1]}"
        constat_titre = "Évolution observée"
        action = "Vérifier la comparabilité des périodes et les changements de contexte."
    else:
        stats = stats.sort_values("median",ascending=False)
        haut, bas = stats.iloc[0], stats.iloc[-1]
        delta = float(haut["median"]-bas["median"])
        titre = f"Écart entre groupes pour « {nom(mesure)} »"
        detail = f"{stats.index[-1]} → {stats.index[0]}"
        constat_titre = "Contraste entre groupes"
        action = "Examiner les conditions, les volumes et la composition des groupes avant toute décision."
    unite = donnees.unites.get(mesure) or "unité source"
    lignes = [{"label":str(i),"value":float(v["median"]),"used":int(v["count"]),
               "total":int(v["size"])} for i,v in stats.iterrows()]
    utilises = sum(x["used"] for x in lignes)
    note = ("Médianes observées; groupes/périodes avec au moins 3 mesures et 60 % de couverture. "
            "Les comparaisons ne prouvent ni causalité, ni performance meilleure.")
    valeurs = lignes if temporel else lignes[:7]
    return {
        "metric":kpi(titre,delta,unite,f"{detail}. Les valeurs du milieu sont {fr(bas['median'])} et {fr(haut['median'])}."),
        "chart":graphique(f"Médiane de {mesure} par {dimension}",valeurs,unite,"line" if temporel else "bar",note),
        "finding":constat(constat_titre,
            f"{mesure} : écart de {fr(delta)} {unite} ({detail}), "
            f"sur {utilises}/{len(df)} lignes retenues. "
            f"Extrêmes comparés : {fr(bas['median'])} et {fr(haut['median'])}."),
        "action":constat(f"Approfondir {mesure}",action),
        "evidence":{"id":"comparaison_adaptative","method":note,
            "result":{"measure":mesure,"dimension":dimension,"rows":lignes,
                      "used":utilises,"excluded":len(df)-utilises,"note":detail}},
        "question":{"question":f"Comment interpréter les écarts de {mesure} selon {dimension}, et quels biais pourraient les expliquer ?",
                    "context":"Comparer les médianes, effectifs et couverture."}
    }
