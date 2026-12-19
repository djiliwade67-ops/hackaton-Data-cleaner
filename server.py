"""API FastAPI : import réel, analyse, scénario, conversation et export."""
from pathlib import Path
from typing import Literal
from io import StringIO
import csv
import pandas as pd
from zipfile import BadZipFile
from xlrd.biffh import XLRDError
from openpyxl.utils.exceptions import InvalidFileException
from xml.etree.ElementTree import ParseError
from fastapi import FastAPI, File, Form, UploadFile, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import agent
from datacoach.lecture import lire, TAILLE_MAX
from datacoach.nettoyage import preparer
from datacoach.analyse import analyser
from datacoach.planification_ia import planifier_si_necessaire
from datacoach import sessions
from datacoach.routes_analyse import router

RACINE=Path(__file__).resolve().parent
app=FastAPI(title="DataCoach",version="2.3.0")
app.include_router(router)
app.mount("/static",StaticFiles(directory=RACINE/"static"),name="static")

@app.get("/")
def accueil():
    return FileResponse(RACINE/"static/index.html",headers={"Cache-Control":"no-store"})

@app.get("/api/statut")
def statut():
    return {"mode":"ia" if agent.pret() else "local","fournisseur":agent.FOURNISSEUR,"modele":agent.MODELE}

@app.get("/api/exemples")
def exemples():
    return {"files":[p.name for p in sorted((RACINE/"data").glob("*.csv"))]}

def charger(nom, contenu, objectif, restauration=False):
    try:
        donnees=preparer(lire(nom,contenu))
        rapport=analyser(donnees,nom,objectif=objectif) if restauration else planifier_si_necessaire(donnees,nom,objectif)
    except (ValueError,TypeError,ImportError,KeyError,UnicodeError,BadZipFile,ParseError,OSError,XLRDError,InvalidFileException) as exc:
        raise HTTPException(422,f"Lecture ou analyse impossible : {str(exc)[:200]}") from exc
    sid=sessions.creer(nom,donnees,objectif)
    return {"session":sid,"report":rapport}

@app.post("/api/import")
def importer(fichier:UploadFile=File(...),objectif:str=Form("",max_length=1000),restauration:bool=Form(False)):
    contenu=fichier.file.read(TAILLE_MAX+1)
    if len(contenu)>TAILLE_MAX:
        raise HTTPException(413,"Fichier trop volumineux (20 Mo).")
    return charger(Path(fichier.filename or "").name,contenu,objectif,restauration)

@app.post("/api/exemple/{nom}")
def exemple(nom:str,objectif:str=Form("",max_length=1000),restauration:bool=Form(False)):
    p=RACINE/"data"/Path(nom).name
    if p.suffix!=".csv" or not p.is_file():
        raise HTTPException(404,"Exemple introuvable.")
    return charger(p.name,p.read_bytes(),objectif,restauration)

def session(sid):
    s=sessions.obtenir(sid)
    if s is None:
        raise HTTPException(404,"Session expirée. Réimportez le fichier.")
    return s

@app.get("/api/rapport")
def rapport(session_id:str,secteur:str="auto",scenario:str="current"):
    if scenario not in {"current","without"}:
        raise HTTPException(400,"Scénario inconnu.")
    s=session(session_id)
    try:
        return analyser(s.donnees,s.nom,secteur,scenario,s.objectif)
    except ValueError as exc:
        raise HTTPException(400,str(exc)) from exc

class Selection(BaseModel):
    date:str|None=None
    operation:Literal["count","mean","median","sum","min","max"]|None=None
    group:str|None=None
    measure:str|None=None

class Filtre(BaseModel):
    column:str
    operator:str="eq"
    value:str|int|float

class Calcul(BaseModel):
    operation:str
    measure:str|None=None
    groups:list[str]=Field(default_factory=list,max_length=4)
    filters:list[Filtre]=Field(default_factory=list,max_length=8)
    date_grain:str="day"
    visual:str="table"
    percent:bool=False
    order:str|None=None
    limit:int=Field(default=50,ge=1,le=50)

class Message(BaseModel):
    analysis:Calcul|None=None
    selection:Selection|None=None
    role:Literal["user","assistant"]
    content:str=Field(max_length=6000)

