"""Analyse commerciale : contribution, concentration, sensibilité et périodes."""
from .resultats import kpi, constat, pourcentage, fr, resultat
from .visualisation import repartition, temporel, graphique, temporalite_ventes
from .comparaisons import sensibilite

def analyser_ventes(df, base, suspects, donnees):
    mesure = "montant_total"
    if mesure not in df or mesure not in donnees.numeriques:
        return None
    unite = donnees.unites.get(mesure,"") or "unité source"
    derive = mesure in donnees.derivees
    connus = df[mesure].dropna()
    total = float(connus.sum()) if len(connus) else None
    simulation = sensibilite(donnees,mesure)
    ca_observe = simulation["observed"]
    ca_simule = simulation["simulated"]
    impact = -simulation["delta"] if simulation["delta"] is not None else None
    groupe = next((c for c in ("produit","nom_produit","categorie") if c in df),None)
    produits = repartition(df,groupe,mesure) if groupe else []
    # Les parts sur un total comportant des remboursements négatifs ne sont pas des parts de portefeuille.
    parts_valides = total is not None and total > 0 and bool((connus >= 0).all())
    identifiables = [p for p in produits if p["label"] not in
                     {"Non renseigné", "Autres (masqué)", "Autres catégories"}]
    part = pourcentage(identifiables[0]["value"],total) if identifiables and parts_valides else None
    deux = pourcentage(sum(p["value"] for p in identifiables[:2]),total) if len(identifiables)>=2 and parts_valides else None
    libelle = "Montant brut calculé" if derive else "Montant des ventes connu"
    detail = f"Quantité multipliée par le prix par unité sur {len(connus)} lignes sur {len(df)}. Le montant encaissé peut être différent." if derive else f"Le total inclut {len(connus)} montants connus sur {len(df)} lignes de vente."
    kpis = [kpi(libelle,total,unite,detail)]
    kpis[0]["display_label"] = "Ventes estimées à partir des prix et quantités" if derive else "Total des ventes renseignées"
    annule = None
    if "statut" in df:
        annule = df.statut.astype("string").str.lower().isin(["cancelled","canceled","annule","annulée","annulee","annulé"])
        if annule.any():
            kpis[0].update(display_label="Montant enregistré, annulations comprises",
                           display_detail=f"{int(annule.sum())} lignes annulées dans le fichier. Ce total ne mesure pas les encaissements.")
    if "id_commande" in df and df.id_commande.notna().any():
        kpis.append(kpi("Commandes distinctes",df.id_commande.nunique(),"",
                        f"{len(df)} lignes de vente. Une commande peut contenir plusieurs articles."))
    if part is not None:
        kpis.append(kpi("Part du premier produit identifié",part,"%",identifiables[0]["label"]))
        kpis[-1]["display_label"] = "Part du premier produit en montant" if groupe != "categorie" else "Part de la première catégorie en montant"
        kpis[-1]["display_detail"] = f"« {identifiables[0]['label']} » représente cette part du montant total connu."
    if deux is not None:
        kpis.append(kpi("Part des deux premiers produits identifiés",deux,"%", f"Part de « {identifiables[0]['label']} » et « {identifiables[1]['label']} » réunis dans le montant total connu.","teal"))
        kpis[-1]["display_label"] = "Part des deux premiers produits en montant" if groupe != "categorie" else "Part des deux premières catégories en montant"
    if suspects:
        kpis.append(kpi("Montant des ventes potentiellement en double",impact,unite,"Le total changerait de ce montant si on retirait les lignes suspectes. Vérifiez les justificatifs.","amber"))
    if groupe == "categorie":
        for indicateur in kpis:
            if "produit" in indicateur["label"]:
                indicateur["label"] = indicateur["display_label"]
    charts = []
    if donnees.dates:
        date = "date_vente" if "date_vente" in donnees.dates else donnees.dates[0]
        titre, serie = temporalite_ventes(df,date,mesure)
        charts.append(graphique(titre,serie,unite,"line" if len(serie)>1 else "bar",
            "Périodes observées uniquement; une date absente n'est pas un montant nul."))
    charts.append(graphique("Contribution des catégories" if groupe=="categorie" else "Contribution des produits",produits,unite,"donut" if parts_valides else "bar",
        "Répartition des montants exploitables."))
    if suspects and ca_observe is not None and ca_simule is not None:
        charts.append(graphique("Sensibilité aux doublons",[
            {"label":"CA observé","value":ca_observe},{"label":"Exclusion simulée","value":ca_simule}],unite,
            "bar","Simulation sans modification des données."))
    findings, actions = [], []
    if annule is not None and annule.any():
        findings.append(constat("Annulations comprises",kpis[0]["display_detail"]))
        actions.append(constat("Rapprocher les annulations","Comparez chaque commande annulée avec les règlements et les remboursements."))
    if derive:
        findings.append(constat("Montant de vente reconstitué",
            f"Le total brut de {fr(total)} {unite} provient de quantité × prix unitaire sur {len(connus)}/{len(df)} lignes. Le montant effectivement encaissé n'est pas connu."))
        actions.append(constat("Confirmer le montant de vente réel",
            "Vérifier la devise, les remises éventuelles, taxes et encaissements avant d'utiliser le total comme chiffre d'affaires."))
    if part is not None:
        findings.append(constat("Concentration du portefeuille",f"{identifiables[0]['label']} représente {fr(part)} % du montant connu."))
        actions.append(constat("Vérifier la dépendance au premier produit identifié","Comparer marges, stocks et demande avant de modifier les volumes."))
    if suspects:
        findings.append(constat("Sensibilité à la qualité",(f"Les transactions suspectes représentent {fr(impact)} {unite}." if impact is not None else "Impact monétaire non calculable : montants insuffisants."),"Prioritaire"))
        actions.append(constat("Confirmer les doublons probables","Recouper les justificatifs avant de retirer des transactions.","Prioritaire"))
    if len(connus)<len(df):
        actions.append(constat("Compléter les montants non exploitables","Récupérer les valeurs auprès de la source; ne pas les estimer.","Prioritaire"))
    limites = [
        "Le montant connu n'est pas nécessairement le chiffre d'affaires comptable définitif.",
        "Sans données de coûts et de retours, la rentabilité ne peut pas être établie.",
        "Vérifier la couverture temporelle et les anomalies avant de conclure."
    ]
    if derive:
        limites.insert(0,"Montants bruts calculés à partir des quantités et prix : aucun encaissement, taxe ou remise supposé.")
    if not donnees.unites.get(mesure):
        limites.append("Devise non renseignée : aucun FCFA, EUR ou USD supposé.")
    return resultat(kpis,charts,findings,actions,limites)
