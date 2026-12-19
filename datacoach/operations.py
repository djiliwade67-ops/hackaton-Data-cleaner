"""Métiers opérationnels : paiements, commandes, stocks, relation client."""
from .resultats import kpi, constat, pourcentage, fr, resultat
from .visualisation import repartition, graphique, temporel

def statuts(df, donnees, profil):
    paiement = profil == "paiements"
    col = "statut_paiement" if paiement else "statut_commande"
    mesure = "montant_paye" if paiement else "montant_commande"
    if col not in df or mesure not in donnees.numeriques:
        return None
    reconnus = {"paye","en attente","impaye","annule","rembourse","echec","en cours"} if paiement else {"livree","en attente","en cours","expediee","annulee","retournee"}
    valide = df[col].isin(reconnus)
    inconnus = int((~valide).sum())
    termines = df[col].eq("paye" if paiement else "livree")
    ouverts = df[col].isin(["en attente","en cours"] if paiement else ["en attente","en cours","expediee"])
    unite = donnees.unites.get(mesure) or "unité source"
    encours = df.loc[ouverts,mesure].dropna()
    connus = df.loc[termines,mesure].dropna()
    taux = pourcentage(int(termines.sum()),int(valide.sum()))
    kpis = [kpi("Part des opérations terminées",taux,"%","Sur statuts reconnus"),
            kpi("Montant terminé connu",connus.sum() if len(connus) else None,unite,"Statut payé ou livré"),
            kpi("Montants en cours / attente",encours.sum() if len(encours) else None,unite,f"{int(ouverts.sum())} opérations ouvertes","amber")]
    kpis[0].update(display_label="Paiements effectués" if paiement else "Commandes livrées",
                   display_detail=f"{int(termines.sum())} opérations terminées sur {int(valide.sum())} dont le statut est connu.")
    kpis[1].update(display_label="Total des paiements effectués" if paiement else "Valeur des commandes livrées",
                   display_detail=f"Le montant est connu pour {len(connus)} opérations terminées sur {int(termines.sum())}.")
    kpis[2].update(display_label="Paiements en attente ou en cours" if paiement else "Commandes en attente, en cours ou expédiées",
                   display_detail=f"Le montant est connu pour {len(encours)} opérations sur {int(ouverts.sum())}.")
    charts = [graphique("Répartition des statuts",repartition(df,col),"opérations","donut"),
              graphique("Montants par statut",repartition(df,col,mesure),unite)]
    findings = [constat("Opérations à suivre",f"{int(ouverts.sum())} opérations restent ouvertes; {len(encours)} montants connus.")]
    if paiement:
        for statut, libelle in (("echec", "Paiements échoués"), ("impaye", "Impayés")):
            masque = df[col].eq(statut)
            if masque.any():
                montants = df.loc[masque, mesure].dropna()
                kpis.append(kpi(libelle, montants.sum() if len(montants) else None, unite,
                                f"{len(montants)}/{int(masque.sum())} montants connus", "amber"))
    if inconnus:
        findings.append(constat("Statuts non interprétables",f"{inconnus} lignes exclues du taux de finalisation."))
    actions = [constat("Examiner les opérations non finalisées","Vérifier causes, montants absents et délais avant relance.","Prioritaire")]
    return resultat(kpis,charts,findings,actions,["Sans échéance ni date de fin, les retards ne sont pas démontrés.",
        "Un montant associé à un statut en attente n'est pas un impayé certain."])

def stock(df, donnees):
    if "stock" not in donnees.numeriques:
        return None
    dates_stock = {"date_stock", "date_inventaire", "date_releve", "date", "timestamp", "jour"}
    for date in dates_stock.intersection(donnees.dates):
        if df[date].nunique() != 1 or df[date].isna().any():
            return resultat(
                [kpi("Relevés de stock renseignés", df.stock.count(), "relevés",
                     "Plusieurs dates ou dates incomplètes")], [],
                [constat("Inventaires à distinguer", "Les relevés peuvent concerner les mêmes articles à différentes dates.")],
                [constat("Sélectionner un inventaire", "Filtrer la source sur une date commune avant de calculer le stock.")],
                ["Total de stock suspendu faute de date commune vérifiée."])
    stock = df["stock"]
    positifs = df.loc[stock.ge(0)]
    neg = int(stock.lt(0).sum())
    rupture = int(stock.eq(0).sum())
    incoh = int((df["statut"].eq("rupture") & stock.gt(0)).sum()) if "statut" in df else 0
    kpis = [kpi("Stock connu non négatif",positifs.stock.sum() if len(positifs) else None,"unités","Les quantités négatives ou manquantes sont exclues du total."),
            kpi("Références à stock nul",rupture,"références","Stock connu"),
            kpi("Stocks négatifs",neg,"références","Écarts à vérifier","amber"),
            kpi("Articles indiqués en rupture avec du stock",incoh,"références","Le statut et la quantité se contredisent.","amber")]
    col = "categorie" if "categorie" in df else "produit"
    charts = [graphique("Stock non négatif par catégorie",repartition(positifs,col,"stock"),"unités","bar")]
    findings = [constat("Cohérence des stocks",f"{neg} stock(s) négatif(s) et {incoh} statut(s) de rupture avec stock positif.")]
    actions = [constat("Vérifier les écarts de stock","Effectuer un rapprochement avec les inventaires et corriger les statuts confirmés.","Prioritaire"),
               constat("Obtenir la vitesse de vente","Un stock seul ne suffit pas à décider d'un réapprovisionnement.")]
    return resultat(kpis,charts,findings,actions,["Les stocks négatifs sont conservés mais exclus du stock non négatif.",
        "Sans prévisions de demande, coût et délai fournisseur, le stock optimal reste inconnu."])

def clients(df, donnees):
    if "ville" not in df:
        return None
    zones = repartition(df,"ville")
    part = pourcentage(zones[0]["value"],len(df)) if zones else None
    kpis = [kpi("Part de la première zone",part,"%",zones[0]["label"] if zones else ""),
            kpi("Fiches clients peut-être en double",int(df.index.isin(donnees.suspects).sum()),"profils","À confirmer","amber")]
    charts = [graphique("Répartition géographique agrégée",zones,"inscriptions","bar")]
    if donnees.dates:
        charts.append(graphique("Inscriptions observées",temporel(df,"date_inscription" if "date_inscription" in donnees.dates else donnees.dates[0]),"inscriptions"))
    findings = [constat("Concentration géographique","La répartition des inscriptions indique les zones représentées dans ce fichier, pas la demande totale.")]
    actions = [constat("Vérifier la qualité du fichier client","Confirmer les profils potentiellement dupliqués avant de contacter les clients.","Prioritaire")]
    return resultat(kpis,charts,findings,actions,["Les données ne mesurent pas l'activité ou la fidélité des clients.",
        "Aucun nom, numéro de téléphone ou courriel n'est affiché dans le rapport."])
