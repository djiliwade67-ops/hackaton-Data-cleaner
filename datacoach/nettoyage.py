"""Copie de travail, journal et anomalies; jamais de remplacement par moyenne."""
from dataclasses import dataclass, field
from .mapping import correspondances, decrire
from .doublons import controler
from .statuts import harmoniser
from .devises import identifier, retirer, reconnaitre
from .mesures_derivees import calculer_ventes
from .inference import type_observe
import pandas as pd
from .formats import texte_propre, nombre, date, convention_date
from .schema import ANNEES_SORTIE, nombre_colonne, devise_colonne, date_colonne, personnel

@dataclass
class Donnees:
    original: pd.DataFrame
    propre: pd.DataFrame
    numeriques: list
    dates: list
    unites: dict
    journal: list
    anomalies: list
    suspects: list
    mapping: dict = field(default_factory=dict)
    source_schema: list = field(default_factory=list)
    derivees: dict = field(default_factory=dict)
    types_inferes: dict = field(default_factory=dict)
    plan: dict = field(default_factory=dict)

def preparer(original, corrections=None):
    mapping = correspondances(original.columns, corrections)
    propre = original.rename(columns=mapping).copy(deep=True)
    journal, anomalies, numeriques, dates, unites = [], [], [], [], {}
    types_inferes = {}
    for col in propre:
        brut = propre[col].map(texte_propre)
        propre[col] = brut
        if not date_colonne(col) and not nombre_colonne(col):
            type_detecte = type_observe(col, brut)
            if type_detecte:
                types_inferes[col] = type_detecte
                journal.append({"colonne":col,"detail":f"Type {type_detecte} inféré des formats; signification et unité à confirmer."})
        if date_colonne(col) or types_inferes.get(col)=="date":
            convention = convention_date(brut)
            paires = [date(v, convention) for v in brut]
            propre[col] = pd.to_datetime([v for v,_ in paires])
            dates.append(col)
            erreurs = sum(s in {"ambigu","invalide"} for _,s in paires)
            journal.append({"colonne":col,"detail":f"Dates normalisées; convention {convention or 'non déterminée'}."})
            if erreurs:
                anomalies.append({"titre":f"Dates à vérifier — {col}","nombre":erreurs,"detail":"Dates ambiguës ou invalides exclues des analyses temporelles."})
        elif nombre_colonne(col) or types_inferes.get(col)=="nombre":
            source = next((c for c,r in mapping.items() if r==col),col)
            devises = identifier(source,brut) if devise_colonne(col) else set()
            devise = next(iter(devises)) if len(devises)==1 else ""
            fcfa = devise in {"FCFA","XOF","XAF"}
            if len(devises)>1:
                # On ne peut pas agréger les montants de monnaies différentes.
                paires = [(None,"invalide") if pd.notna(v) else (None,"absent") for v in brut]
                anomalies.append({"titre":f"Devises mélangées — {col}","nombre":int(brut.notna().sum()),
                    "detail":"Montants exclus; séparer les devises ou fournir un taux de conversion documenté."})
            else:
                paires = [nombre(retirer(v,devise),fcfa) if devise_colonne(col) or not reconnaitre(v) else (None,"invalide") for v in brut]
            if col in ANNEES_SORTIE:
                paires = [(None,"invalide") if v is not None and (not 1000 <= v <= 9999 or int(v)!=v)
                           else (v,s) for v,s in paires]
            propre[col] = pd.to_numeric([v for v,_ in paires], errors="coerce")
            numeriques.append(col)
            unites[col] = devise or ("kWh" if "kwh" in col else "")
            if col.startswith(("sepal","petal")) and col.endswith(("mm","cm")):
                unites[col] = col[-2:]
            ambigu = sum(s in {"ambigu","invalide"} for _,s in paires)
            convention = sum(s == "convention_fcfa" for _,s in paires)
            journal.append({"colonne":col,"detail":f"Nombres convertis; {convention} formats à milliers interprétés selon la convention FCFA."})
            if ambigu:
                anomalies.append({"titre":f"Montants ou nombres ambigus — {col}","nombre":ambigu,"detail":"Valeurs exclues des calculs, à vérifier dans la source."})
            if "stock" in col:
                neg = int((propre[col] < 0).sum())
                if neg:
                    anomalies.append({"titre":"Stocks négatifs","nombre":neg,"detail":"Écarts à vérifier; conservés dans la copie, exclus du stock positif."})
        elif not personnel(col) and "statut" in col:
            propre[col] = brut.map(lambda v: harmoniser(v,col))
    propre, suspects, trace, ecarts = controler(original.rename(columns=mapping), propre)
    journal.extend(trace)
    anomalies.extend(ecarts)
    for col in propre:
        n = int(propre[col].isna().sum())
        if n and (col in numeriques or col in dates):
            anomalies.append({"titre":f"Valeurs non exploitables — {col}","nombre":n,"detail":"Absences ou formats non validés; jamais imputés."})
    if {"prix_unitaire","quantite","montant_total"}.issubset(propre):
        t = propre[["prix_unitaire","quantite","montant_total"]].dropna()
        meme_unite = unites.get("prix_unitaire")==unites.get("montant_total")
        ecarts = int(((t.prix_unitaire*t.quantite-t.montant_total).abs()>0.01).sum()) if meme_unite else 0
        if not meme_unite:
            anomalies.append({"titre":"Unités de prix et montant différentes","nombre":len(t),"detail":"Contrôle prix × quantité impossible avant confirmation des devises."})
        if ecarts:
            anomalies.append({"titre":"Prix × quantité incohérent","nombre":ecarts,"detail":"Vérifier remises, taxes et erreurs; montants conservés sous réserve."})
    derivees = calculer_ventes(propre,numeriques,unites,journal,anomalies)
    return Donnees(original.copy(deep=True),propre,numeriques,dates,unites,journal,anomalies,suspects,mapping,decrire(original.columns,mapping),derivees,types_inferes)
