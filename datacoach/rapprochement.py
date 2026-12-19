"""Rapprochements locaux sans jointure qui multiplierait les lignes."""
from .requete import table
from .resultats import kpi, fr
from .visualisation import etiquette_sure, graphique
from .devises import reconnaitre


def devise(d, df, mesure):
    codes = {d.unites.get(mesure)} - {None, ""}
    for c in ("devise", "currency"):
        if c in df:
            if df[c].isna().any():
                return None
            for v in df[c].unique():
                valeurs = reconnaitre(v)
                if len(valeurs) != 1:
                    return None
                codes.update(valeurs)
    return next(iter(codes)) if len(codes) == 1 else None


def clients(ventes, registre):
    ids = registre.id_client.dropna()
    ambigus = ids[ids.duplicated(keep=False)].unique()
    uniques = registre.loc[registre.id_client.notna() & ~registre.id_client.isin(ambigus)]
    cle = ventes.id_client
    ok = cle.isin(uniques.id_client)
    stats = dict(matched=int(ok.sum()), missing=int(cle.isna().sum()),
                 ambiguous=int(cle.isin(ambigus).sum()),
                 unmatched=int((cle.notna() & ~cle.isin(ids)).sum()))
    n = stats["matched"]
    metrics = [
        kpi("Lignes de vente reliées", n, "", f"Sur {len(ventes)} lignes de vente."),
        kpi("Clients distincts retrouvés", int(cle[ok].nunique()), "", "Une fiche unique par identifiant."),
        kpi("Lignes à vérifier", len(ventes)-n, "", "Aucune correspondance certaine.", "amber")]
    charts = []
    if "ville" in uniques and n:
        villes = cle[ok].map(uniques.set_index("id_client").ville).dropna().map(etiquette_sure)
        points = [{"label":str(k),"value":int(v)} for k,v in villes.value_counts().head(8).items()]
        if points:
            charts.append(graphique("Lignes de vente par ville du client",points,"lignes","bar",
                                    "Jusqu’à huit villes. Les fiches sans ville sont exclues."))
    texte = (f"{n} lignes de vente sur {len(ventes)} correspondent à une seule fiche client. "
             f"Identifiant absent sur {stats['missing']} lignes, introuvable sur {stats['unmatched']} "
             f"et associé à plusieurs fiches sur {stats['ambiguous']}.\n\n"
             "Vérifiez les références manquantes et les fiches multiples avant de comparer les villes. "
             "La ville du client peut différer du lieu de vente.")
    return dict(kind="clients",answer=texte,metrics=metrics,charts=charts,counts=stats)


