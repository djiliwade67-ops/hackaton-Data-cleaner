"""Questions de suivi fondées sur les mesures réellement disponibles."""

def proposer(rapport, donnees, profil):
    questions = list(rapport.get("adaptive_questions",[]))
    def ajouter(question, contexte):
        questions.append({"question":question,"context":contexte})
    for preuve in rapport.get("evidence",[]):
        if preuve["id"]=="contribution":
            data = preuve["result"]
            if data["rows"]:
                dominant = data["rows"][0]["label"]
                groupes = "produits" if data.get("group")=="produit" else "catégories"
                ajouter(f"Quelle part du total dépend de {dominant} et combien de {groupes} couvrent 80 % des montants ?", "Analyse de contribution cumulative.")
        elif preuve["id"]=="comparaison_mensuelle":
            a,b = preuve["result"]["months"]
            ajouter(f"Quels groupes expliquent arithmétiquement l'écart observé entre {a} et {b} ?", "Décomposition des écarts; couverture à confirmer.")
        elif preuve["id"]=="qualite_par_groupe":
            ajouter("Quel groupe cumule le plus de défauts et son taux pondéré confirme-t-il cette priorité ?", "Taux et volume sur lignes cohérentes.")
    if any(x["label"]=="Part des objectifs atteints" for x in rapport["metrics"]):
        ajouter("Quels écarts aux cibles faut-il examiner en priorité, et la couverture des mesures est-elle suffisante ?", "Cibles fournies et mesures appariées.")
    if donnees.suspects:
        ajouter("Comment les doublons potentiels modifient-ils les conclusions ?",
                "Comparer les résultats observés et le scénario d'exclusion.")
    titres = [metric["label"] for metric in rapport["metrics"]]
    if profil == "ventes" and ("Part du premier produit identifié" in titres or "Part de la première catégorie en montant" in titres):
        ajouter("Quels risques présente la concentration des ventes et quelles informations faudrait-il pour diversifier le portefeuille ?",
                "Contribution des produits, coûts et demande à confirmer.")
    if profil in {"paiements","commandes"} and rapport["metrics"]:
        ajouter("Quelles opérations non finalisées faut-il examiner en priorité, et quelles données manquent pour estimer leur impact ?",
                "Statuts, montants connus et échéances à confirmer.")
    if profil == "stock" and rapport["metrics"]:
        ajouter("Quels écarts de stock faut-il traiter avant de décider d'un réapprovisionnement ?",
                "Stocks négatifs, ruptures, cohérence des statuts et demande.")
    if profil == "industrie" and rapport["metrics"]:
        ajouter("Comment comparer la qualité entre les groupes sans confondre volume de production et taux de défaut ?",
                "Comparer les ratios pondérés et la couverture.")
    if profil == "clients" and rapport["metrics"]:
        ajouter("La concentration géographique des inscriptions justifie-t-elle un changement de stratégie, et quelles données manquent ?",
                "Représentativité et activité réelle à vérifier.")
    if profil == "energie" and rapport["metrics"]:
        ajouter("Quelles informations permettent de distinguer une consommation anormale d'un changement d'activité ?",
                "Unité, durée et conditions de fonctionnement.")
    if any("mois" in g["title"] or "observées" in g["title"] or "observés" in g["title"] for g in rapport["charts"]):
        ajouter("Les écarts entre périodes sont-ils interprétables ou dus à une couverture incomplète ?",
                "Comparer les périodes et la disponibilité des données.")
    if not questions or donnees.anomalies:
        ajouter("Quelles limites de qualité doivent être résolues avant de prendre une décision ?",
                "Contrôles de qualité et informations métier manquantes.")
    return questions[:4]
