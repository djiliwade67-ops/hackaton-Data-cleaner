"""Constats et recommandations issus des seules lignes du scénario actif."""
from datetime import date
import pandas as pd
from .resultats import fr, nom
from .visualisation import etiquette_sure
from .inference import exclue


def prix_comparables(df, donnees):
    """Même produit, unité, devise, type de prix et mêmes marchés sur deux mois."""
    if not {"market","commodity","currency","unit","date","price"} <= set(df):
        return []
    if "date" not in donnees.dates or "price" not in donnees.numeriques:
        return []
    cles = ["commodity","unit","currency"] + [c for c in ("pricetype","price_type","priceflag") if c in df]
    lieu = "market_id" if "market_id" in df and df.market_id.notna().all() else "market"
    p = df[cles + [lieu,"date","price"]].dropna().copy()
    if p.empty:
        return []
    mois = p.date.dt.to_period("M")
    fin = mois.max()
    p["mois"] = mois
    p = p.loc[mois.isin([fin-1,fin]) & p.price.gt(0)]
    if p.empty:
        return []
    # Chaque marché pèse autant, quel que soit le nombre de relevés transmis.
    grille = p.groupby(cles+[lieu,"mois"]).price.median().unstack("mois")
    if len(grille.columns) != 2:
        return []
    lignes = []
    for cle, groupe in grille.dropna().groupby(level=cles):
        if len(groupe)<3:
            continue
        a,b = groupe.median().tolist()
        labels = [etiquette_sure(x) for x in cle]
        if "Autres (masqué)" in labels:
            continue
        lignes.append({"product":labels[0],"unit":labels[2]+"/"+labels[1],
                       "context":" · ".join(labels[3:]),"markets":len(groupe),
                       "before":a,"after":b,"change":100*(b-a)/a,
                       "months":[str(fin-1),str(fin)]})
    return sorted(lignes,key=lambda x:-x["markets"])[:5]


