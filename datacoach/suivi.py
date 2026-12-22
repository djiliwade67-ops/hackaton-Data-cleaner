"""Relances sur les paramètres validés, sans extraction de chiffres depuis le texte."""
import re
from .groupements import (INTRO, VISUEL, CERCLE, PERIODES, TITRES, OPERATIONS,
                          afficher, candidats, precision)
from .inference import exclue
from .requete import dimensions, mesures, norm, requete, table, valeur_sure
from .resultats import nom


def reprendre(question,historique,d,scenario,selection):
    q=norm(question)
    precedent=next((m for m in reversed(historique) if m["role"]=="user"),{})
    plan=precedent.get("analysis")
    if not plan:
        # Les anciens fils peuvent contenir uniquement la question précédente.
        from .groupements import direct
        contenu=norm(precedent.get("content",""))
        part_ancienne=contenu.endswith(" en pourcentage")
        ancien=direct(contenu.removesuffix(" en pourcentage"),d,scenario) if precedent else None
        plan=ancien.get("analysis") if ancien else None
        if not plan and precedent:
            index=next(i for i in range(len(historique)-1,-1,-1) if historique[i]["role"]=="user")
            if index:
                suivi=reprendre(contenu.removesuffix(" en pourcentage"),historique[:index],d,scenario,selection)
                plan=suivi.get("analysis") if suivi else None
        if not plan:
            return None
        if part_ancienne:
            plan={**plan,"percent":True}
    axe=re.fullmatch(r"(?:et |plutot |maintenant )?(?:par|selon|pour chaque) (.+)",q)
    formatage=re.fullmatch(INTRO+VISUEL+r"(?: correspondant| de ces resultats| du resultat| de ce resultat| en pourcentages?)?",q)
    pourcentage=re.fullmatch(r"(?:et |quel est |quels sont )?(?:en |leur |leurs |le |les )?pou?r?centages?",q)
    operation=re.fullmatch(r"(?:et |plutot )?(?:la |le |en )?("+"|".join(OPERATIONS)+")",q)
    filtre=re.fullmatch(r"(?:et )?(?:(?:uniquement|seulement) )?(?:pour|dans|a) (.+)",q)
    if not (axe or formatage or pourcentage or operation or filtre):
        return None
    args=dict(plan)
    op=args.get("operation")
    if op not in {*TITRES,"count"}:
        return None
    pending=args.pop("pending_axis",None)
    if pending and filtre:
        return None  # Nouvelle demande de filtre : laisser le modèle la traiter.
    if pending and not axe:
        if formatage and len(args.get("groups",[]))==1:
            col=args["groups"][0]
            resultat=afficher(d,scenario,args,nom(col),question,True,bool(re.search(CERCLE,q)),
                              args.get("percent",False),selection)
            resultat["answer"]=(f"Le regroupement par « {pending} » est indisponible. "
                                f"Voici le dernier calcul valide, par « {nom(col)} ».\n\n"+resultat["answer"])
            return resultat
        # Une relance ne doit pas réutiliser silencieusement l'ancien regroupement
        # lorsque le regroupement demandé est absent du fichier.
        return {"answer":f"Le regroupement par « {pending} » reste indisponible dans ce fichier. "
                         "Indiquez une colonne disponible pour poursuivre l’analyse.",
                "mode":"local","tools":[],"analysis":{**args,"pending_axis":pending}}
    visual=args.pop("visual","table")
    part=args.pop("percent",False)
    if filtre:
        # Reprendre uniquement les valeurs présentes dans les dimensions autorisées.
        valeur=filtre[1]
        df=table(d,scenario)
        correspondances=[]
        for col in dimensions(d):
            for v in df[col].dropna().astype(str).unique():
                if valeur_sure(v) and norm(v)==valeur:
                    correspondances.append((col,v))
        anciens={f["column"] for f in args.get("filters",[]) if isinstance(f,dict)}
        prioritaires=([p for p in correspondances if p[0] in anciens] or
                     [p for p in correspondances if p[0] in args.get("groups",[])] or correspondances)
        if len(prioritaires)!=1:
            return None  # Valeur inconnue ou ambiguë : le modèle cherche avec ses outils.
        col,v=prioritaires[0]
        args["filters"]=[f for f in args.get("filters",[]) if f.get("column")!=col]+[
            {"column":col,"operator":"eq","value":v}]
    if formatage:
        visual="table" if "tableau" in q else "donut" if re.search(CERCLE,q) else "chart"
    if operation:
        op=args["operation"]=OPERATIONS[operation[1]]
        args.pop("order",None)
        part=False
        if not args.get("measure"):
            nums=mesures(d)
            if selection.get("measure") not in nums:
                return precision(d,scenario,"measure",nums,{},question)
            args["measure"]=selection["measure"]
    if pourcentage or "pourcentage" in q:
        if op!="count":
            return {"answer":"Quelle base faut-il utiliser pour calculer cette part ?","tools":[],"mode":"local"}
        part=True
    grain=PERIODES.get(axe[1]) if axe else None
    if not axe and not args.get("groups"):
        try:
            bilan=requete(d,args,scenario)
        except (ValueError,TypeError) as exc:
            return {"answer":str(exc),"mode":"local","tools":[]}
        if "error" in bilan:
            return {"answer":bilan["error"],"mode":"local","tools":[]}
        ligne=bilan["rows"][0]
        from .resultats import fr
        unite=bilan["unit"]
        valeur=fr(ligne["value"]) if ligne["value"] is not None else "aucune valeur"
        titre=f"{TITRES[op]} de {nom(args['measure'])}" if op!="count" else "Nombre de relevés"
        texte=f"{titre} — {valeur} ({ligne['used']} observation(s)) {unite}"
        if args.get("filters"):
            texte+=" · Filtres précédents conservés."
        return {"answer":texte,"analysis":args,"mode":"local","tools":["interroger_donnees"]}
    if axe or not args.get("groups"):
        options=[c for c in d.dates if not exclue(c)] if grain else dimensions(d)
        matches=options if grain else candidats(d,axe[1],options) if axe else []
        if axe and not matches:
            return {"answer":f"Je ne trouve pas de colonne correspondant à « {axe[1]} » dans ce fichier.",
                    "mode":"local","tools":[],"analysis":{**args,"visual":visual,"percent":part,
                                                          "pending_axis":axe[1]}}
        if selection.get("group") in (matches or options):
            col=selection["group"]
        elif len(matches)==1:
            col=matches[0]
        else:
            return precision(d,scenario,"group",matches or options,selection,question,grain)
        args.update(groups=[col],date_grain=grain or "day")
        args.pop("order",None)
    if len(args["groups"])!=1:
        return None
    col=args["groups"][0]
    label=nom(col)
    if col in d.dates:
        label=next((k for k,v in PERIODES.items() if v==args.get("date_grain","day")),label)
    args["limit"]=50
    return afficher(d,scenario,args,label,question,visual!="table",visual=="donut",part,selection)


