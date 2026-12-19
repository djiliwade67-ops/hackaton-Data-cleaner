"""Analyses comparatives réutilisables par le dashboard et les outils IA."""
from .additivite import exiger_additive
import pandas as pd
import math
from .schema import groupe_autorise
from .visualisation import etiquette_sure

def _mesure(donnees, mesure):
    if mesure not in donnees.numeriques:
        raise ValueError("Mesure numérique inconnue.")

    exiger_additive(mesure)

def _groupe(df, groupe):
    if groupe not in df or not groupe_autorise(groupe):
        raise ValueError("Dimension métier non autorisée.")
    return df[groupe].fillna("Non renseigné").map(etiquette_sure)

def contribution(df, donnees, mesure, groupe, maximum=20):
    """Pareto calculé sur toutes les catégories, sans effet du top N."""
    _mesure(donnees, mesure)
    groupes = _groupe(df, groupe)
    if groupes.isin(["Non renseigné", "Autres (masqué)"]).any():
        raise ValueError("Concentration incertaine : catégories manquantes ou masquées.")
    valeurs = df[mesure].dropna()
    if valeurs.empty or valeurs.lt(0).any() or valeurs.sum() <= 0:
        raise ValueError("Les parts exigent des valeurs non négatives et un total positif.")
    distribution = df.groupby(groupes)[mesure].sum(min_count=1).dropna().sort_values(ascending=False)
    total = float(distribution.sum())
    cumul = distribution.cumsum() / total * 100
    lignes = []
    for label, valeur in distribution.head(maximum).items():
        lignes.append({"label":str(label), "value":float(valeur),
                       "share":float(valeur/total*100), "cumulative":float(cumul[label])})
    seuil = int((cumul < 80).sum()) + 1
    return {"rows":lignes,"total":total,"categories":len(distribution),
            "categories_80":seuil,"used":len(valeurs),"excluded":len(df)-len(valeurs),
            "unit":donnees.unites.get(mesure,""),"measure":mesure,
            "group":groupe,"note":"80 % est un repère de concentration, pas une cible métier."}

def ratios(df, donnees, numerateur, denominateur, groupe=None):
    """Rapport de sommes sur paires cohérentes; pas une moyenne de taux."""
    _mesure(donnees, numerateur)
    _mesure(donnees, denominateur)
    unite_n = donnees.unites.get(numerateur,"")
    unite_d = donnees.unites.get(denominateur,"")
    if unite_n != unite_d:
        raise ValueError("Les deux mesures n’ont pas la même unité reconnue.")
    if numerateur == denominateur:
        raise ValueError("Les deux mesures doivent être différentes.")
    paires = df[[numerateur,denominateur]].dropna()
    paires = paires[(paires[numerateur]>=0)&(paires[denominateur]>0)&
                    (paires[numerateur]<=paires[denominateur])]
    def calcul(d):
        n, total = float(d[numerateur].sum()), float(d[denominateur].sum())
        return {"numerator":n, "denominator":total, "rate":100*n/total if total else None,
                "used":len(d)}
    lignes = []
    if groupe:
        etiquettes = _groupe(df,groupe)
        for label, data in paires.groupby(etiquettes.loc[paires.index]):
            lignes.append({"label":str(label), **calcul(data)})
        lignes.sort(key=lambda r:r["numerator"], reverse=True)
    return {"total":calcul(paires),"rows":lignes[:20],"excluded":len(df)-len(paires),
            "categories":len(lignes),"note":"Ratio pondéré de deux mesures de même unité et périmètre; interprétation métier à confirmer."}

def comparer_mois(df, donnees, mesure, date, debut, fin, groupe=None):
    _mesure(donnees, mesure)
    if date not in donnees.dates:
        raise ValueError("Colonne de date inconnue.")
    import re
    if not all(re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", m or "") for m in (debut,fin)) or debut >= fin:
        raise ValueError("Deux mois croissants au format AAAA-MM sont requis.")
    mois = df[date].dt.strftime("%Y-%m")
    selection = df.loc[mois.isin([debut,fin]), [mesure]].copy()
    selection["mois"] = mois.loc[selection.index]
    if groupe:
        selection["groupe"] = _groupe(df,groupe).loc[selection.index]
    def calcul(data):
        serie = data.groupby("mois")[mesure].sum(min_count=1)
        a,b = [float(serie[m]) if m in serie and pd.notna(serie[m]) else None for m in (debut,fin)]
        delta = b-a if a is not None and b is not None else None
        variation = 100*delta/a if delta is not None and a>0 else None
        if variation is not None and not math.isfinite(variation):
            variation = None
        return {"before":a,"after":b,"delta":delta,
                "variation_pct":variation,
                "before_used":int(data.loc[data.mois.eq(debut),mesure].count()),
                "after_used":int(data.loc[data.mois.eq(fin),mesure].count())}
    lignes = []
    if groupe:
        lignes = [{"label":str(label),**calcul(data)} for label,data in selection.groupby("groupe")]
        lignes.sort(key=lambda x:abs(x["delta"] or 0),reverse=True)
    return {"months":[debut,fin],"total":calcul(selection),"rows":lignes[:20],
            "categories":len(lignes),"missing_dates":int(df[date].isna().sum()),
            "unit":donnees.unites.get(mesure,""),"note":"Mois observés seulement : couverture, saisonnalité et périodes incomplètes à vérifier; absence ≠ zéro."}

def sensibilite(donnees, mesure=None):
    """Quantifie l'effet d'un scénario sans supprimer les lignes de la source."""
    base = donnees.propre
    autre = base.drop(index=donnees.suspects,errors="ignore")
    if mesure:
        _mesure(donnees,mesure)
        v1 = base[mesure].sum(min_count=1)
        v2 = autre[mesure].sum(min_count=1)
        observe = float(v1) if pd.notna(v1) else None
        simule = float(v2) if pd.notna(v2) else None
    else:
        observe, simule = len(base), len(autre)
    delta = simule-observe if simule is not None and observe is not None else None
    return {"observed":observe,"simulated":simule,"delta":delta,
            "suspects":len(donnees.suspects),"measure":mesure,
            "unit":donnees.unites.get(mesure,"") if mesure else "lignes",
            "note":"Scénario d'exclusion; ne prouve pas que les lignes sont des doublons ni qu'une perte existe."}
