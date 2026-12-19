"""Orchestre un plan métier borné, puis complète avec des comparaisons locales."""
from .plan_adaptatif import catalogue, plan_local, valider
from .comparaison_adaptative import comparer
from .ratios_adaptatifs import ratio, part
from .association import associer
from .resultats import resultat, constat

def analyser_adaptatif(df, donnees, objectif):
    # Lorsque les mesures sont incompatibles, décrire les relevés eux-mêmes.
    contextes = ("unit", "unite", "currency", "devise", "pricetype", "price_type")
    multiples = [c for c in contextes if c in df and df[c].nunique() > 1]
    if multiples:
        from .visualisation import temporel, graphique, repartition
        from .resultats import kpi, nom
        from .schema import groupe_autorise
        from .inference import exclue
        groupes = [c for c in df if c not in contextes and groupe_autorise(c)
                   and not exclue(c) and c not in donnees.dates + donnees.numeriques
                   and 2 <= df[c].nunique() <= 100]
        mesures = [kpi("Relevés analysés", len(df), "", "Chaque ligne compte une fois, quelle que soit son unité.")]
        for c in (groupes + multiples)[:3]:
            mesures.append(kpi(f"Valeurs distinctes de « {nom(c)} »", df[c].nunique(), "",
                               f"Sur {int(df[c].count())} lignes renseignées."))
        charts = []
        dates = [c for c in donnees.dates if not exclue(c)]
        if dates:
            charts.append(graphique("Nombre de relevés dans le temps", temporel(df, dates[0]), "relevés", "line"))
        for c in (groupes + multiples)[:3]:
            charts.append(graphique(f"Relevés par {nom(c)}", repartition(df, c), "relevés", "donut"))
        champs = ", ".join(nom(c) for c in multiples)
        rapport = resultat(mesures, charts,
            [constat("Mesures à séparer", f"Plusieurs valeurs dans les colonnes {champs}. Les graphiques comptent les relevés.")],
            [constat("Comparer à unité égale", "Choisissez un même produit, une même unité et un même type de mesure avant de comparer les valeurs.")],
            ["Les nombres de relevés indiquent la fréquence des observations uniquement."])
        rapport["adaptive_mode"] = "local"
        return rapport
    infos = catalogue(donnees)
    demandes = valider(donnees.plan,infos)
    local = plan_local(infos,objectif)
    analyses = []
    deja = []
    ia_utilisee = False
    for choix in demandes+local:
        if choix in deja:
            continue
        deja.append(choix)
        try:
            op = choix["operation"]
            if op=="ratio":
                analyse = ratio(df,donnees,choix)
            elif op=="contribution":
                analyse = part(df,donnees,choix)
            elif op=="association":
                analyse = associer(df,donnees,choix)
            else:
                analyse = comparer(df,donnees,choix)
        except (ValueError,TypeError,KeyError):
            continue
        if analyse:
            analyses.append(analyse)
            ia_utilisee |= choix in demandes
        if len(analyses)>=4:
            break
    if not analyses:
        return None
    limites = ["Analyse adaptative exploratoire : définition, unité, granularité et représentativité doivent être confirmées.",
               "Les différences observées ne constituent pas une preuve causale ou une prévision.",
               "Aucun seuil métier, objectif ou montant manquant n'est inventé."]
    r = resultat([a["metric"] for a in analyses],[a["chart"] for a in analyses],
                 [a["finding"] for a in analyses],[a["action"] for a in analyses],limites)
    r["evidence"] = [a["evidence"] for a in analyses]
    r["adaptive_questions"] = [a["question"] for a in analyses]
    r["adaptive_mode"] = "ia" if ia_utilisee else "local"
    r["findings"].insert(0,constat("Analyse adaptée aux colonnes disponibles",
        "Plan proposé par IA, calculs effectués localement." if ia_utilisee else
        "Comparaisons exploratoires calculées localement; le contexte métier reste à confirmer."))
    if donnees.plan.get("status")=="indisponible":
        r["limits"].append("Fournisseur IA indisponible : plan local utilisé.")
    return r
