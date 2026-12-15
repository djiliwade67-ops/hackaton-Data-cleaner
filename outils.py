"""
Les OUTILS de l'agent : ce qu'il sait faire en plus de parler.
Pour ajouter un outil :
  1. écrivez une fonction Python (avec des paramètres simples : texte, nombre) ;
  2. décrivez-la dans DESCRIPTIONS (le modèle lit cette description pour savoir quand l'utiliser) ;
  3. ajoutez-la dans FONCTIONS.
Idées : chercher dans vos cours, lire un fichier Excel, envoyer un SMS, consulter une API météo,
vérifier un mot de passe, analyser un journal réseau, calculer un budget...
"""
from datetime import datetime, timezone
from pathlib import Path

import requests


def heure_dakar():
    """Renvoie la date et l'heure actuelles à Dakar."""
    jours = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
    t = datetime.now(timezone.utc)  # Dakar est à l'heure UTC toute l'année
    return f"{jours[t.weekday()]} {t:%d/%m/%Y}, {t:%H:%M}"


def wikipedia(sujet):
    """Cherche un résumé sur Wikipédia en français."""
    r = requests.get("https://fr.wikipedia.org/api/rest_v1/page/summary/" + sujet.replace(" ", "_"),
                     headers={"User-Agent": "hackathon-isi-agent/1.0"}, timeout=10)
    if r.status_code != 200:
        return f"Pas de page Wikipédia pour « {sujet} »."
    return r.json().get("extract", "Résumé vide.")


def chercher_dans_documents(mots):
    """Cherche des mots dans les fichiers .txt et .md du dossier documents/ (vos cours, règlements, FAQ...)."""
    mots_cles = [m.lower() for m in mots.split() if len(m) > 2]
    trouves = []
    for f in Path(__file__).parent.joinpath("documents").glob("*.*"):
        if f.suffix not in (".txt", ".md"):
            continue
        for paragraphe in f.read_text(encoding="utf-8").split("\n\n"):
            score = sum(paragraphe.lower().count(m) for m in mots_cles)
            if score:
                trouves.append((score, f.name, paragraphe.strip()))
    trouves.sort(reverse=True)
    return "\n---\n".join(f"[{nom}] {texte}" for _, nom, texte in trouves[:3]) or "Rien trouvé dans les documents."


# Ce que le modèle « voit » de chaque outil (nom, rôle, paramètres)
DESCRIPTIONS = [
    {"type": "function", "function": {"name": "heure_dakar", "description": "Donne la date et l'heure actuelles à Dakar.",
                                      "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "wikipedia", "description": "Résumé Wikipédia (français) d'un sujet, d'une personne ou d'un lieu.",
                                      "parameters": {"type": "object", "properties": {"sujet": {"type": "string", "description": "Le sujet, ex. : Dakar"}},
                                                     "required": ["sujet"]}}},
    {"type": "function", "function": {"name": "chercher_dans_documents", "description": "Cherche dans les documents de l'école (règlement, FAQ, cours).",
                                      "parameters": {"type": "object", "properties": {"mots": {"type": "string", "description": "Les mots à chercher"}},
                                                     "required": ["mots"]}}},
]
FONCTIONS = {"heure_dakar": heure_dakar, "wikipedia": wikipedia, "chercher_dans_documents": chercher_dans_documents}
