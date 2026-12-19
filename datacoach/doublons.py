"""La répétition d'une valeur ne signifie pas forcément un doublon."""

def cle_principale(colonnes):
    # Une clé de client n'est pas une clé transactionnelle dans un fichier de ventes.
    colonnes = list(colonnes)
    for mesure,cle in (("montant_paye","id_paiement"),("montant_commande","id_commande"),
                       ("montant_total","id_vente"),("stock","id_produit"),
                       ("date_inscription","id_client")):
        if mesure in colonnes and cle in colonnes:
            return cle
    if {"id_vente","quantite","prix_unitaire"} <= set(colonnes):
        return "id_vente"
    # Si aucune clé métier n'est démontrée, seuls les identifiants génériques explicites conviennent.
    return next((c for c in colonnes if c in {"id","id_ligne","id_transaction","id_mesure"}),None)

def controler(original, propre):
    journal, anomalies = [], []
    principal = cle_principale(original.columns)
    exacts = original.duplicated(keep="first")
    # Sans clé de ligne, deux événements identiques peuvent être légitimes.
    supprimes = exacts & propre[principal].notna() if principal else exacts & False
    propre = propre.loc[~supprimes].copy()
    journal.append({"colonne":"Toutes", "detail":
                    f"{int(supprimes.sum())} doublon(s) exact(s) avec identifiant retiré(s)."})
    suspects = set(original.index[exacts & ~supprimes])
    if principal:
        cles = [c for c in propre.columns if c != principal]
        if len(cles) >= 2:
            complet = propre[cles].notna().all(axis=1)
            repetitions = propre.duplicated(cles, keep="first")
            suspects.update(propre.index[complet & repetitions])
            # Deux champs connus au minimum, mêmes absences, aucune exclusion automatique.
            incomplets = repetitions & ~complet & (propre[cles].count(axis=1) >= 2)
            incomplets &= ~propre.index.isin(suspects)
            if incomplets.any():
                anomalies.append({"titre":"Répétitions sur lignes incomplètes",
                                  "nombre":int(incomplets.sum()),
                                  "detail":"Champs connus identiques et mêmes absences. Lignes conservées dans les deux scénarios."})
        conflit = propre[principal].notna() & propre[principal].duplicated(keep=False)
        if conflit.any():
            anomalies.append({"titre":"Identifiants répétés avec données distinctes",
                              "nombre":int(conflit.sum()),
                              "detail":"Lignes conservées : vérifier si la clé est transactionnelle ou répétable."})
    if suspects:
        anomalies.append({"titre":"Doublons potentiels", "nombre":len(suspects),
                          "detail":"Répétitions sans preuve suffisante. Conservées; scénario d'exclusion disponible."})
    return propre, sorted(suspects), journal, anomalies
