"""Requêtes tabulaires contrôlées, indépendantes du secteur et du fichier."""
from .additivite import exiger_additive
import re
import pandas as pd
from .schema import normaliser, personnel, groupe_autorise
from .inference import exclue
from .visualisation import etiquette_sure

def dimensions(d):
    cols=[]
    for c in d.propre:
        if exclue(c) or c in d.numeriques or c in d.dates:
            continue
        if groupe_autorise(c):
            cols.append(c)
            continue
        # Une catégorie inconnue répétée et courte peut être interrogée, sans attribuer
        # de rôle métier. Les textes libres, identifiants et champs sensibles restent exclus.
        if set(c.split("_")) & {"text","texte","comment","commentaire","description","note","notes",
                                 "address","contact","nom","name","user","person","patient","diagnosis","health",
                                 "religion","ethnicity","vendeur","agent","client","beneficiaire","responsable","prenom","nationality","gender","sex","identity","account","bank"}:
            continue
        series=d.propre[c].dropna().astype(str)
        n=series.nunique()
        if 2<=n<=500 and (n*2<=len(series) or n<=30):
            unique=series.unique()
            if all(valeur_sure(v) and len(v)<=40 and re.fullmatch(r"[\w -]+",v) and not re.fullmatch(r"\d+",v) for v in unique):
                cols.append(c)
    return cols

def mesures(d):
    return [c for c in d.numeriques if not exclue(c)]

def table(d, scenario):
    if scenario not in {"current","without"}:
        raise ValueError("Scénario inconnu.")
    return d.propre.drop(index=d.suspects,errors="ignore") if scenario=="without" else d.propre

def norm(v):
    return normaliser(v).replace("_"," ")

def valeur_sure(v):
    return etiquette_sure(v)==str(v) and not re.search(r"https?://|[\r\n]|\b\d{3}[- .]\d{3}[- .]\d{3,4}\b",str(v),re.I)

def chercher(d,args,scenario="current"):
    col=args.get("column")
    texte=norm(args.get("query",""))
    if col not in dimensions(d) or not texte:
        raise ValueError("Indiquez une catégorie autorisée et un texte à rechercher.")
    s=table(d,scenario)[col].dropna().astype(str).value_counts()
    result=[{"value":v,"count":int(n)} for v,n in s.items() if valeur_sure(v) and texte in norm(v)]
    return {"column":col,"matches":result[:30],"total_matches":len(result),"truncated":len(result)>30}

