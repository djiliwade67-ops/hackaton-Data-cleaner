"""État isolé par identifiant aléatoire, en mémoire et borné."""
from collections import OrderedDict
from dataclasses import dataclass, field
from threading import Lock, RLock
from uuid import uuid4
from .nettoyage import Donnees

@dataclass
class Session:
    nom: str
    donnees: Donnees
    objectif: str
    conversations: OrderedDict = field(default_factory=OrderedDict)
    verrou_conversations: RLock = field(default_factory=RLock)

def conversation(session, identifiant, scenario):
    from .conversation import Memoire
    with session.verrou_conversations:
        cle = (identifiant, scenario)
        if cle not in session.conversations:
            session.conversations[cle] = Memoire()
        session.conversations.move_to_end(cle)
        while len(session.conversations) > 8:
            session.conversations.popitem(last=False)
        return session.conversations[cle]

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
