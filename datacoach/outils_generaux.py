"""Outils conversationnels indépendants des jeux de données."""
from datetime import datetime
import re
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx

from .requete import norm

FUSEAUX = {
    "dakar": "Africa/Dakar", "paris": "Europe/Paris", "londres": "Europe/London",
    "london": "Europe/London", "new york": "America/New_York",
    "tokyo": "Asia/Tokyo", "abidjan": "Africa/Abidjan", "casablanca": "Africa/Casablanca",
    "rome": "Europe/Rome", "berlin": "Europe/Berlin", "dubai": "Asia/Dubai",
    "montreal": "America/Toronto", "bruxelles": "Europe/Brussels",
}

OUTILS_GENERAUX = [
    {"type": "function", "function": {
        "name": "lire_heure", "description": "Lit l’heure actuelle, localement ou dans une ville prise en charge : " + ", ".join(FUSEAUX),
        "parameters": {"type": "object", "properties": {"lieu": {"type": "string"}}, "required": []}}},
    {"type": "function", "function": {
        "name": "rechercher_wikipedia", "description": "Recherche un sujet sur Wikipédia en français et fournit un résumé avec sa source.",
        "parameters": {"type": "object", "properties": {"sujet": {"type": "string"}}, "required": ["sujet"]}}},
]


def executer_general(nom, args):
    """Exécute un outil conversationnel et renvoie un résultat textuel."""
    if not isinstance(args, dict):
        raise ValueError("Paramètres invalides.")
    if nom == "lire_heure":
        lieu = args.get("lieu")
        if lieu is not None and not isinstance(lieu, str):
            raise ValueError("Lieu invalide.")
        return lire_heure(lieu)
    if nom == "rechercher_wikipedia":
        sujet = args.get("sujet")
        if not isinstance(sujet, str) or not sujet.strip() or len(sujet) > 200:
            raise ValueError("Sujet invalide.")
        try:
            return rechercher_wikipedia(sujet.strip())
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return "Wikipédia est momentanément inaccessible. Vérifiez la connexion Internet et réessayez."
    raise ValueError("Outil conversationnel inconnu.")


def lire_heure(lieu=None):
    """Sans lieu, utilise le fuseau local du serveur."""
    if not lieu:
        instant = datetime.now().astimezone()
        zone = "heure locale du serveur"
    else:
        fuseau = FUSEAUX.get(norm(lieu))
        if not fuseau:
            raise ValueError("Fuseau inconnu")
        instant = datetime.now(ZoneInfo(fuseau))
        zone = lieu
    return f"Il est **{instant:%H h %M}** ({zone}, le {instant:%d/%m/%Y})."


def rechercher_wikipedia(sujet):
    """Recherche un article français et récupère son introduction en texte brut."""
    params = {
        "action": "query", "generator": "search", "gsrsearch": sujet,
        "gsrlimit": 1, "prop": "extracts", "exintro": 1, "explaintext": 1,
        "exsentences": 3, "format": "json", "formatversion": 2,
    }
    response = httpx.get("https://fr.wikipedia.org/w/api.php", params=params,
                         headers={"User-Agent": "DataCoach/1.0 (academic data assistant)"}, timeout=12)
    response.raise_for_status()
    pages = response.json().get("query", {}).get("pages", [])
    if not pages:
        return "Aucun article Wikipédia trouvé pour cette recherche. Précisez le sujet."
    page = pages[0]
    titre = page["title"]
    extrait = page.get("extract", "").strip()
    lien = "https://fr.wikipedia.org/wiki/" + quote(titre.replace(" ", "_"), safe="_()")
    return f"**{titre}**\n\n{extrait[:1500] or 'Aucun résumé disponible.'}\n\nSource Wikipédia : {lien}"


def traiter_demande(question):
    """Reconnaît uniquement les demandes explicites pour préserver les analyses de fichiers."""
    texte = norm(question)
    if re.fullmatch(r"(?:quelle heure (?:est il|il est)|il est quelle heure|"
                    r"(?:donne|dis|indique|lis)(?: moi)? (?:l )?heure(?: actuelle)?|"
                    r"heure actuelle)(?: (?:a|de|du|en|au) (.+))?", texte):
        lieu = re.search(r" (?:a|de|du|en|au) (.+)$", texte)
        try:
            answer = lire_heure(lieu[1] if lieu else None)
        except (ValueError, ZoneInfoNotFoundError):
            answer = "Je ne connais pas ce fuseau horaire. Précisez une ville prise en charge, par exemple Dakar ou Paris."
        return {"answer": answer, "mode": "local", "tools": ["lire_heure"], "social": True}

    if "wikipedia" not in texte:
        return None
    sujet = re.sub(r"^(?:que dit|qu est ce que dit) wikipedia sur\s+", "", texte)
    sujet = re.sub(r"\b(?:sur |dans |via )?wikipedia\b", "", sujet).strip()
    sujet = re.sub(r"^(?:(?:cherche|chercher|recherche|rechercher|consulte)(?: moi)?|"
                   r"(?:que dit|qu est ce que dit) wikipedia sur|"
                   r"(?:resume|resumer)(?: moi)?|(?:article|page)(?: sur| de)?|"
                   r"qu est ce que|parle moi de)\s*", "", sujet).strip()
    sujet = re.sub(r"^(?:sur|de|du|la|le)\s+", "", sujet).strip()
    if not sujet or len(sujet) > 200:
        answer = "Quel sujet souhaitez-vous rechercher sur Wikipédia ?"
    else:
        try:
            answer = rechercher_wikipedia(sujet)
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            answer = "Wikipédia est momentanément inaccessible. Vérifiez la connexion Internet et réessayez."
    return {"answer": answer, "mode": "local", "tools": ["rechercher_wikipedia"], "social": True}
