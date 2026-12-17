"""Fonctions pures d'analyse; toutes les fonctions préservent le DataFrame."""
import re
from datetime import datetime
import pandas as pd
import analyseur


def _col(df, name):
    if name not in df.columns:
        raise KeyError(f"Colonne inconnue : {name}")
    return name


def _num(df, col):
    _col(df, col)
    clean, classes = analyseur.preparer_donnees(df)
    if col in classes["numeriques"] + classes["indicateurs"]:
        return pd.to_numeric(clean[col], errors="coerce")
    original=df[col].astype("string")
    devise=original.str.contains(r"(?i)fcfa|cfa|\bF\b",regex=True,na=False)
    texte=original.str.replace(r"(?i)fcfa|cfa|\bF\b","",regex=True)
    texte=texte.str.replace(r"[\s\u00a0]","",regex=True)
    for idx,valeur in texte.items():
        if not isinstance(valeur,str): continue
        if re.fullmatch(r"-?\d+[.,]\d{3}",valeur):
            texte.loc[idx]=re.sub(r"[.,]","",valeur) if devise.loc[idx] else pd.NA
    return analyseur.convertir_nombres(texte)


def _date(df, col):
    _col(df, col)
    formats=("%Y-%m-%d","%Y/%m/%d","%Y.%m.%d",
             "%d/%m/%Y","%d-%m-%Y","%d.%m.%Y",
             "%d/%m/%y","%d-%m-%y")
    def parse(v):
        if pd.isna(v): return pd.NaT
        if isinstance(v,(pd.Timestamp,datetime)): return pd.Timestamp(v)
        for fmt in formats:
            d=pd.to_datetime(str(v).strip(),format=fmt,errors="coerce")
            if pd.notna(d): return d
        return pd.to_datetime(v,dayfirst=True,errors="coerce")
    return pd.to_datetime(df[col].map(parse),errors="coerce")


def _period(dates, period):
    alias={"jour":"D","day":"D","mois":"M","month":"M","trimestre":"Q","quarter":"Q","annee":"Y","année":"Y","year":"Y"}
    if period not in alias:
        raise ValueError("Période invalide : jour, mois, trimestre ou annee.")
    return dates.dt.to_period(alias[period]).astype("string")


def _table(rows, columns=None):
    return {"columns": columns or (list(rows[0]) if rows else []), "rows": rows}


def agreger(df, mesure, operation="sum", groupes=None, date=None, periode=None, part=False):
    ops={"sum":"sum","total":"sum","mean":"mean","moyenne":"mean","count":"count","count_rows":"size","nunique":"nunique","min":"min","max":"max","median":"median","mediane":"median","std":"std"}
    if operation not in ops: raise ValueError(f"Opération inconnue : {operation}")
    if operation=="count_rows":
        v=pd.Series(1,index=df.index,dtype="int64")
    elif operation in ("count","nunique"):
        _col(df,mesure); v=df[mesure]
    else:
        v=_num(df,mesure)
    work=pd.DataFrame({"_v":v},index=df.index)
    keys=list(groupes or [])
    for c in keys: _col(df,c); work[c]=df[c].astype("string").fillna("Valeur manquante")
    if periode:
        if not date: raise ValueError("Indique la colonne date.")
        work["Période"]=_period(_date(df,date),periode); keys.append("Période")
    if keys:
        groupes_v=work.groupby(keys,dropna=False)["_v"]
        if operation=="count_rows": agg=work.groupby(keys,dropna=False)["_v"].size()
        elif ops[operation]=="sum": agg=groupes_v.sum(min_count=1)
        else: agg=groupes_v.agg(ops[operation])
        out=agg.reset_index(name="valeur")
        out=out.merge(groupes_v.count().reset_index(name="effectif"),on=keys)
        tailles=groupes_v.size().reset_index(name="_lignes")
        out=out.merge(tailles,on=keys)
        out["valeurs_exclues"]=out["_lignes"]-out["effectif"]
        out=out.drop(columns=["_lignes"])
        if part:
            total=v.sum()
            out["part_pct"]=(out.valeur/total*100).round(2) if total else 0
        cols=keys+["valeur","effectif","valeurs_exclues"]+(["part_pct"] if part else [])
        return _table(out.where(pd.notna(out),None).to_dict("records"),cols)
    result=len(df) if operation=="count_rows" else getattr(v,ops[operation])()
    return {"operation":operation,"mesure":mesure,
            "resultat":None if pd.isna(result) else float(result),
            "effectif":int(v.count()),"valeurs_exclues":int(v.isna().sum())}


