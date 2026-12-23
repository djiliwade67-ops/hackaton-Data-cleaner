"""Routes supplémentaires, indépendantes de l'interface existante."""
from typing import Literal
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from . import sessions
from .nettoyage import preparer
from .planification_ia import planifier_si_necessaire
from .mapping import ROLES
from .registre import executer

router = APIRouter(prefix="/api",tags=["Analyse avancée"])

def obtenir(sid):
    s = sessions.obtenir(sid)
    if not s:
        raise HTTPException(404,"Session expirée.")
    return s

class Mapping(BaseModel):
    session_id: str
    remplacer: bool = False
    restauration: bool = False
    corrections: dict[str,str] = Field(default_factory=dict,max_length=100)

@router.get("/schema")
def schema(session_id: str):
    s = obtenir(session_id)
    return {"columns":s.donnees.source_schema,"roles":sorted(ROLES),
            "warning":"Vérifiez le sens, l'unité et la granularité avant de confirmer un rôle."}

@router.post("/mapping")
def mapping(demande: Mapping):
    """Crée une nouvelle session. Le client peut supprimer la précédente après confirmation du succès."""
    s = obtenir(demande.session_id)
    try:
        donnees = preparer(s.donnees.original,demande.corrections)
        from .analyse import analyser
        rapport = analyser(donnees,s.nom,objectif=s.objectif) if demande.restauration else planifier_si_necessaire(donnees,s.nom,s.objectif)
    except (ValueError,TypeError,KeyError) as erreur:
        raise HTTPException(422,str(erreur)) from erreur
    sid = sessions.creer(s.nom,donnees,s.objectif,demande.session_id if demande.remplacer else None)
    return {"session":sid,"report":rapport}

class DemandeAnalyse(BaseModel):
    session_id: str
    outil: str
    params: dict = Field(default_factory=dict,max_length=12)
    scenario: str = "current"

@router.post("/analyse")
def analyse(demande: DemandeAnalyse):
    s = obtenir(demande.session_id)
    try:
        params = demande.params
        if demande.outil in {"recommander_actions", "expliquer_recommandation", "planifier_action", "evaluer_cible", "comparer_recommandations"}:
            params = {"objectif":s.objectif, **params}
        resultat = executer(s.donnees,demande.outil,params,demande.scenario)
    except (ValueError,TypeError,KeyError,AttributeError) as erreur:
        raise HTTPException(422,str(erreur)[:200]) from erreur
    return {"tool":demande.outil,"scenario":demande.scenario,"result":resultat}


class Source(BaseModel):
    session_id: str
    scenario: Literal["current","without"] = "current"


class Paire(BaseModel):
    a: Source
    b: Source


@router.post("/rapprocher")
def croiser(demande: Paire):
    from .rapprochement import rapprocher
    a,b=demande.a,demande.b
    if a.session_id==b.session_id:
        raise HTTPException(422,"Sélectionnez deux fichiers différents.")
    gauche,droite=obtenir(a.session_id),obtenir(b.session_id)
    try:
        return rapprocher(gauche.donnees,droite.donnees,a.scenario,b.scenario)
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from exc


class Exploration(BaseModel):
    session_id: str
    scenario: Literal["current","without"]="current"
    secteur: str="auto"
    colonne: str=""
    valeur: str=""


@router.post("/explorer")
def explorer(demande: Exploration):
    from dataclasses import replace
    from .requete import dimensions, valeur_sure, table
    from .resultats import nom
    from .analyse import analyser
    s=obtenir(demande.session_id)
    d=s.donnees
    df=table(d,demande.scenario)
    options=[]
    for c in dimensions(d):
        if not 2<=df[c].nunique()<=100:
            continue
        valeurs=sorted({str(x) for x in df[c].dropna().unique() if valeur_sure(x)})
        if len(valeurs)>1:
            options.append({"column":c,"label":nom(c).capitalize(),"values":valeurs})
    if not demande.colonne:
        return {"options":options}
    if not any(o["column"]==demande.colonne and demande.valeur in o["values"] for o in options):
        raise HTTPException(422,"Ce filtre est indisponible dans le scénario actif.")
    serie=df[demande.colonne]
    subset=df.loc[serie.notna() & serie.astype(str).eq(demande.valeur)].copy()
    # Conserver les types et unités du fichier complet. Le scénario est déjà appliqué.
    vue=replace(d,propre=subset,original=subset.copy(),suspects=[i for i in d.suspects if i in subset.index],
                anomalies=[],journal=[],plan={})
    try:
        rapport=analyser(vue,s.nom,demande.secteur,"current",s.objectif)
    except (ValueError,KeyError,TypeError,IndexError) as exc:
        raise HTTPException(422,"Ce sous-ensemble ne permet pas cette analyse.") from exc
    return {k:rapport[k] for k in ("metrics","charts","decision_metrics","decision_charts","rows","diagnostic","summary")}


class Objectif(BaseModel):
    session_id: str
    objectif: str=Field(min_length=1,max_length=1000)
    secteur: str="auto"
    scenario: Literal["current","without"]="current"


@router.post("/objectif")
def personnaliser(demande: Objectif):
    from dataclasses import replace
    from .analyse import analyser
    from .planification_ia import preparer_plan
    s=obtenir(demande.session_id)
    objectif=demande.objectif.strip()
    if not objectif:
        raise HTTPException(422,"Précisez un objectif.")
    d=replace(s.donnees,plan={})
    preparer_plan(d,objectif)
    try:
        rapport=analyser(d,s.nom,demande.secteur,demande.scenario,objectif)
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from exc
    sid=sessions.creer(s.nom,d,objectif,demande.session_id)
    return {"session":sid,"report":rapport,"mode":"ia" if d.plan.get("status")=="ia" else "local"}
