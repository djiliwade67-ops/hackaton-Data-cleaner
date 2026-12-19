"""Priorise les constats en fonction d'un objectif, sans interprétation inventée."""
from .schema import normaliser

THEMES = {
    "qualite": ("qualite","doublon","anomalie","fiabilite","nettoyage","couverture"),
    "concentration": ("concentration","pareto","portefeuille","dependance","produit","categorie"),
    "periode": ("periode","mois","evolution","variation","ecart","tendance"),
    "rentabilite": ("marge","cout","rentabilite","profit"),
    "operation": ("stock","rupture","commande","paiement","defaut","production","cible"),
}
TERMES = {
    "qualite": ("qualite","doublon","anomalie","coherence","couverture","exclu"),
    "concentration": ("concentration","portefeuille","categorie","produit"),
    "periode": ("mois","periode","ecart","variation"),
    "rentabilite": ("marge","cout","rentabilite"),
    "operation": ("stock","rupture","commande","paiement","defaut","production","objectif"),
}

def prioriser(rapport, objectif):
    texte = normaliser(objectif)
    themes = [nom for nom,mots in THEMES.items() if any(m in texte for m in mots)]
    if not objectif or texte in {"analyse","analyser","analyse_generale","analyse_exploratoire"}:
        rapport["objective_status"] = "Analyse exploratoire."
        return
    if not themes:
        rapport["objective_status"] = "Objectif conservé, interprétation métier à préciser dans la conversation."
        return
    mots = [mot for theme in themes for mot in TERMES[theme]]
    def score(element):
        contenu = normaliser(element["title"]+" "+element["detail"])
        return sum(mot in contenu for mot in mots)
    correspond = any(score(x)>0 for x in rapport["findings"]+rapport["actions"])
    for cle in ("findings","actions"):
        rapport[cle].sort(key=score,reverse=True)
    rapport["objective_status"] = ("Constats priorisés selon les thèmes reconnus : "+", ".join(themes)+"."
        if correspond else "Objectif reconnu mais mesures insuffisantes pour y répondre directement.")
