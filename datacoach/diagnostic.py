"""Contrôles mesurables de couverture, sans prétendre mesurer tous les biais."""
from .schema import groupe_autorise
from .resultats import pourcentage, fr
from .visualisation import etiquette_sure

def examiner_colonnes(df, donnees):
    """Inventaire des colonnes autorisées, avec leurs rôles et valeurs disponibles."""
    from .requete import dimensions, mesures, personnel
    colonnes=[]
    roles=(("mesure",mesures(donnees)),("categorie",dimensions(donnees)),
           ("date",[c for c in donnees.dates if not personnel(c)]))
    for role,champs in roles:
        for colonne in champs:
            disponibles=int(df[colonne].notna().sum())
            colonnes.append({"column":colonne,"role":role,"available":disponibles,
                             "missing":len(df)-disponibles,"coverage_pct":pourcentage(disponibles,len(df)),
                             "unit":donnees.unites.get(colonne,"")})
    return {"columns":colonnes,"columns_total":len(colonnes),
            "role_counts":{role:len(champs) for role,champs in roles},"source_rows":len(df),
            "note":"Colonnes autorisées pour les analyses. Une valeur renseignée ne garantit pas sa fiabilité."}

def couverture(df, donnees):
    bilan = []
    for colonne in donnees.numeriques + donnees.dates:
        disponibles = int(df[colonne].notna().sum())
        bilan.append({"column":colonne, "available":disponibles,
                      "total":len(df), "coverage":pourcentage(disponibles,len(df))})
    return bilan

def examiner_biais(df, donnees):
    """Détecte des écarts de présence, pas des discriminations ni leur cause."""
    anomalies = []
    groupes = sorted(c for c in df if groupe_autorise(c) and 2 <= df[c].nunique(dropna=False) <= 20)
    mesures = sorted(c for c in donnees.numeriques if df[c].hasnans)
    if not mesures:
        return []
    presence = df[mesures].notna()
    for groupe in groupes:
        etiquettes = df[groupe].astype("string").fillna("Non renseigné").map(etiquette_sure)
        groupes_presence = presence.groupby(etiquettes)
        tailles = groupes_presence.size()
        couverture = groupes_presence.mean().loc[tailles >= 3] * 100
        for mesure in mesures:
            taux = couverture[mesure]
            if len(taux) >= 2 and taux.max() - taux.min() >= 20:
                anomalies.append({"gap":float(taux.max()-taux.min()),
                    "titre":f"Couverture différente selon {groupe} — {mesure}",
                    "nombre":int((tailles >= 3).sum()),
                    "detail":f"Écart de {fr(taux.max()-taux.min())} points entre groupes d'au moins trois lignes. Comparaison potentiellement biaisée par les absences."
                })
    return sorted(anomalies, key=lambda a: -a["gap"])[:5]

def diagnostic(df, donnees):
    colonnes = couverture(df, donnees)
    return {
        "coverage":colonnes,
        "rows_source":len(donnees.original),
        "rows_clean":len(donnees.propre),
        "rows_used":len(df),
        "exact_removed":len(donnees.original)-len(donnees.propre),
        "suspects":len(donnees.suspects),
        "bias_checks":examiner_biais(df, donnees),
        "warning":"Couverture observée seulement; représentativité, sélection et biais de mesure restent à vérifier."
    }
