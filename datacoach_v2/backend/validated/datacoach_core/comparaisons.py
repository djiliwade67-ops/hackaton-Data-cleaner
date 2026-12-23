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


def compter_doublons(df, donnees, colonnes=None):
    """Compte les lignes identiques sur toutes les colonnes (doublons par défaut),
    ou sur les colonnes précisées. Ne modifie rien."""
    if colonnes is None:
        masque = df.duplicated(keep=False)
        colonnes_utilisees = list(df.columns)
    else:
        colonnes_utilisees = list(colonnes)
        invalides = [c for c in colonnes_utilisees if c not in df.columns]
        if invalides:
            raise ValueError("Colonnes inconnues: " + ", ".join(invalides))
        masque = df.duplicated(subset=colonnes_utilisees, keep=False)
    nombre = int(masque.sum())
    apercu = []
    if nombre:
        d = df.loc[masque].copy()
        for idx, ligne in d.head(8).iterrows():
            apercu.append({"ligne": int(idx),
                           "valeurs": {c: (str(ligne[c]) if pd.notna(ligne[c]) else None)
                                       for c in colonnes_utilisees[:6]}})
    return {"nombre": nombre, "colonnes": colonnes_utilisees, "lignes_touchees": nombre,
            "apercu": apercu,
            "note": "Lignes identiques sur toutes les colonnes (doublons par défaut), ou sur les colonnes précisées."}


def variation_annuelle_prix(df, donnees, lieu_col, lieu_val, mesure, produit_col, unite_col, date_col):
    """Variation annuelle du prix (médiane par année) pour un lieu, par produit et
    par unité. Signale les années incomplètes (< 12 mois observés). Ne mélange pas
    les produits ni les unités."""
    for c in (lieu_col, mesure, produit_col, unite_col, date_col):
        if c not in df.columns:
            raise ValueError("Colonne inconnue: " + c)
    if mesure not in donnees.numeriques:
        raise ValueError("La mesure doit être numérique.")
    sous = df[df[lieu_col].astype("string").str.casefold() == str(lieu_val).casefold()].copy()
    if len(sous) == 0:
        raise ValueError("Aucune observation pour ce lieu: " + str(lieu_val))
    sous["__annee"] = sous[date_col].dt.year
    sous = sous.dropna(subset=[mesure, "__annee", produit_col, unite_col])
    if len(sous) == 0:
        raise ValueError("Aucune valeur exploitable après nettoyage des absences.")
    lignes = []
    for (produit, unite), g in sous.groupby([produit_col, unite_col], dropna=False):
        g = g.dropna(subset=[mesure, "__annee"])
        if len(g) == 0:
            continue
        par_annee = g.groupby("__annee")[mesure].median()
        nb_obs = g.groupby("__annee").size()
        nb_mois = g.groupby("__annee")[date_col].apply(lambda s: s.dt.to_period("M").nunique())
        precedant = None
        for annee in sorted(par_annee.index):
            med = float(par_annee[annee])
            variation = None
            if precedant is not None and precedant > 0:
                variation = 100.0 * (med - precedant) / precedant
            complete = bool(nb_mois.get(annee, 0) >= 12)
            lignes.append({"produit": str(produit), "unite": str(unite), "annee": int(annee),
                           "mediane": med, "nb_observations": int(nb_obs[annee]),
                           "nb_mois": int(nb_mois.get(annee, 0)),
                           "complete": complete,
                           "variation_pct_annee_precedente": None if variation is None else round(variation, 2)})
            precedant = med
    lignes.sort(key=lambda x: (x["produit"], x["unite"], x["annee"]))
    incompletes = [{"produit": l["produit"], "unite": l["unite"], "annee": l["annee"],
                    "nb_mois": l["nb_mois"]} for l in lignes if not l["complete"]]
    return {"lieu": lieu_val, "mesure": mesure,
            "unite_de_reference": donnees.unites.get(mesure, ""),
            "lignes": lignes, "annees_incompletes": incompletes,
            "note": "Médiane du prix par année, par produit et unité (produits et unités non mélangés). "
                    "variation_pct_annee_precedente = évolution vs l'année précédente (None sur la première année observée). "
                    "Une année est incomplète si moins de 12 mois sont observés."}


def proposer_nettoyage(df, donnees, colonnes=None):
    """Liste les anomalies utiles et propose les nettoyages à effectuer, sans
    modifier les données. Stocke la proposition pour confirmation ultérieure."""
    actions = []
    suspects = len(getattr(donnees, "suspects", []) or [])
    if suspects:
        actions.append({"action": "supprimer_doublons_exacts", "titre": "Supprimer les doublons exacts",
                        "detail": f"{suspects} répétitions suspectes (lignes identiques sur toutes les colonnes) détectées. Elles seront supprimées de la copie de travail après votre confirmation."})
    for a in getattr(donnees, "anomalies", []) or []:
        t = a.get("titre", "")
        n = a.get("nombre", 0)
        det = a.get("detail", "")
        if "Dates" in t:
            actions.append({"action": "verifier_dates", "titre": t, "detail": det, "nombre": n})
        elif "devise" in t.lower() or "Devises" in t:
            actions.append({"action": "verifier_devises", "titre": t, "detail": det, "nombre": n})
        elif "ambigu" in t.lower() or "Montants" in t:
            actions.append({"action": "verifier_montants", "titre": t, "detail": det, "nombre": n})
        elif "Valeurs non exploitables" in t:
            actions.append({"action": "verifier_manquants", "titre": t, "detail": det, "nombre": n})
    donnees._nettoyage_en_attente = {"actions": actions, "source": "proposer_nettoyage"}
    if not actions:
        texte = "Aucun nettoyage utile n'a été détecté sur la copie de travail. Les données sont déjà propres selon les contrôles disponibles."
    else:
        lignes = ["Voici les nettoyages utiles détectés (rien n'est encore modifié) :"]
        for a in actions:
            lignes.append(f"- {a['titre']} : {a['detail']}")
        lignes.append("Dites « oui » pour confirmer et appliquer le(s) nettoyage(s).")
        texte = "\n".join(lignes)
    return {"actions": actions, "nombre_actions": len(actions), "proposition": texte,
            "en_attente": len(actions) > 0,
            "note": "Aucune donnée n'est modifiée tant que vous ne confirmez pas."}


def appliquer_nettoyage(df, donnees, action, confirm=False, colonnes=None):
    """Applique un nettoyage confirmé sur la copie de travail. Requiert confirm=True."""
    if not confirm:
        raise ValueError("Confirmation requise (confirm=true) avant de modifier les données.")
    appliquees = []
    if action == "supprimer_doublons_exacts":
        d = donnees.propre
        masque = d.duplicated(keep="first")
        nb = int(masque.sum())
        donnees.propre = d.loc[~masque].copy()
        donnees.suspects = [s for s in (donnees.suspects or []) if s in donnees.propre.index]
        appliquees.append({"action": action, "supprimes": nb, "lignes_restantes": int(len(donnees.propre))})
    else:
        raise ValueError("Action de nettoyage non supportée: " + str(action))
    donnees._nettoyage_en_attente = {"actions": [], "source": "applique"}
    return {"appliquees": appliquees,
            "note": "Nettoyage appliqué sur la copie de travail. Le fichier source n'est pas modifié."}