def filtrer(d,df,filters):
    cats=dimensions(d)
    nums=mesures(d)
    dates=[c for c in d.dates if not personnel(c)]
    if not isinstance(filters,list) or len(filters)>8:
        raise ValueError("Filtres invalides.")
    for f in filters:
        if not isinstance(f,dict): raise ValueError("Filtre invalide.")
        col=f.get("column"); cmp=f.get("operator","eq"); val=f.get("value")
        if col not in cats+nums+dates: raise ValueError("Filtre sur colonne non autorisée.")
        s=df[col]
        if col in cats:
            if cmp not in {"eq","ne","contains"} or not isinstance(val,str) or not val.strip(): raise ValueError("Filtre texte invalide.")
            v=norm(val); t=s.map(lambda x:norm(x) if pd.notna(x) else None)
            mask=t.eq(v) if cmp=="eq" else t.ne(v) if cmp=="ne" else t.str.contains(v,regex=False,na=False)
        else:
            if col in dates:
                if not isinstance(val,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",val): raise ValueError("Utilisez une date AAAA-MM-JJ.")
                v=pd.Timestamp(val)
            else:
                v=float(val)
                if not pd.notna(v) or abs(v)>1e100: raise ValueError("Nombre invalide.")
            if cmp not in {"eq","ne","gt","ge","lt","le"}: raise ValueError("Comparateur invalide.")
            mask=getattr(s,cmp)(v)
        df=df.loc[s.notna() & mask.fillna(False)]
    return df

def requete(d,args,scenario="current",*,chronologique=False):
    df=table(d,scenario)
    total=len(df)
    cats=dimensions(d)
    nums=mesures(d)
    dates=[c for c in d.dates if not personnel(c)]
    op=args.get("operation")
    measure=args.get("measure")
    groups=args.get("groups",[])
    filters=args.get("filters",[])
    dategrain=args.get("date_grain","day")
    limit=args.get("limit",50 if dategrain=="auto" else 10)
    ordre=args.get("order","asc" if op=="min" else "desc")
    if op not in {"min","max","mean","median","sum","count","distinct_count"}:
        raise ValueError("Opération inconnue.")
    if not isinstance(groups,list) or len(groups)>4 or len(set(groups))!=len(groups) or any(c not in cats+dates for c in groups):
        raise ValueError("Dimensions invalides (4 maximum, catégories non personnelles ou dates).")
    if op=="distinct_count":
        if measure not in cats+nums+dates: raise ValueError("Colonne inconnue.")
    elif op!="count" and measure not in nums: raise ValueError("Mesure inconnue.")
    elif op=="count" and measure is not None and measure not in cats+nums+dates: raise ValueError("Colonne inconnue.")
    if not isinstance(filters,list) or len(filters)>8 or not isinstance(limit,int) or not 1<=limit<=50 or ordre not in {"asc","desc","chronological"} or dategrain not in {"day","month","year","auto"}:
        raise ValueError("Filtres, tri, limite ou granularité invalides.")
    if op == "sum":
        exiger_additive(measure)
    df=filtrer(d,df,filters)
    filtered=len(df)
    groupes_dates=[c for c in groups if c in dates]
    if dategrain=="auto":
        # Choisir une granularité couvrant autant que possible toute la période observée.
        dategrain="month"
        if any(df[c].dt.to_period("M").nunique()>limit for c in groupes_dates):
            dategrain="year"
        chronologique=bool(groupes_dates)
    if ordre=="chronological":
        if not groupes_dates:
            raise ValueError("Le tri chronologique nécessite un regroupement par date.")
        chronologique=True
    # Ne mélange pas des unités, devises ou types de prix différents sans avertissement.
    context={}
    for c in cats:
        if any(w in c.split("_") for w in {"unit","unite","currency","devise","pricetype","priceflag"}):
            vs=[str(x) for x in df[c].dropna().unique() if valeur_sure(x)]
            if vs: context[c]={"values":vs[:12],"distinct":int(df[c].nunique())}
    if op in {"min","max","mean","median","sum"} and any(v["distinct"]>1 and c not in groups for c,v in context.items() if c in {"unit","unite","currency","devise"}):
        return {"error":"Unités ou devises différentes : filtrez ou regroupez par unité/devise avant comparaison.","context":context,"matched":filtered}
    work=pd.DataFrame(index=df.index)
    for c in groups:
        if c in dates:
            work[c]=df[c].dt.strftime({"day":"%Y-%m-%d","month":"%Y-%m","year":"%Y"}[dategrain])
        else:
            work[c]=df[c].map(lambda v:str(v) if pd.notna(v) and valeur_sure(v) else None)
    key="_value"
    work[key]=1 if op=="count" and measure is None else df[measure]
    # Grouper par catégories et date rend les extrêmes contextualisés, sans exporter les lignes.
    used=work.dropna(subset=groups+[key])
    def agg(s):
        if op=="count": return s.count()
        if op=="distinct_count": return s.nunique()
        return getattr(s,op)()
    rows=[]
    if groups:
        groupby=used.groupby(groups,dropna=False)[key]
        series=groupby.agg(agg)
        if chronologique:
            series=series.sort_index(ascending=False)
        else:
            series=series.sort_values(ascending=ordre=="asc",kind="stable")
        counts=groupby.size()
        extrait=series.head(limit)
        if chronologique:
            extrait=extrait.sort_index()
        for g,v in extrait.items():
            labels=list(g) if isinstance(g,tuple) else [g]
            rows.append({"group":dict(zip(groups,labels)),"value":float(v),"used":int(counts.loc[g])})
        n=len(series)
        # Total et parts calculés sur tous les groupes, avant la limite d'affichage.
        total_groupes=None
        if op in {"sum","count"} and len(series) and series.ge(0).all() and series.sum()>0:
            total_groupes=float(series.sum())
            for row,v in zip(rows,extrait):
                row["share_pct"]=round(float(v)/total_groupes*100,2)
        ties=int(series.eq(series.iloc[0]).sum()) if n else 0
    else:
        rows=[{"group":{},"value":float(agg(used[key])) if len(used) or op in {"count","distinct_count"} else None,"used":len(used)}]
        n=1; ties=1 if len(used) else 0
    resultat={"operation":op,"measure":measure,"unit":d.unites.get(measure,""),"groups":groups,"rows":rows,
            "matched":filtered,"excluded":filtered-len(used),"source_rows":total,"groups_total":n,
            "truncated":n>limit,"first_value_ties":ties,"context":context,"date_grain":dategrain,
            "chronological":chronologique,"observations_used":len(used),
            "note":"Calcul local sur le fichier actif; dates à la granularité choisie, données manquantes exclues."}
    if groups and total_groupes is not None:
        resultat["total"]=total_groupes
    return resultat

def desc(nom,description,props,required):
    return {"type":"function","function":{"name":nom,"description":description,
        "parameters":{"type":"object","properties":props,"required":required,"additionalProperties":False}}}

STR={"type":"string"}
def enum(values): return {"type":"string","enum":values}
OUTILS_REQUETE=[
    desc("rechercher_categorie","Recherche les valeurs exactes d'une catégorie par texte (accents et casse ignorés), sur le fichier actif.",{"column":STR,"query":STR},["column","query"]),
    desc("interroger_donnees","Calcule sur toutes les lignes du fichier actif: filtres, agrégats et classement. Pour le nombre de relevés dans le temps, operation=count, groups=[colonne date], date_grain=auto, order=chronological, limit=50. Pour une granularité explicitement demandée, utilise day, month ou year. Pour un minimum contextualisé par lieu et date, operation=min, groups=[lieu,date], order=asc, date_grain=day.",{
        "operation":enum(["min","max","mean","median","sum","count","distinct_count"]),
        "measure":STR,"groups":{"type":"array","items":STR},
        "filters":{"type":"array","items":{"type":"object","properties":{"column":STR,"operator":enum(["eq","ne","contains","gt","ge","lt","le"]),"value":STR},"required":["column","operator","value"],"additionalProperties":False}},
        "order":enum(["asc","desc","chronological"]),"limit":{"type":"integer"},"date_grain":enum(["day","month","year","auto"])
    },["operation"])
]
