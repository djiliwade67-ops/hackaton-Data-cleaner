"""Outils d'agrégation bornés : aucun accès aux lignes source ni exécution de code."""
from .additivite import exiger_additive
import pandas as pd
from .schema import groupe_autorise, personnel
from .visualisation import etiquette_sure

def agreger(donnees, args, scenario="current"):
    df=donnees.propre
    if scenario=="without":
        df=df.drop(index=donnees.suspects,errors="ignore")
    mesure=args.get("measure")
    operation=args.get("operation","sum")
    groupes=args.get("groups",[])
    filtres=args.get("filters",[])
    date=args.get("date")
    if not isinstance(groupes,list) or len(groupes)>2 or any(c not in df or not groupe_autorise(c) for c in groupes):
        raise ValueError("Groupes autorisés : catégories métier non personnelles (maximum deux).")
    if not isinstance(filtres,list) or len(filtres)>3:
        raise ValueError("Filtres invalides.")
    if len(set(groupes)) != len(groupes):
        raise ValueError("Groupes répétés.")
    taille_source = len(df)
    for filtre in filtres:
        if not isinstance(filtre,dict):
            raise ValueError("Filtre invalide.")
        col=filtre.get("column")
        if col not in df or not groupe_autorise(col):
            raise ValueError("Filtre non autorisé.")
        df=df[df[col].astype("string").str.casefold()==str(filtre.get("value","")).casefold()]
    if operation not in {"sum","mean","median","min","max","count"}:
        raise ValueError("Opération non autorisée.")
    if operation!="count" and mesure not in donnees.numeriques:
        raise ValueError("Mesure numérique inconnue.")
    if operation == "sum":
        exiger_additive(mesure)
    travail=pd.DataFrame(index=df.index)
    if operation=="count":
        travail["valeur"]=1
    else:
        travail["valeur"]=df[mesure]
    for i,col in enumerate(groupes):
        travail[f"g{i}"]=df[col].fillna("Non renseigné").map(etiquette_sure)
    cles=[f"g{i}" for i in range(len(groupes))]
    apres_filtres = len(travail)
    if date:
        if date not in donnees.dates:
            raise ValueError("Date inconnue.")
        travail["periode"]=df[date].dt.strftime("%Y-%m")
        travail=travail.dropna(subset=["periode"])
        cles.append("periode")
    op="sum" if operation=="count" else operation
    if cles:
        g=travail.groupby(cles,dropna=False)["valeur"]
        serie=g.sum(min_count=1) if op=="sum" else g.agg(op)
        comptes=g.count()
        nombre_groupes = int(serie.notna().sum())
        lignes=[]
        for cle,valeur in serie.dropna().sort_values(ascending=operation=="min").head(20).items():
            valeurs=list(cle) if isinstance(cle,tuple) else [cle]
            lignes.append({"group":valeurs,"value":float(valeur),"used":int(comptes.loc[cle])})
    else:
        nombre_groupes = 1
        s=travail["valeur"].dropna()
        lignes=[{"value":float(s.agg(op)) if len(s) else None,"used":len(s)}]
    return {"rows":lignes,"measure":mesure,"operation":operation,"groups":groupes,"monthly":bool(date),
            "unit":donnees.unites.get(mesure,""),"excluded":int(travail.valeur.isna().sum()),
            "filtered_out":taille_source-apres_filtres,"missing_dates":apres_filtres-len(travail),
            "groups_total":nombre_groupes,"truncated":nombre_groupes>20,
            "note":"Maximum 20 agrégats; valeurs absentes exclues; pas de conclusion causale."}

def schema_outils(donnees):
    from .requete import dimensions, mesures
    return {"numeric":mesures(donnees),"dates":donnees.dates,"derived":donnees.derivees,
            "units":donnees.unites,"inferred_types":donnees.types_inferes,
            "groups":dimensions(donnees)}

OUTIL_AGREGATION = {
    "type":"function","function":{
        "name":"agreger","description":"Calcule des agrégats métier, comparaisons groupées ou séries mensuelles sur les données nettoyées.",
        "parameters":{"type":"object","properties":{
            "measure":{"type":"string"},
            "operation":{"type":"string","enum":["sum","mean","median","min","max","count"]},
            "groups":{"type":"array","items":{"type":"string"}},
            "date":{"type":"string"},
            "filters":{"type":"array","items":{"type":"object","properties":{"column":{"type":"string"},"value":{"type":"string"}},"required":["column","value"]}}
        },"required":["operation"]}
    }
}
