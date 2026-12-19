"""Enrichit les résultats avec des preuves et une priorité exploitable."""
from .comparaisons import contribution, ratios, comparer_mois, sensibilite
from .resultats import kpi, constat, fr
from .visualisation import graphique
from .schema import groupe_autorise

def enrichir_ventes(r, df, donnees):
    groupe = next((c for c in ("produit","categorie") if c in df), None)
    if groupe and "montant_total" in donnees.numeriques:
        try:
            p = contribution(df, donnees, "montant_total", groupe)
        except ValueError:
            p = None
        if p:
            libelle = "Produits" if groupe=="produit" else "Catégories"
            pluriel = libelle.lower()
            unite = "prod." if groupe=="produit" else "cat."
            r["metrics"].append(kpi(f"{libelle} couvrant 80 % des ventes",p["categories_80"],
                                    unite,f"Sur {p['categories']} {pluriel} exploitables"))
            r["findings"].append(constat("Concentration cumulative",
                f"{p['categories_80']} {pluriel} sur {p['categories']} couvrent au moins 80 % des montants connus. Le seuil est un repère, pas un objectif."))
            r["evidence"].append({"id":"contribution","method":"Somme par catégorie / somme des montants non négatifs","result":p})
    if {"montant_total","cout_total"} <= set(donnees.numeriques):
        paires = df[["montant_total","cout_total"]].dropna()
        paires = paires[(paires.montant_total>=0)&(paires.cout_total>=0)]
        if len(paires) and paires.montant_total.sum()>0 and donnees.unites.get("montant_total")==donnees.unites.get("cout_total") and donnees.unites.get("montant_total"):
            marge = float((paires.montant_total-paires.cout_total).sum())
            taux = 100*marge/float(paires.montant_total.sum())
            r["metrics"].append(kpi("Part des ventes qui reste après les coûts déclarés",taux,"%","Ce calcul inclut uniquement les ventes dont le coût est connu. D’autres dépenses peuvent rester à déduire."))
            r["evidence"].append({"id":"marge","method":"Somme(montants - coûts) / somme(montants), mêmes lignes et unité reconnue","used":len(paires),"excluded":len(df)-len(paires),"value":taux})
            r["limits"].append("La marge sur lignes appariées n'est pas le résultat net comptable.")
    if "montant_total" in donnees.numeriques and donnees.dates:
        date = "date_vente" if "date_vente" in donnees.dates else donnees.dates[0]
        mois = sorted(df[date].dt.strftime("%Y-%m").dropna().unique())
        if len(mois)>=2:
            p = comparer_mois(df,donnees,"montant_total",date,mois[-2],mois[-1],groupe)
            r["evidence"].append({"id":"comparaison_mensuelle","method":"Sommes des deux derniers mois observés, sans imputation","result":p})
            delta = p["total"]["delta"]
            if delta is not None:
                r["findings"].append(constat("Écart entre mois observés",
                    f"{mois[-2]} → {mois[-1]} : écart de {fr(delta)} {p['unit'] or 'unités source'}. Vérifier que les périodes sont complètes avant d'interpréter."))
                if p["rows"] and p["rows"][0]["delta"] is not None:
                    x = p["rows"][0]
                    r["actions"].append(constat("Examiner la contribution à l'écart",
                        f"{x['label']} présente un écart observé de {fr(x['delta'])}. Contrôler les volumes, prix et dates; ce n'est pas une preuve de cause."))

def enrichir_industrie(r, df, donnees):
    num = next((c for c in donnees.numeriques if "defaut" in c and "taux" not in c),None)
    den = next((c for c in donnees.numeriques if c=="production" or "quantite" in c),None)
    groupe = next((c for c in df if groupe_autorise(c)),None)
    if not (num and den and groupe):
        return
    try:
        p = ratios(df,donnees,num,den,groupe)
    except ValueError:
        return
    r["evidence"].append({"id":"qualite_par_groupe","method":"Somme défauts / somme production sur lots valides","result":p})
    valides = [x for x in p["rows"] if x["rate"] is not None]
    if valides:
        r["charts"].append(graphique("Taux de défaut pondéré par groupe",
            [{"label":x["label"],"value":round(x["rate"],4)} for x in valides],"%","bar",
            "Comparer aussi les volumes de chaque groupe; un petit lot peut être instable."))
        majeur = valides[0]
        r["actions"].append(constat("Prioriser le volume de non-conformités",
            f"{majeur['label']} représente {fr(majeur['numerator'])} unités non conformes sur {fr(majeur['denominator'])}. Examiner ce groupe sans supposer la cause."))

def enrichir(r, df, donnees, profil):
    r.setdefault("evidence", [])
    if donnees.suspects:
        r["evidence"].append({"id":"sensibilite","method":"Nombre de lignes observées et scénario d’exclusion","result":sensibilite(donnees)})
    if profil == "ventes" and r["metrics"] and "montant_total" in donnees.numeriques:
        if "montant_total" in donnees.derivees:
            connus = int(df["montant_total"].notna().sum())
            r["evidence"].append({"id":"montant_calcule",
                "method":"Somme des quantités × prix unitaires, uniquement sur paires exploitables; montant brut, encaissement non confirmé.",
                "used":connus,"excluded":len(df)-connus})
        enrichir_ventes(r,df,donnees)
    if profil == "industrie" and r["metrics"]:
        enrichir_industrie(r,df,donnees)
    return r