class Chat(BaseModel):
    selection:Selection|None=None
    local_only:bool=False
    session_id:str|None=None
    message:str=Field(min_length=1,max_length=4000)
    historique:list[Message]=Field(default_factory=list,max_length=20)
    secteur:str="auto"
    scenario:str="current"

@app.post("/api/chat")
def chat(demande:Chat):
    if not demande.message.strip():
        raise HTTPException(422,"Le message est vide.")
    s=session(demande.session_id) if demande.session_id else None
    if demande.scenario not in {"current","without"}:
        raise HTTPException(400,"Scénario inconnu.")
    historique=[x.model_dump(exclude_none=True) for x in demande.historique]
    if s:
        from datacoach.groupements import grouper
        from datacoach.enquete import enqueter
        selection = demande.selection.model_dump(exclude_none=True) if demande.selection else None
        from datacoach.suivi import reprendre
        resultat=reprendre(demande.message,historique,s.donnees,demande.scenario,selection or {})
        if resultat is None:
            resultat=enqueter(demande.message,s.donnees,demande.scenario,selection)
        if resultat is None:
            resultat=grouper(demande.message,historique,s.donnees,demande.scenario,selection)
        if resultat is not None:
            if demande.local_only:
                return resultat
            return agent.commenter_groupe(demande.message,s.donnees,demande.scenario,resultat)
    from datacoach.priorites import demande_conseil, conseiller
    if demande.local_only and s and demande_conseil(demande.message):
        try:
            rapport = analyser(s.donnees,s.nom,demande.secteur,demande.scenario,s.objectif)
        except ValueError as exc:
            raise HTTPException(400,str(exc)) from exc
        conseil = conseiller(demande.message,rapport)
        if conseil:
            return conseil
    if demande.local_only:
        if s:
            from datacoach.suivi import regularite
            suivi=regularite(demande.message,s.donnees,demande.scenario,selection or {})
            if suivi:
                return suivi
        from datacoach.chat_calcul import calculer
        try:
            plan={}
            resultat = calculer(demande.message,s.donnees,demande.scenario,strict=True,plan=plan) if s else None
        except (ValueError,TypeError,KeyError,AttributeError):
            resultat = None
        return {"answer":resultat or "Je ne trouve pas de calcul fiable pour cette question sur ce fichier.",
                "mode":"local","analysis":plan or None,"tools":["interroger_donnees"] if resultat else []}
    try:
        r=analyser(s.donnees,s.nom,demande.secteur,demande.scenario,s.objectif) if s else None
    except ValueError as exc:
        raise HTTPException(400,str(exc)) from exc
    if s:
        from datacoach.rapport import suivre_rapport
        suivi=suivre_rapport(demande.message,historique,r,s.donnees,demande.scenario,selection or {})
        if not suivi:
            from datacoach.suivi import regularite
            suivi=regularite(demande.message,s.donnees,demande.scenario,selection or {})
        if suivi:
            return suivi
    return agent.repondre(demande.message,historique,s.donnees if s else None,r,demande.scenario)

@app.delete("/api/fichier")
def supprimer(session_id:str):
    sessions.retirer(session_id)
    return {"ok":True}

@app.get("/api/export")
def exporter(session_id:str,scenario:str="current"):
    """CSV nettoyé du scénario sélectionné, formules neutralisées pour Excel."""
    if scenario not in {"current","without"}:
        raise HTTPException(400,"Scénario inconnu.")
    s=session(session_id)
    texte=StringIO()
    df=s.donnees.propre
    if scenario=="without":
        df=df.drop(index=s.donnees.suspects,errors="ignore")
    def proteger(v):
        if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@","\t","\r")):
            return "'"+v
        return v
    writer=csv.writer(texte,delimiter=";")
    writer.writerow([proteger(c) for c in df.columns])
    for ligne in df.itertuples(index=False,name=None):
        writer.writerow([proteger(x) if pd.notna(x) else "" for x in ligne])
    return Response(texte.getvalue().encode("utf-8-sig"),media_type="text/csv",
                    headers={"Content-Disposition":"attachment; filename=datacoach_nettoye.csv"})
