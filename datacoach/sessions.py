"""État isolé par identifiant aléatoire, en mémoire et borné."""
from collections import OrderedDict
from dataclasses import dataclass
from threading import Lock
from uuid import uuid4
from .nettoyage import Donnees

@dataclass
class Session:
    nom: str
    donnees: Donnees
    objectif: str

_sessions=OrderedDict()
_verrou=Lock()
MAX=12

def creer(nom, donnees, objectif, remplacer=None):
    identifiant=uuid4().hex
    with _verrou:
        if remplacer is not None:
            _sessions.pop(remplacer,None)
        _sessions[identifiant]=Session(nom,donnees,objectif)
        while len(_sessions)>MAX:
            _sessions.popitem(last=False)
    return identifiant

def obtenir(identifiant):
    with _verrou:
        s=_sessions.get(identifiant)
        if s:
            _sessions.move_to_end(identifiant)
        return s

def retirer(identifiant):
    with _verrou:
        _sessions.pop(identifiant,None)