def construire(df, donnees, r, dates):
    bilan = r["diagnostic"]
    champs = [c for c in donnees.numeriques + donnees.dates if not exclue(c)]
    bilan["checked_fields"] = len(champs)
    bilan["complete_rows"] = int(df[champs].notna().all(axis=1).sum()) if champs else None
    date_col = next((c for c in dates if not exclue(c) and df[c].notna().any()),None)
    if date_col:
        dernier = df[date_col].max().date()
        bilan["latest"] = {"column":nom(date_col),"value":dernier.strftime("%d/%m/%Y"),
                           "days":(date.today()-dernier).days,"as_of":date.today().strftime("%d/%m/%Y")}
    sections = []
    def ajouter(question, fait, action, limite, chart=None):
        sections.append(dict(question=question,fact=fait,action=action,limit=limite,chart=chart))

    prix = prix_comparables(df,donnees)
    if prix:
        x = prix[0]
        ajouter("Quels prix ont changé à marchés comparables ?",
                f"Entre {x['months'][0]} et {x['months'][1]}, le prix du milieu pour « {x['product']} » passe de {fr(x['before'])} à {fr(x['after'])} {x['unit']} sur {x['markets']} marchés communs.",
                "Vérifiez les tarifs récents sur les mêmes marchés avant de réviser un budget. Comparez toujours le même produit dans la même unité.",
                "Chaque marché compte une fois par mois. Les cinq groupes les mieux couverts au maximum sont présentés, avec au moins trois marchés communs. Les prix nuls ou négatifs sont exclus.")
        sections[-1]["prices"] = prix
        sections[-1]["comparison"] = {
            "type":"bar","title":f"Prix médian · {x['product']}","unit":x["unit"],
            "note":f"{x['markets']} marchés communs · {x['context']}".rstrip(" ·"),
            "values":[{"label":mois,"value":valeur} for mois,valeur in zip(x["months"],[x["before"],x["after"]])]}

        lieu = "market_id" if "market_id" in df and df.market_id.notna().all() else "market"
        mois = df.date.dt.to_period("M")
        fin = mois.max()
        debut = max(mois.min(),fin-11)
        periode = pd.period_range(debut,fin,freq="M")
        presents = df.loc[mois.between(debut,fin) & df.price.gt(0),[lieu]].copy()
        presents["mois"] = mois.loc[presents.index]
        reseau = presents.groupby("mois")[lieu].nunique().reindex(periode,fill_value=0)
        total = int(df[lieu].nunique())
        actifs = int(presents[lieu].nunique())
        reguliers = int((presents.groupby(lieu).mois.nunique()==len(periode)).sum())
        bilan["market_count"] = total
        bilan["product_count"] = int(df.commodity.nunique())
        if len(periode)>1:
            ajouter("Les mêmes marchés répondent-ils chaque mois ?",
                    f"Sur les {actifs} marchés ayant transmis un prix positif entre {debut} et {fin}, {reguliers} ont fourni au moins un prix chacun des {len(periode)} mois. Sur tout le fichier, {total-actifs} marchés ne figurent pas dans cette période.",
                    "Pour suivre les prix, commencez par les marchés présents chaque mois et vérifiez ensuite la disponibilité du produit choisi." if reguliers else "Raccourcissez la période ou choisissez un produit mieux suivi avant de comparer les prix.",
                    "Un marché peut fournir des prix sur un produit et rester absent sur un autre. Le dernier mois peut être incomplet.",
                    {"type":"line","title":"Marchés avec au moins un prix positif","unit":"marchés","note":"",
                     "values":[{"label":str(k),"value":int(v)} for k,v in reseau.items()]})
    if r["sector"] in {"audiovisuel","botanique"} and r["metrics"] and r["metrics"][0]["label"] in {"Entrées au catalogue","Spécimens observés"}:
        question = "Comment se compose le catalogue ?" if r["sector"]=="audiovisuel" else "Quelles espèces sont représentées ?"
        ajouter(question,r["findings"][0]["detail"],r["actions"][0]["detail"],r["limits"][0],
                r["charts"][0] if r["charts"] else None)
    if bilan["suspects"]:
        nb=bilan["suspects"]
        simulation=next((c for c in r["charts"] if c["title"]=="Sensibilité aux doublons"),None)
        fait=f"Le fichier nettoyé contient {bilan['rows_clean']} lignes. Il en resterait {bilan['rows_clean']-nb} après retrait des répétitions possibles."
        if simulation:
            a,b=simulation["values"]
            unite=simulation["unit"] if simulation["unit"]!="unité source" else ""
            fait+=f" Le total des ventes passe de {fr(a['value'])} à {fr(b['value'])} {unite}."
        ajouter("Que changerait le retrait des doublons possibles ?",fait,
                "Comparez les références, les dates et les justificatifs. Retirez seulement les lignes qui décrivent la même opération.",
                "Deux événements distincts peuvent avoir des valeurs identiques.")
    if r["sector"]=="ventes" and r["metrics"] and r["metrics"][0].get("display_label")=="Montant enregistré, annulations comprises":
        ajouter("Quel montant faut-il vérifier avant de publier le total ?",r["metrics"][0]["display_detail"],
                "Isolez les commandes annulées et rapprochez les autres ventes des paiements reçus.",
                "Le fichier des ventes seul ne prouve pas le montant encaissé.")
    if r["sector"]=="ventes":
        premier=next((m for m in r["metrics"] if m["label"] in {"Part du premier produit identifié","Part de la première catégorie en montant"}),None)
        if premier:
            ajouter("Quel produit ou quelle catégorie pèse le plus dans les ventes ?",
                    f"« {premier['detail']} » représente {fr(premier['value'])} % du montant des ventes renseignées.",
                    f"Comparez le prix et les quantités de « {premier['detail']} » sur deux périodes complètes avant de modifier les commandes.",
                    "La part des ventes ne précise ni la marge ni les quantités encore en stock.",
                    next((c for c in r["charts"] if c["title"] in {"Contribution des produits","Contribution des catégories"}),None))
        mensuel = next((e["result"] for e in r["evidence"] if e["id"]=="comparaison_mensuelle"),None)
        if mensuel and mensuel["total"]["delta"] is not None:
            t = mensuel["total"]
            a,b = mensuel["months"]
            ajouter("Les deux derniers mois observés sont-ils comparables ?",
                    f"Les ventes renseignées passent de {fr(t['before'])} en {a} à {fr(t['after'])} en {b} ({mensuel['unit'] or 'unité non indiquée'}). Les totaux reposent respectivement sur {t['before_used']} et {t['after_used']} montants.",
                    "Comparez les mêmes jours de chaque mois et vérifiez les ventes manquantes avant de modifier les prévisions.",
                    "Un mois incomplet peut expliquer une partie de l’écart.",
                    next((c for c in r["charts"] if c["title"]=="Montants enregistrés par mois"),None))
    if r["sector"] in ("commandes","paiements") and len(r["metrics"])>=3 and r["metrics"][2]["label"]=="Montants en cours / attente":
        m=r["metrics"][2]
        valeur=fr(m["value"]) if m["value"] is not None else "inconnu"
        ajouter("Quelles opérations restent à suivre ?",f"{m.get('display_label',m['label'])} · {valeur} {m['unit']}. {m.get('display_detail',m['detail'])}",
                "Vérifiez les dates prévues et les confirmations de règlement ou de livraison. Relancez uniquement les dossiers dont le délai est dépassé.",
                "Un statut ouvert ne suffit pas pour établir un retard.",r["charts"][0] if r["charts"] else None)
    for preuve in r["evidence"]:
        if preuve["id"]!="comparaison_adaptative":
            continue
        p=preuve["result"]
        a,b=p["rows"][0],p["rows"][-1]
        ajouter(f"Comment varie « {nom(p['measure'])} » selon « {nom(p['dimension'])} » ?",
                f"La valeur du milieu est de {fr(a['value'])} pour « {a['label']} » ({a['used']} relevés) et de {fr(b['value'])} pour « {b['label']} » ({b['used']} relevés).",
                "Vérifiez que les deux groupes ont été mesurés de la même manière. Refaites la comparaison sur une autre période avant de généraliser.",
                "Ces chiffres décrivent les relevés disponibles. Ils ne donnent pas la cause de l’écart.",
                next((c for c in r["charts"] if c["values"]==p["rows"][:7] or c["values"]==p["rows"]),None))
        break
    if not sections or (r["sector"] not in {"botanique","audiovisuel","paiements","commandes"} and not any(s.get("chart") or s.get("prices") for s in sections)):
        constat=r["findings"][-1] if r["findings"] else None
        action=r["actions"][0] if r["actions"] else None
        questions={"stock":"Quels articles faut-il recompter ?", "industrie":"Quels lots faut-il contrôler ?",
                   "energie":"Comment interpréter la valeur la plus élevée ?", "clients":"Où se concentrent les inscriptions ?"}
        ajouter(questions.get(r["sector"],"Que peut-on conclure de ces données ?"),
                constat["detail"] if constat else "Les données ne suffisent pas pour établir une comparaison.",
                action["detail"] if action else "Précisez le sens des colonnes et l’objectif de l’analyse.",
                r["limits"][0] if r["limits"] else bilan["warning"], r["charts"][0] if r["charts"] else None)
    incomplets=[x for x in bilan["coverage"] if x["column"] in champs and x["available"]<x["total"]]
    if incomplets:
        pire=min(incomplets,key=lambda x:x["available"])
        col=nom(pire["column"])
        ajouter("Quelles données faut-il compléter en premier ?",
                f"« {col} » contient {pire['available']:,} valeurs utilisables sur {pire['total']:,}. Il reste {pire['total']-pire['available']} cas à vérifier.".replace(",", " "),
                f"Vérifiez les cellules vides et le format de « {col} » dans la source, puis comparez les résultats après correction.",
                "Une valeur absente ne vaut pas zéro.")
    return sections


