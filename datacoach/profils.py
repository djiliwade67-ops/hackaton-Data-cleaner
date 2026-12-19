"""Profils sectoriels explicites; le moteur ne devine pas une définition métier."""
PROFILS = {
    "ventes": "Commerce · ventes", "paiements": "Finance · paiements",
    "commandes": "Logistique · commandes", "stock": "Commerce · stocks",
    "clients": "Relation client", "industrie": "Industrie",
    "botanique":"Botanique · mesures par espèce", "audiovisuel":"Audiovisuel · catalogue",
    "energie": "Énergie", "generique": "Non déterminé"
}

def signature_ventes(colonnes):
    """Un produit ou un identifiant de vente et une mesure de vente calculable."""
    c = set(colonnes)
    contexte = bool(c & {"produit","id_vente","date_vente"})
    contexte |= "date_commande" in c and "categorie" in c and "prix_unitaire" in c
    mesure = "montant_total" in c or {"quantite","prix_unitaire"} <= c
    return contexte and mesure

def detecter(colonnes):
    c = set(colonnes)
    if {"montant_paye","statut_paiement"} <= c:
        return "paiements"
    if {"montant_commande","statut_commande"} <= c:
        return "commandes"
    if "stock" in c:
        return "stock"
    if signature_ventes(c):
        return "ventes"
    from .schema import ANNEES_SORTIE
    if c & ANNEES_SORTIE and c & {"title","titre","show_id"} and c & {"type","format","director","genre"}:
        return "audiovisuel"
    if c & {"species","espece","especes"} and any(x.startswith(("sepal","petal","longueur_petale","largeur_petale","longueur_sepale","largeur_sepale")) for x in c):
        return "botanique"
    if "date_inscription" in c and "ville" in c:
        return "clients"
    if any("defaut" in x for x in c) and any("production" in x or "quantite" in x for x in c):
        return "industrie"
    if any("consommation" in x or "kwh" in x for x in c):
        return "energie"
    return "generique"