def paiements(ventes, reglements, dv, dp):
    ids = ventes.id_vente.dropna()
    refs = reglements.id_vente
    uniques = ventes.loc[ventes.id_vente.notna() & ~ventes.id_vente.duplicated(False)].set_index("id_vente")
    liens = uniques.index.isin(refs.dropna())
    stats = dict(matched=int(liens.sum()), unmatched=int((~liens).sum()),
                 ambiguous=int(ids.duplicated(False).sum()), missing=int(ventes.id_vente.isna().sum()),
                 orphan=int((refs.notna() & ~refs.isin(ids)).sum()), missing_payment=int(refs.isna().sum()))
    metrics = [kpi("Ventes avec une trace de paiement",stats["matched"],"","Tous statuts confondus."),
               kpi("Ventes sans trace",stats["unmatched"],"","Parmi les références de vente uniques.")]
    texte = [f"Ventes à référence unique · {len(uniques)}. Avec trace de paiement · {stats['matched']}. "
             f"Sans trace · {stats['unmatched']}. Une absence de trace ne prouve pas un impayé.",
             f"Côté ventes, {stats['ambiguous']} lignes à référence répétée et {stats['missing']} sans référence sont écartées. "
             f"Côté paiements, {stats['orphan']} lignes sans vente correspondante et {stats['missing_payment']} sans référence."]
    monnaie = devise(dv,ventes,"montant_total")
    if not monnaie or monnaie != devise(dp,reglements,"montant_paye") or "montant_total" in dv.derivees:
        texte.append("Comparaison des montants suspendue. Vérifiez que le total est déclaré et que les deux devises sont explicites et identiques.")
    else:
        paye = reglements.statut_paiement.eq("paye").fillna(False)
        doute = (~reglements.statut_paiement.isin(["paye","en attente","en cours","impaye","annule","echec"])
                 | reglements.index.isin(dp.suspects)
                 | (paye & (reglements.montant_paye.isna() | (reglements.montant_paye < 0))))
        if "id_paiement" in reglements:
            pid = reglements.id_paiement
            doute |= pid.notna() & pid.duplicated(False)
            doute |= paye & pid.isna() & refs.duplicated(False)
        else:
            doute |= paye & refs.duplicated(False)
        # Un paiement incertain rend la somme de la vente entière incertaine.
        sommes = reglements.loc[paye].groupby("id_vente").montant_paye.sum(min_count=1)
        montants = uniques.montant_total
        acceptes = montants.ge(0) & ~uniques.index.isin(refs[doute])
        acceptes &= ~uniques.index.isin(ventes.loc[ventes.index.isin(dv.suspects),"id_vente"])
        ecarts = (sommes.reindex(uniques.index) - montants)[acceptes].dropna().round(2)
        stats.update(comparable=len(ecarts), equal=int(ecarts.eq(0).sum()),
                     lower=int(ecarts.lt(0).sum()), higher=int(ecarts.gt(0).sum()))
        metrics.append(kpi("Montants concordants",stats["equal"],"",f"Sur {len(ecarts)} ventes comparables."))
        texte.append(f"{len(ecarts)} ventes comparables. Les paiements confirmés sont inférieurs au montant de vente dans "
                     f"{stats['lower']} cas et supérieurs dans {stats['higher']} cas. "
                     f"{stats['matched']-len(ecarts)} ventes reliées restent à vérifier ou sans règlement confirmé.")
        if len(ecarts):
            texte.append(f"Sur ces seules ventes, montants déclarés de {fr(montants.loc[ecarts.index].sum())} {monnaie} "
                         f"et paiements confirmés de {fr(sommes.loc[ecarts.index].sum())} {monnaie}.")
    texte.append("Contrôlez les paiements partiels, les remboursements et les doublons avant toute relance.")
    return dict(kind="paiements",answer="\n\n".join(texte),metrics=metrics,charts=[],counts=stats)


def rapprocher(a, b, scenario_a, scenario_b):
    x,y = table(a,scenario_a),table(b,scenario_b)
    for ventes,autre,dv,dp in ((x,y,a,b),(y,x,b,a)):
        if "montant_total" not in dv.numeriques:
            continue
        if "id_vente" in ventes and {"id_vente","statut_paiement"} <= set(autre) and "montant_paye" in dp.numeriques:
            return paiements(ventes,autre,dv,dp)
        if ("id_client" in ventes and "id_client" in autre and "montant_total" not in autre
                and "montant_commande" not in autre and "montant_paye" not in autre
                and {"ville","date_inscription","nom_complet"} & set(autre)):
            return clients(ventes,autre)
    # En dehors des relations documentées, comparer la couverture sans joindre les lignes.
    from .requete import dimensions, valeur_sure
    from .resultats import nom
    axes=[]
    for c in sorted(set(dimensions(a)) & set(dimensions(b))):
        if any(not 2<=df[c].nunique()<=100 for df in (x,y)):
            continue
        gauche,droite=({str(v) for v in df[c].dropna().unique() if valeur_sure(v)} for df in (x,y))
        commun=len(gauche & droite)
        if commun:
            axes.append((commun/len(gauche | droite),c,commun,len(gauche),len(droite)))
    if axes:
        lignes=["**Catégories communes**","Comparaison des libellés identiques. Confirmez leur sens dans les deux fichiers avant toute fusion."]
        for _,c,n,na,nb in sorted(axes,reverse=True)[:5]:
            lignes.append(f"- {nom(c).capitalize()} · {n} en commun sur {na} valeurs distinctes à gauche et {nb} à droite.")
        return {"answer":"\n\n".join(lignes),"counts":{"axes":len(axes)},"charts":[],"metrics":[]}
    raise ValueError("Sélectionnez des ventes et des paiements avec un identifiant de vente commun, ou des ventes et un registre avec un identifiant client commun.")
