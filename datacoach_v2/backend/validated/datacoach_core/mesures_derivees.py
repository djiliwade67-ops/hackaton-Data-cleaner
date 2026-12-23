"""Calcul arithmétique traçable, sans imputer les montants manquants."""
from .profils import detecter

FORMULE_VENTES = "quantite × prix_unitaire"

def calculer_ventes(propre, numeriques, unites, journal, anomalies):
    """Ne crée un montant que si les deux entrées valides existent.

    Un total déclaré est toujours prioritaire, même s'il est incomplet.
    Les quantités ou prix négatifs nécessitent un contexte de retour/remise.
    """
    if "montant_total" in propre or detecter(propre.columns)!="ventes":
        return {}
    if not {"quantite","prix_unitaire"} <= set(numeriques):
        return {}
    q = propre["quantite"]
    p = propre["prix_unitaire"]
    calculables = q.notna() & p.notna() & q.ge(0) & p.ge(0)
    produit = q*p
    # Évite les montants démesurés ou non finis lors des opérations suivantes.
    calculables &= produit.abs().le(1e100)
    propre["montant_total"] = produit.where(calculables)
    numeriques.append("montant_total")
    unites["montant_total"] = unites.get("prix_unitaire","")
    nombre = int(calculables.sum())
    exclus = len(propre)-nombre
    journal.append({"colonne":"montant_total","detail":
        f"Colonne calculée, {FORMULE_VENTES} : {nombre}/{len(propre)} lignes. "
        "Montant brut théorique, pas un encaissement confirmé. Source inchangée."})
    if exclus:
        anomalies.append({"titre":"Montants bruts non calculables","nombre":exclus,
            "detail":"Quantité ou prix absent, invalide, négatif ou hors limites. Aucune estimation."})
    return {"montant_total":FORMULE_VENTES}
