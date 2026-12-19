"""Profils industriels, énergétiques et fallback sans invention d'indicateurs."""
from .resultats import fr, kpi, constat, pourcentage, resultat
from .visualisation import graphique, repartition, temporel
from .schema import groupe_autorise
from .objectifs import analyser_objectif

def industrie(df, donnees):
    defaut = next((c for c in donnees.numeriques if "defaut" in c and "taux" not in c),None)
    production = next((c for c in donnees.numeriques if "production" in c or "quantite" in c),None)
    if not defaut or not production:
        return None
    paires = df[[defaut,production]].dropna()
    valides = paires[(paires[defaut]>=0)&(paires[production]>=paires[defaut]) & (paires[production]>0)]
    taux = pourcentage(valides[defaut].sum(),valides[production].sum())
    kpis = [kpi("Part des unités défectueuses",taux,"%",f"{fr(valides[defaut].sum())} défauts pour {fr(valides[production].sum())} unités produites. Vérifiez que chaque défaut correspond à une unité différente."),
            kpi("Unités non conformes",valides[defaut].sum() if len(valides) else None,"unités","Seuls les lots où le nombre de défauts ne dépasse pas la production sont inclus.")]
    groupe = next((c for c in df if groupe_autorise(c)),None)
    charts = []
    if groupe:
        charts.append(graphique("Défauts par groupe",repartition(df.loc[valides.index],groupe,defaut),"unités"))
    return resultat(kpis,charts,[constat("Qualité de production",f"{len(paires)-len(valides)} lots incohérents exclus du taux.")],
        [constat("Identifier les causes de non-conformité","Comparer les défauts aux volumes et conditions de production; ne pas conclure à une cause sans preuve.")],
        ["Interprétation : défauts = unités non conformes, production = unités totales. Confirmer ces définitions.",
         "Les lots incomplets ou incohérents sont exclus du taux."])

def energie(df, donnees):
    col = next((c for c in donnees.numeriques if "consommation" in c or "kwh" in c),None)
    if not col:
        return None
    v = df[col].dropna()
    unite = donnees.unites.get(col) or "unité source"
    kpis = [kpi("Valeur la plus élevée",v.max() if len(v) else None,unite,"La plus grande mesure enregistrée dans le fichier."),
            kpi("Valeur du milieu",v.median() if len(v) else None,unite,"La moitié des mesures se situe au-dessous de cette valeur ou à ce niveau, et l’autre moitié au-dessus ou à ce niveau.")]
    return resultat(kpis,[],[constat("Définition de la mesure à confirmer","Préciser si les valeurs sont des consommations par période, des compteurs cumulatifs ou des puissances.")],
        [constat("Recouper les pics avec le fonctionnement","Obtenir la durée, l'unité et les conditions de mesure.")],
        ["Pas de somme énergétique ni de comparaison de performance sans unité et granularité confirmées."])

def generique(df, donnees):
    objectif = analyser_objectif(df,donnees)
    if objectif is not None:
        return objectif
    # Ne présente pas les dimensions du fichier comme des KPI métier.
    return resultat([],[],[constat("Contexte métier insuffisant","Les en-têtes ne permettent pas d'identifier une mesure métier fiable.")],
        [constat("Préciser la décision recherchée","Indiquer le secteur, la signification des mesures, unités et périodes.")],
        ["Aucune agrégation métier automatique n'est proposée sans interprétation suffisamment claire."])


def catalogue_video(df, donnees):
    from .schema import ANNEES_SORTIE
    annee = next((c for c in donnees.numeriques if c in ANNEES_SORTIE),None)
    if not annee:
        return None
    annees = df[annee].dropna()
    indicateurs = [kpi("Entrées au catalogue",len(df),"","Une ligne par entrée du fichier. Les titres peuvent se répéter.")]
    graphiques = []
    genre = next((c for c in ("type","format","genre") if c in df and c not in donnees.numeriques),None)
    if genre and groupe_autorise(genre):
        valeurs = repartition(df,genre)
        graphiques.append(graphique("Répartition du catalogue",valeurs,"entrées","donut"))
        if valeurs and valeurs[0]["label"] not in {"Non renseigné","Autres (masqué)"}:
            indicateurs.append(kpi(f"Part de « {valeurs[0]['label']} »",pourcentage(valeurs[0]["value"],len(df)),"%",
                                    f"{int(valeurs[0]['value'])} entrées sur {len(df)}."))
    if len(annees):
        indicateurs.append(kpi("Première année de sortie",annees.min(),"",
                                f"Année de sortie connue pour {len(annees)} entrées sur {len(df)}."))
        indicateurs[-1]["format"]="year"
    if "date_added" in donnees.dates:
        graphiques.append(graphique("Ajouts au catalogue",temporel(df,"date_added"),"ajouts","line"))
    return resultat(indicateurs,graphiques,
        [constat("Catalogue disponible",f"{len(df)} entrées. " + (f"Les sorties renseignées vont de {int(annees.min())} à {int(annees.max())}." if len(annees) else "Les années de sortie sont inconnues."))],
        [constat("Distinguer sorties et ajouts","Utilisez les dates d’ajout pour suivre les acquisitions et les années de sortie pour étudier l’ancienneté des titres.")],
        ["Le nombre de titres ne renseigne pas sur les audiences."])


def botanique(df, donnees):
    from .resultats import nom
    espece = next((c for c in ("species","espece","especes") if c in df),None)
    mesures = [c for c in donnees.numeriques if any(m in c for m in ("petal","sepal"))]
    if not espece or not mesures:
        return None
    indicateurs = [kpi("Spécimens observés",len(df),"","Chaque ligne représente une observation à confirmer."),
                   kpi("Espèces recensées",df[espece].nunique(),"","Les espèces non renseignées sont exclues du décompte.")]
    graphiques = [graphique("Répartition des observations par espèce",repartition(df,espece),"observations","donut")]
    from .visualisation import etiquette_sure
    for c in mesures[:4]:
        valeurs = df.groupby(espece)[c].agg(["median","count"])
        valeurs = valeurs[valeurs["count"]>=3]
        if 2<=len(valeurs)<=12:
            points = [{"label":etiquette_sure(k),"value":float(v)} for k,v in valeurs["median"].items()]
            graphiques.append(graphique("Valeur du milieu par espèce · "+nom(c),points,donnees.unites.get(c,"")))
    return resultat(indicateurs,graphiques,
        [constat("Échantillon",f"{len(df)} observations pour {df[espece].nunique()} espèces renseignées.")],
        [constat("Comparer les espèces","Comparez les mêmes dimensions dans la même unité et vérifiez les effectifs de chaque espèce.")],
        ["Deux spécimens distincts peuvent avoir des mesures identiques. Vérifiez leurs identifiants avant toute suppression."])
