"""Séries agrégées choisies par rôle métier, jamais sur identifiants personnels."""
import re
import pandas as pd
from .schema import groupe_autorise, personnel

def etiquette_sure(valeur):
    texte = str(valeur)
    if len(texte) > 80 or "@" in texte or re.search(r"\d{7,}", texte):
        return "Autres (masqué)"
    return texte

def repartition(df, colonne, mesure=None, limite=7):
    if colonne not in df or not groupe_autorise(colonne):
        return []
    groupe = df[colonne].fillna("Non renseigné").map(etiquette_sure)
    if mesure is None:
        resultats = groupe.value_counts()
    else:
        resultats = df.groupby(groupe)[mesure].sum(min_count=1).dropna().sort_values(ascending=False)
    if len(resultats) > limite:
        premiers = resultats.iloc[:limite-1]
        reste = float(resultats.iloc[limite-1:].sum())
        paires = list(premiers.items()) + [("Autres catégories", reste)]
    else:
        paires = list(resultats.items())
    return [{"label":str(k),"value":float(v)} for k,v in paires]

def temporel(df, colonne, mesure=None, format_date="%Y-%m"):
    if colonne not in df or personnel(colonne):
        return []
    groupe = df[colonne].dt.strftime(format_date)
    if mesure is None:
        serie = groupe.value_counts().sort_index()
    else:
        serie = df.groupby(groupe)[mesure].sum(min_count=1).dropna().sort_index()
    if len(serie) > 24:
        # Regrouper les totaux déjà observés sans créer de périodes vides.
        serie = serie.groupby(serie.index.str[:4]).sum()
        if len(serie) > 24:
            annees = serie.index.astype(int)
            pas = (annees.max() - annees.min()) // 24 + 1
            debut = annees.min() + ((annees - annees.min()) // pas) * pas
            serie = serie.groupby([f"{a}–{min(a+pas-1, annees.max())}" for a in debut]).sum()
    return [{"label":str(k),"value":float(v)} for k,v in serie.items()]

def temporalite_ventes(df, colonne, mesure):
    dates = df.loc[df[mesure].notna(),colonne].dropna()
    if len(dates) and 2 <= dates.nunique() <= 24 and (dates.max()-dates.min()).days <= 31:
        return "Montants observés par jour", temporel(df,colonne,mesure,"%Y-%m-%d")
    serie = temporel(df,colonne,mesure)
    grain = "mois"
    if serie:
        label = serie[0]["label"]
        if "–" in label:
            grain = "période pluriannuelle"
        elif len(label) == 4:
            grain = "an"
    return f"Montants enregistrés par {grain}", serie

def graphique(titre, valeurs, unite="", type_graphique="bar", note=""):
    if not valeurs:
        return None
    if type_graphique == "donut" and (any(x["value"] < 0 for x in valeurs) or sum(x["value"] for x in valeurs) <= 0):
        type_graphique = "bar"
    return {"title":titre,"values":valeurs,"unit":unite,"type":type_graphique,"note":note}