def comparer_periodes(df, date, mesure, periode_1, periode_2, groupe=None, frequence="mois"):
    p=_period(_date(df,date),frequence)
    x=pd.DataFrame({"_p":p,"_v":_num(df,mesure)},index=df.index)
    keys=[]
    if groupe: _col(df,groupe); x[groupe]=df[groupe].astype("string").fillna("Valeur manquante"); keys=[groupe]
    if keys:
        wide=x.groupby(keys+["_p"])["_v"].sum(min_count=1).unstack("_p")
    else:
        wide=x.groupby("_p")["_v"].sum(min_count=1).to_frame().T
        wide.index=["Total"]
    a,b=str(periode_1),str(periode_2)
    if a not in wide or b not in wide: raise ValueError("Période absente; utilise le format AAAA-MM pour les mois.")
    rows=[]
    for k,row in wide.iterrows():
        va,vb=row[a],row[b]; delta=float(vb-va) if pd.notna(va) and pd.notna(vb) else None
        rows.append({"groupe":str(k),"periode_1":None if pd.isna(va) else float(va),"periode_2":None if pd.isna(vb) else float(vb),
                     "delta":delta,"pct":round(delta/va*100,2) if delta is not None and va else None,
                     "sens":"hausse" if delta is not None and delta>0 else "baisse" if delta is not None and delta<0 else "stable" if delta == 0 else "indéterminé"})
    return _table(rows)


def filtrer_agreger(df, mesure, operation="sum", filtre_col=None, filtre_val=None,
                    groupe=None, operateur="=", filtres=None):
    """Applique une ou plusieurs conditions puis calcule une agrégation."""
    conditions=list(filtres or [])
    if filtre_col:
        conditions.append({"colonne":filtre_col,"operateur":operateur,"valeur":filtre_val})
    subset=df
    for condition in conditions:
        col=condition.get("colonne")
        op=condition.get("operateur","=")
        val=condition.get("valeur")
        _col(subset,col)
        if val is None: raise ValueError(f"Valeur absente pour le filtre {col}.")
        if op=="periode":
            mask=_period(_date(subset,col),"mois")==str(val)
        elif op in (">",">=","<","<="):
            serie=_num(subset,col)
            try: seuil=float(str(val).replace(" ","").replace(",","."))
            except ValueError: raise ValueError(f"Seuil numérique invalide pour {col}.")
            mask={">":serie>seuil,">=":serie>=seuil,"<":serie<seuil,"<=":serie<=seuil}[op]
        elif op=="contient":
            mask=subset[col].astype("string").str.contains(str(val),case=False,na=False,regex=False)
        elif op=="=":
            mask=subset[col].astype("string").str.casefold()==str(val).casefold()
        else:
            raise ValueError(f"Opérateur invalide : {op}.")
        subset=subset.loc[mask]
    if subset.empty: return {"message":"Aucune ligne ne correspond aux filtres."}
    return agreger(subset,mesure,operation,[groupe] if groupe else None)


def classer(df, mesure, groupe, limite=5, sens="top", mode="classement", date=None, periode=None):
    _col(df,groupe)
    if mode=="non_vendus":
        if not date or not periode: raise ValueError("Indique une date et une période AAAA-MM.")
        periods=_period(_date(df,date),"mois")
        all_values=set(df[groupe].dropna().astype(str))
        sold=set(df.loc[periods==str(periode),groupe].dropna().astype(str))
        return _table([{"groupe":x,"statut":"aucune vente"} for x in sorted(all_values-sold)])
    subset=df
    if date and periode:
        periods=_period(_date(df,date),"mois")
        subset=df.loc[periods==str(periode)]
        if subset.empty: raise ValueError(f"Aucune donnée pour la période {periode}.")
    result=agreger(subset,mesure,"sum",[groupe])["rows"]
    result.sort(key=lambda r:r.get("valeur") or 0,reverse=sens=="top")
    return _table(result[:int(limite)])


def serie_temporelle(df,date,mesure,frequence="mois",groupe=None):
    return agreger(df,mesure,"sum",[groupe] if groupe else None,date,frequence)


def qualite(df):
    d=analyseur.analyser_donnees(df)
    return {"lignes":d["nombre_lignes"],"colonnes":d["nombre_colonnes"],"doublons":d["doublons"],
            "taux_manquantes_pct":d["taux_manquantes_global"],
            "valeurs_manquantes":[{"colonne":str(k),"nombre":int(v)} for k,v in d["valeurs_manquantes"].items()],
            "alertes":d["alertes"]}


def correlations(df,seuil=0.7):
    r=analyseur.analyser_correlations(df,seuil=seuil)
    lignes=r.get("relations_fortes",[])
    return {"columns":["variable_1","variable_2","correlation","sens"],
            "rows":lignes,"interpretation":r.get("interpretation",r.get("message",""))}