def regularite(question,d,scenario,selection):
    """Compare les identités présentes sur toutes les périodes, pas les effectifs seuls."""
    import pandas as pd
    from .requete import table
    q=norm(question)
    m=re.fullmatch(r"(?:est ce que )?(?:les memes|quels|quelles) (.+?) (?:repondent(?: ils| elles)?|sont(?: ils| elles)? present(?:e)?s|apparaissent(?: ils| elles)?) (?:chaque|tous les|toutes les) (mois|annees?|jours?)",q)
    if not m:
        return None
    grain=PERIODES[m[2].removesuffix("s") if m[2]!="mois" else "mois"]
    dims=dimensions(d)
    groupes=candidats(d,m[1],dims)
    if selection.get("group") in (groupes or dims):
        col=selection["group"]
    elif len(groupes)==1:
        col=groupes[0]
    else:
        return precision(d,scenario,"group",groupes or dims,{},question)
    dates=[c for c in d.dates if not exclue(c)]
    if selection.get("date") in dates:
        date=selection["date"]
    elif len(dates)==1:
        date=dates[0]
    else:
        result=precision(d,scenario,"group",dates,{"group":col},question,grain)
        if result.get("clarification"):
            result["clarification"]["kind"]="date"
        return result
    df=table(d,scenario)
    temps=df[date].dt.to_period({"month":"M","year":"Y","day":"D"}[grain])
    if temps.nunique()<2:
        return {"answer":"Il faut au moins deux périodes renseignées pour vérifier la régularité.","mode":"local","tools":[]}
    fin=temps.max()
    debut=max(temps.min(),fin-11)
    periodes=pd.period_range(debut,fin,freq=fin.freq)
    actifs=df.loc[temps.between(debut,fin),col].dropna()
    index=temps.loc[actifs.index]
    effectifs=actifs.groupby(index).nunique().reindex(periodes,fill_value=0)
    reguliers=int((index.groupby(actifs).nunique()==len(periodes)).sum())
    n=actifs.nunique()
    texte=(f"**{nom(col).capitalize()} · {reguliers} sur {n}** présents à chaque période de {debut} à {fin}. "
           f"Une présence correspond à au moins une ligne. Les périodes sans relevé comptent aussi. "
           f"Comparaison limitée aux 12 dernières périodes du fichier.")
    return {"mode":"local","tools":["regularite"],"answer":texte,"charts":[{
        "type":"line","title":f"Présence par période · {nom(col)}","unit":"","note":"Valeurs distinctes",
        "values":[{"label":str(p),"value":int(n)} for p,n in effectifs.items()]}]}
