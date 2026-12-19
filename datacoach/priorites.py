"""Réponses de pilotage fondées sur les résultats du scénario courant."""
import re
from .requete import norm
from .resultats import fr

CONSEILS = {
    "ventes": ("premier produit", "Comparez la part du premier produit sur plusieurs périodes avant de conclure à une dépendance. Les ventes seules ne suffisent pas à mesurer la marge."),
    "stock": ("stock nul", "Vérifiez les quantités en réserve et les livraisons attendues avant de réapprovisionner. Un stock nul ne mesure pas les ventes perdues."),
    "commandes": ("en cours", "Classez les commandes ouvertes par date promise. Une commande en cours peut encore être livrée à temps."),
    "paiements": ("en cours", "Rapprochez les opérations ouvertes des justificatifs et des échéances avant toute relance."),
    "industrie": ("défectueuses", "Comparez les lots à volume comparable et vérifiez si une même unité peut cumuler plusieurs défauts."),
    "energie": ("plus élevée", "Comparez le pic à des relevés de même durée. Vérifiez si le compteur est cumulatif avant de conclure à une surconsommation."),
    "clients": ("en double", "Vérifiez les fiches suspectes avant de comparer la clientèle par zone."),
    "botanique": ("espèces", "Comparez les effectifs par espèce avant de généraliser les différences observées."),
    "audiovisuel": ("catalogue", "Vérifiez les titres répétés avant de mesurer la diversité du catalogue."),
}

def demande_conseil(question):
    q = norm(question)
    return bool(re.fullmatch(r"(?:et )?(?:que (?:dois je |faut il )?(?:surveiller|retenir|faire)(?: en priorite)?|par ou commencer|quelles sont (?:mes |les )?priorites|quels (?:kpi|indicateur)s? (?:suivre|surveiller)|ou (?:agir|intervenir)(?: en priorite)?|a quoi faire attention)",q))


def conseiller(question,r):
    if not demande_conseil(question):
        return None
    cible,conseil = CONSEILS.get(r.get("sector"),("", ""))
    disponibles = [k for k in r.get("metrics",[]) if k.get("value") is not None]
    principal = next((k for k in disponibles if cible and cible in k["label"].lower()),None)
    if principal:
        disponibles = [principal]+[k for k in disponibles if k is not principal]
    else:
        action = next(iter(r.get("actions",[])),{})
        conseil = action.get("detail","")
    if not disponibles:
        disponibles = [k for k in r.get("decision_metrics",[]) if k.get("value") is not None]
    if not disponibles:
        return None
    lignes = ["**À surveiller en priorité**"]
    for k in disponibles[:2]:
        label = k.get("display_label") or k["label"]
        unite = k.get("unit","")
        if unite=="unité source":
            unite = "(unité à confirmer)"
        detail = k.get("display_detail") or k.get("detail","")
        lignes.append(f"**{label} · {fr(k['value'])} {unite}** {detail}")
    if conseil:
        lignes.append("**Prochaine vérification** "+conseil)
    return {"mode":"local","answer":"\n\n".join(lignes),"tools":["consulter_rapport"]}