def kpi_ventes(df):
    """KPI métier calculés sur les ventes, sans exposer les lignes source."""
    if df is None or df.empty:
        return {"kpi": [], "constats": ["Le tableau est vide."]}
    colonnes={str(c).lower():c for c in df.columns}
    mesure=next((c for c in df.columns if "montant_total" in str(c).lower()),None)
    if mesure is None:
        mesure=next((c for c in df.columns if any(x in str(c).lower() for x in ("montant","revenue","chiffre_affaires","vente"))),None)
    if mesure is None:
        return {"kpi":[{"indicateur":"Lignes analysées","valeur":len(df)}],
                "constats":["Aucune colonne de montant reconnue pour calculer le chiffre d'affaires."]}
    valeurs=_num(df,mesure)
    valides=valeurs.dropna()
    total=float(valides.sum()) if len(valides) else 0.0
    lignes=[{"indicateur":"Ventes enregistrées","valeur":int(len(df)),"unite":"transactions"},
            {"indicateur":"Chiffre d'affaires interprétable","valeur":round(total,2),"unite":"FCFA"},
            {"indicateur":"Montants comptabilisés","valeur":int(valides.count()),"unite":"transactions"},
            {"indicateur":"Montants manquants ou ambigus","valeur":int(valeurs.isna().sum()),"unite":"transactions"},
            {"indicateur":"Montant moyen par vente connue","valeur":round(float(valides.mean()),2) if len(valides) else None,"unite":"FCFA"}]
    produit=next((c for c in df.columns if str(c).lower() in ("produit","product","article")),None)
    if produit:
        grp=pd.DataFrame({"groupe":df[produit].astype("string").fillna("Non renseigné"),"montant":valeurs})
        sommes=grp.groupby("groupe")["montant"].sum(min_count=1).dropna().sort_values(ascending=False)
        if not sommes.empty:
            lignes.extend([
                {"indicateur":"Produits distincts","valeur":int(df[produit].nunique()),"unite":"produits"},
                {"indicateur":"Produit n°1 en chiffre d'affaires","valeur":str(sommes.index[0]),"unite":f"{sommes.iloc[0]:,.0f} FCFA"},
                {"indicateur":"Part du produit n°1","valeur":round(float(sommes.iloc[0]/total*100),1) if total else None,"unite":"% du CA"},
            ])
    date=next((c for c in df.columns if "date" in str(c).lower()),None)
    serie_mensuelle=None
    if date:
        dates=_date(df,date)
        mois=dates.dt.to_period("M").astype("string")
        tab=pd.DataFrame({"mois":mois,"montant":valeurs}).dropna(subset=["mois"])
        serie_mensuelle=tab.groupby("mois")["montant"].sum(min_count=1).dropna().sort_index()
        if not serie_mensuelle.empty:
            mois_max=str(serie_mensuelle.idxmax())
            lignes.append({"indicateur":"Mois au CA le plus élevé","valeur":mois_max,"unite":f"{serie_mensuelle.max():,.0f} FCFA"})
            if len(serie_mensuelle)>1:
                debut,fin=serie_mensuelle.iloc[0],serie_mensuelle.iloc[-1]
                delta=float(fin-debut)
                pct=round(delta/float(debut)*100,1) if debut else None
                lignes.append({"indicateur":"Variation du premier au dernier mois","valeur":round(delta,2),"unite":f"FCFA; {pct}% " if pct is not None else "FCFA; pourcentage non calculable (base zéro)"})
    constats=[]
    if len(valeurs) and valeurs.isna().any():
        constats.append(f"{int(valeurs.isna().sum())} montant(s) manquant(s) ou ambigus sont exclus des KPI de chiffre d'affaires.")
    if produit and not sommes.empty and total:
        part=float(sommes.iloc[0]/total*100)
        if part>=50:
            constats.append(f"{sommes.index[0]} concentre {part:.1f}% du chiffre d'affaires interprétable.")
    if serie_mensuelle is not None and len(serie_mensuelle)>1:
        changements=serie_mensuelle.diff().dropna()
        if not changements.empty:
            hausse=changements.idxmax(); baisse=changements.idxmin()
            if changements.max()>0:
                constats.append(f"Plus forte hausse mensuelle: {hausse} (+{changements.max():,.0f} FCFA).")
            else:
                constats.append("Aucune hausse mensuelle nette n'apparaît dans les montants interprétables.")
            if changements.min()<0:
                constats.append(f"Plus forte baisse mensuelle: {baisse} ({changements.min():,.0f} FCFA).")
    if not constats: constats.append("Aucun signal métier fort n'a été établi par ces KPI.")
    return {"kpi":lignes,"constats":constats}

def rapport(df):
    r=analyseur.rapport_automatique(df); d=r.get("diagnostic",{}); s=r.get("statistiques",{})
    return {"lignes":d.get("nombre_lignes"),"colonnes":d.get("colonnes"),"alertes":d.get("alertes"),
            "analyses_proposees":r.get("analyses_proposees"),"limites":r.get("limites"),
            "statistiques_numeriques":s.get("numeriques",{}),"kpis":kpi_ventes(df)}
