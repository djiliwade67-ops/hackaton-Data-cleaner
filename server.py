"""API FastAPI : import réel, analyse, scénario, conversation et export."""
from pathlib import Path
from contextlib import asynccontextmanager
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


@asynccontextmanager
async def duree_de_vie(app):
    with agent.creer_client_modele() as client:
        agent.client_partage=client
        try:
            yield
        finally:
            agent.client_partage=None


app=FastAPI(title="DataCoach",version="2.3.0",lifespan=duree_de_vie)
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
    pending_axis:str|None=None

class Message(BaseModel):
    analysis:Calcul|None=None
    selection:Selection|None=None
    role:Literal["user","assistant"]
    content:str=Field(max_length=6000)

class Chat(BaseModel):
    selection:Selection|None=None
    relance:Calcul|None=None
    conversation_id:str|None=Field(default=None, min_length=8, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    local_only:bool=False
    session_id:str|None=None
    message:str=Field(min_length=1,max_length=4000)
    historique:list[Message]=Field(default_factory=list,max_length=20)
    secteur:str="auto"
    scenario:str="current"

@app.post("/api/chat")
def chat(demande:Chat):
    from contextlib import nullcontext
    from datacoach import sessions
    from datacoach.conversation import interpreter, style_reponse, adapter_presentation
    if demande.scenario not in {"current", "without"}:
        raise HTTPException(400,"Scénario inconnu.")
    s = session(demande.session_id) if demande.session_id else None
    memoire = sessions.conversation(s, demande.conversation_id, demande.scenario) if s and demande.conversation_id else None
    with memoire.verrou if memoire else nullcontext():
        effective = demande
        if memoire and memoire.messages:
            effective = demande.model_copy(update={"historique":[Message(**m) for m in memoire.messages]})
        resultat, retour = (None, False)
        if memoire and not demande.relance:
            resultat, retour = interpreter(demande.message, memoire, s.donnees, demande.scenario)
        if resultat is None:
            jeton = style_reponse.set(memoire.style if memoire else "standard")
            try:
                resultat = traiter_chat(effective)
            finally:
                style_reponse.reset(jeton)
        if memoire:
            memoire.enregistrer(demande.message, resultat, s.donnees, demande.scenario, retour)
            resultat = adapter_presentation(resultat, memoire.style)
        resultat = ajouter_relances(effective, resultat)
        if s and isinstance(resultat.get("analysis"), dict):
            from datacoach.conversation import tracer
            resultat.setdefault("trace", tracer(s.donnees, demande.scenario, resultat["analysis"]))
        return resultat


def ajouter_relances(demande, resultat):
    if demande.session_id and not resultat.get("social"):
        from datacoach.relances import proposer_relances, relances_recommandations
        from datacoach.requete import norm
        s = session(demande.session_id)
        historique = [m.model_dump(exclude_none=True) for m in demande.historique]
        analyse = resultat.get("analysis")
        if not analyse and norm(demande.message).startswith(("et ", "par ", "selon ", "pour ", "affiche ", "graphique")):
            analyse = next((m.get("analysis") for m in reversed(historique) if m.get("analysis")), None)
        suggestions = relances_recommandations(resultat, historique, demande.message)
        resultat["relances"] = suggestions or proposer_relances(s.donnees, demande.scenario, analyse, s.objectif,
                                                                historique, demande.message)
    return resultat


def traiter_chat(demande:Chat):
    if not demande.message.strip():
        raise HTTPException(422,"Le message est vide.")
    s=session(demande.session_id) if demande.session_id else None
    if demande.scenario not in {"current","without"}:
        raise HTTPException(400,"Scénario inconnu.")
    if demande.relance:
        if not s:
            raise HTTPException(422,"Un fichier actif est requis pour cette relance.")
        from datacoach.relances import executer_relance
        try:
            return executer_relance(s.donnees, demande.scenario, demande.relance.model_dump(exclude_none=True))
        except (ValueError, TypeError, KeyError) as exc:
            raise HTTPException(422, str(exc)) from exc
    from datacoach.outils_generaux import traiter_demande
    general = traiter_demande(demande.message)
    if general:
        return general
    if s:
        from datacoach.recommandations import (demande_recommandations, construire_recommandations,
                                              formater_recommandations, identifiant_demande,
                                              plan_demande, planifier_action, comparaison_demandee)
        from datacoach.priorites import demande_conseil
        from datacoach.requete import norm
        if norm(demande.message).startswith(("comment interpreter les ecarts de ", "que revele le ratio ",
                                            "quels risques de concentration de ", "dans quelle mesure ")):
            from datacoach.relances import repondre_adaptatif
            rapport = analyser(s.donnees, s.nom, demande.secteur, demande.scenario, s.objectif)
            resultat = repondre_adaptatif(demande.message, rapport)
            if resultat:
                return resultat
        if comparaison_demandee(demande.message):
            from datacoach.registre import executer
            from datacoach.synthese import resume_local
            resultat = executer(s.donnees, "comparer_recommandations", {"objectif":s.objectif}, demande.scenario)
            return {"answer":resume_local([{"resultat":resultat}]), "mode":"local",
                    "tools":["comparer_recommandations"], "comparison":resultat}
        identifiant = identifiant_demande(demande.message)
        ident_plan = plan_demande(demande.message)
        if identifiant or ident_plan:
            rapport = analyser(s.donnees, s.nom, demande.secteur, demande.scenario, s.objectif)
            liste = construire_recommandations(rapport, s.objectif, 10)["recommandations"]
            r = next((x for x in liste if x["id"] == (identifiant or ident_plan)), None)
            if not r:
                return {"answer":"Recommandation inconnue pour ce scénario et cet objectif.", "mode":"local", "tools":[]}
            if ident_plan:
                plan = planifier_action(r)
                texte = f"**{plan['titre']}**\nResponsable · {plan['responsable']}\nÉchéance · {plan['echeance']}\n"
                texte += "\n".join(f"{i}. {etape}" for i, etape in enumerate(plan["etapes"], 1))
                return {"answer":texte + "\n" + plan["validation"], "mode":"local", "tools":["planifier_action"], "plan":plan}
            return {"answer":f"**{r['titre']}**\n{r['action']}\nJustification · {r['preuve']}\nLimite · {r['limite']}",
                    "mode":"local", "tools":["expliquer_recommandation"], "recommendation":r}
        if demande_recommandations(demande.message) or demande_conseil(demande.message):
            rapport = analyser(s.donnees, s.nom, demande.secteur, demande.scenario, s.objectif)
            recommandations = construire_recommandations(rapport, s.objectif)
            return {"answer":formater_recommandations(recommandations), "mode":"local",
                    "tools":["recommander_actions"], "recommendations":recommandations}
    historique=[x.model_dump(exclude_none=True) for x in demande.historique]
    reponse_ia=None
    r=None
    selection=demande.selection.model_dump(exclude_none=True) if demande.selection else {}
    if s:
        def rediger(resultat):
            if demande.local_only:
                return resultat
            return agent.commenter_groupe(demande.message,s.donnees,demande.scenario,resultat)

        from datacoach.suivi import reprendre
        suivi=reprendre(demande.message,historique,s.donnees,demande.scenario,selection)
        if suivi is not None:
            return rediger(suivi)
        from datacoach.groupements import direct
        calcul_direct=direct(demande.message,s.donnees,demande.scenario,selection)
        if calcul_direct is not None:
            return rediger(calcul_direct)
        from datacoach.synthese_verifiee import demande_bilan, bilan
        if demande_bilan(demande.message):
            try:
                r=analyser(s.donnees,s.nom,demande.secteur,demande.scenario,s.objectif)
            except ValueError as exc:
                raise HTTPException(400,str(exc)) from exc
            return rediger(bilan(demande.message,s.donnees,r,demande.scenario))
    if s and not demande.local_only and agent.pret():
        try:
            r=analyser(s.donnees,s.nom,demande.secteur,demande.scenario,s.objectif)
        except ValueError as exc:
            raise HTTPException(400,str(exc)) from exc
        # Pour une demande ordinaire, le modèle sélectionne les outils avant toute
        # tentative de résolution locale. Les calculs locaux restent le secours.
        reponse_ia=agent.repondre(demande.message,historique,s.donnees,r,demande.scenario,selection=selection)
        if reponse_ia["mode"]=="ia" or reponse_ia.get("tools") or reponse_ia.get("social"):
            return reponse_ia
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
            if reponse_ia and reponse_ia.get("fallback_reason"):
                agent.afficher_repli(resultat,reponse_ia["fallback_reason"])
            return resultat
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
        if r is None:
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
            if reponse_ia and reponse_ia.get("fallback_reason"):
                agent.afficher_repli(suivi,reponse_ia["fallback_reason"])
            return suivi
    if reponse_ia is not None:
        return reponse_ia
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
