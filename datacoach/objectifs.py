"""Analyse transverse d'une mesure et d'une cible explicitement mappées."""
from .resultats import kpi, constat, resultat, pourcentage, fr
from .visualisation import graphique, etiquette_sure

def analyser_objectif(df, donnees):
    if "mesure" not in donnees.numeriques:
        return None
    cibles = [c for c in ("cible_minimale","cible_maximale") if c in donnees.numeriques]
    if len(cibles)!=1:
        return None
    colonne = cibles[0]
    minimum = colonne=="cible_minimale"
    paires = df[["mesure",colonne]].dropna()
    if paires.empty:
        return None
    ecart = (paires[colonne]-paires.mesure) if minimum else (paires.mesure-paires[colonne])
    hors = ecart.gt(0)
    taux = pourcentage(int((~hors).sum()),len(paires))
    kpis = [kpi("Part des objectifs atteints",taux,"%","Sur mesures et cibles renseignées"),
            kpi("Résultats qui manquent leur objectif",int(hors.sum()),"résultats",f"Sur {len(paires)} résultats avec un objectif connu."),
            kpi("Plus grand écart à combler",max(0,float(ecart.max())),"unité source","Quantité manquante pour atteindre le minimum." if minimum else "Dépassement de la limite autorisée.")]
    charts = []
    findings = [constat("Situation par rapport à l'objectif",
        f"{int(hors.sum())} observations sur {len(paires)} n'atteignent pas la cible; {len(df)-len(paires)} exclues.")]
    actions = [constat("Traiter les écarts documentés",
        "Confirmer que les mesures et cibles partagent la même unité, puis examiner les observations hors objectif.", "Prioritaire")]
    if "groupe" in df:
        labels = df.loc[paires.index,"groupe"].fillna("Non renseigné").map(etiquette_sure)
        rates = (~hors).groupby(labels).agg(["mean","size"])
        rates = rates[rates["size"]>=3].sort_values("mean")
        charts.append(graphique("Objectifs atteints par groupe",
                               [{"label":str(i),"value":float(row["mean"]*100)} for i,row in rates.iterrows()],
                               "%","bar","Au moins trois observations appariées; comparer aussi la couverture."))
        if len(rates):
            findings.append(constat("Groupe à examiner",f"{rates.index[0]} atteint {fr(rates.iloc[0]['mean']*100)} % des cibles sur {int(rates.iloc[0]['size'])} observations appariées."))
    return resultat(kpis,charts,findings,actions,
                    ["Le rôle de cible minimale ou maximale doit être confirmé par l'utilisateur. Les cibles ne sont jamais inventées.",
                     "Une observation compte une fois, sans pondération implicite. Les groupes ne démontrent pas de causalité."])