def suivre_rapport(question,historique,rapport,d,scenario,selection):
    """Retrouve la section calculée à partir de la question ou de l’action affichée."""
    import re
    from .groupements import INTRO, GRAPHE, CERCLE, grouper
    from .requete import norm
    q=norm(question)
    visuel=re.fullmatch(INTRO+GRAPHE+r"(?: correspondant| de ces resultats)?",q)
    axe=re.fullmatch(r"(?:et )?par (.+)",q)
    precedent=next((norm(m["content"]) for m in reversed(historique) if m["role"]=="user"),"")
    sujet=precedent if visuel or axe else q
    for section in rapport.get("brief",[]):
        if sujet not in {norm(section["question"]),norm(section["action"])}:
            continue
        if axe:
            from .groupements import TITRES
            from .requete import mesures
            from .additivite import additive
            nums=mesures(d)
            options=[{"column":"count","label":"Nombre de lignes","detail":"Répartition des observations"}]
            if nums:
                for op in ("mean","median","sum","min","max"):
                    if op=="sum" and not any(additive(c) for c in nums):
                        continue
                    options.append({"column":op,"label":TITRES[op],"detail":"Choisir ensuite une mesure"})
            op=selection.get("operation")
            if op not in {item["column"] for item in options}:
                prompt="Quel calcul souhaitez-vous comparer sur le fichier actif ?"
                return {"answer":prompt,"tools":[],"mode":"local","clarification":{
                    "prompt":prompt,"kind":"operation","selection":{},"question":question,"options":options}}
            if op!="count":
                from .groupements import precision
                possibles=[c for c in nums if op!="sum" or additive(c)]
                if selection.get("measure") not in possibles:
                    return precision(d,scenario,"measure",possibles,{"operation":op},question)
            sujet="nombre de lignes" if op=="count" else TITRES[op]+" de "+selection["measure"]
            return grouper("diagramme du "+sujet+" par "+axe[1],[],d,scenario,selection)
        chart=section.get("comparison") or section.get("chart")
        texte=section["fact"]
        if section.get("prices"):
            x=section["prices"][0]
            texte+=f" La variation du prix médian est de {fr(x['change'])} %."
        if visuel and not chart:
            return None
        if visuel and re.search(CERCLE,q):
            texte+=" Ces valeurs ne sont pas des parts d’un même total. Je conserve la comparaison par période."
        if section.get("prices"):
            texte+="\n\nChaque marché compte une fois par mois. Seuls les prix positifs sont retenus."
        elif section.get("limit"):
            texte+="\n\n"+section["limit"]
        return {"answer":texte,"mode":"local","tools":["consulter_rapport"],
                "resolved_question":section["question"],"charts":[chart] if chart else []}
    return None
