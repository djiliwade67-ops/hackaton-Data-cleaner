"""Suggestions initiales issues des calculs adaptatifs et du schéma actif."""
from .relances import proposer_relances
from .requete import norm


def proposer(rapport, donnees, profil=None, scenario="current", objectif=""):
    suggestions = []
    # Les questions adaptatives correspondent à des opérations déjà calculées sur le fichier.
    for q in rapport.get("adaptive_questions", []):
        if isinstance(q, dict) and q.get("question"):
            suggestions.append({"question":q["question"], "context":q.get("context", "")})
    suggestions.extend(proposer_relances(donnees, scenario, objectif=objectif))
    vus, resultat = set(), []
    for suggestion in suggestions:
        cle = norm(suggestion["question"])
        if cle not in vus:
            vus.add(cle)
            resultat.append(suggestion)
        if len(resultat) == 4:
            break
    return resultat
