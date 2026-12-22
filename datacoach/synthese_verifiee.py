"""Synthèse des rapports calculés pour les demandes générales."""
import re
from .requete import norm


def demande_bilan(question):
    q=norm(question)
    return bool(re.fullmatch(
        r"(?:presente(?: moi)? (?:brievement )?(?:les )?principaux resultats (?:du|de ce) fichier"
        r"(?: et la prochaine etape utile)?|"
        r"(?:resume|synthetise)(?: moi)? (?:ce|le|mon) fichier|"
        r"(?:analyse|analyses)(?: moi)? (?:ce|le|mon) fichier|"
        r"(?:fais|donne)(?: moi)? (?:un|le) (?:bilan|resume)(?: du fichier| de ces donnees)?)",q))


def bilan(question,donnees,rapport,scenario):
    """Les constats et actions proviennent du rapport calculé sur le scénario actif."""
    from .registre import executer
    diagnostic=executer(donnees,"controle_qualite",{},scenario)
    texte=rapport.get("summary") or "Aucun constat métier démontré."
    actions=rapport.get("actions",[])[:2]
    if actions:
        texte+="\n\n**À vérifier ensuite**\n"+"\n".join(
            f"- {a['title']} — {a['detail']}" for a in actions)
    if diagnostic["suspects"]:
        texte+=f"\n\n{diagnostic['suspects']} répétition(s) suspecte(s) restent à confirmer."
    return {"answer":texte,"mode":"local","tools":["controle_qualite"]}
