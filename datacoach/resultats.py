"""Contrat commun des analyses : KPI, constats, décisions, graphiques et limites."""
import math

def kpi(label, value, unit="", detail="", tone="blue"):
    return {"label":label,"value":None if value is None or not math.isfinite(float(value)) else float(value),
            "unit":unit,"detail":detail,"tone":tone}

def constat(titre, detail, priorite="À approfondir"):
    return {"title":titre,"detail":detail,"priority":priorite}

def pourcentage(numerateur, denominateur):
    return 100*numerateur/denominateur if denominateur else None

def fr(valeur):
    return "non calculable" if valeur is None else f"{valeur:,.2f}".rstrip("0").rstrip(".").replace(","," ").replace(".",",")

def resultat(kpis, charts, findings, actions, limits):
    return {"metrics":kpis, "charts":[c for c in charts if c],
            "findings":findings,"actions":actions,"limits":limits}

def nom(colonne):
    noms = {"montant_total":"montant total", "prix_unitaire":"prix par unité",
            "quantite":"quantité", "price":"prix", "usdprice":"prix en dollars",
            "admin1":"région", "admin2":"zone", "unit":"unité", "pricetype":"type de prix",
            "commodity":"produit", "currency":"devise", "priceflag":"indicateur de prix", "market":"marché", "category":"catégorie", "categorie":"catégorie",
            "montant_paye":"montant payé", "montant_commande":"montant commandé",
            "defauts":"défauts", "date_vente":"date de vente"}
    noms.update(species="espèce", release_year="année de sortie", date_added="date d’ajout")
    for organe, mot in (("sepal","sépales"),("petal","pétales")):
        for axe, dim in (("width","largeur"),("length","longueur")):
            for unite in ("","cm","mm"):
                if colonne.replace("_","")==organe+axe+unite:
                    return f"{dim} des {mot}" + (" en "+unite if unite else "")
    return noms.get(colonne, colonne.replace("_", " "))


def lien(a, b):
    return (f"Pour « {nom(a)} » et « {nom(b)} », près de 1 les valeurs vont dans le même sens, "
            "près de −1 en sens inverse. Près de 0, cette tendance est peu visible. Le calcul ne donne pas la cause.")


def phrase(k):
    unite = k["unit"] if k["unit"] != "unité source" else ""
    valeur = fr(k["value"])
    if k["value"] and valeur in ("0", "-0"):
        valeur = format(k["value"], ".3g").replace(".", ",")
    return f"{k['display_label']} — {valeur} {unite}".rstrip() + ". " + k["display_detail"]
