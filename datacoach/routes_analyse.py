"""Routes supplémentaires, indépendantes de l'interface existante."""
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
        rapport = planifier_si_necessaire(donnees,s.nom,s.objectif)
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
        resultat = executer(s.donnees,demande.outil,demande.params,demande.scenario)
    except (ValueError,TypeError,KeyError,AttributeError) as erreur:
        raise HTTPException(422,str(erreur)[:200]) from erreur
    return {"tool":demande.outil,"scenario":demande.scenario,"result":resultat}
