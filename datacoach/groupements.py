"""Questions groupées résolues sur le schéma actif, indépendamment du fichier."""
import re
from .inference import exclue
from .requete import dimensions, mesures, norm, requete, table
from .resultats import fr, nom

CERCLE = r"(?:(?:diagramme|graphique) (?:circulaire|en secteurs|en camembert)|camembert)"
GRAPHE = rf"(?:{CERCLE}|diagramme|graphique|histogramme|graphe|courbe)"
INTRO = r"(?:(?:envoie|affiche|montre|trace|donne|fais|ais|generes?|calcule)(?: moi)?(?: en)? |quel est |quelle est |et )?(?:(?:le|la|un|une) )?"
VISUEL = rf"(?:{GRAPHE}|tableau)"
LIGNES = r"(?:nombre (?:de |d )?|combien (?:de |d )?|repartition des )?(?:releves|lignes|observations|enregistrements)"
OPERATIONS = {
    "moyenne":"mean", "moyen":"mean", "mediane":"median", "median":"median",
    "minimum":"min", "maximum":"max", "somme":"sum", "total":"sum",
}
TITRES = {"mean":"Moyenne","median":"Médiane","min":"Minimum","max":"Maximum","sum":"Somme"}
PERIODES = {"jour":"day","mois":"month","annee":"year","periode":"auto"}


def mots(texte):
    return {m.removesuffix("s") if len(m)>3 else m for m in norm(texte).split()
            if m not in {"de","du","des","d","l","la","le","les","en"}}


def candidats(d, expression, colonnes):
    """Priorité au nom exact, puis au libellé, aux synonymes et aux mots distinctifs."""
    termes = mots(expression)
    if not termes:
        return []
    scores = {}
    for c in colonnes:
        noms = {c, nom(c)} | {src for src,role in d.mapping.items() if role==c and not exclue(src)}
        for texte in noms:
            tokens = mots(texte)
            if expression == norm(c):
                score = 5
            elif expression == norm(texte):
                score = 4
            elif tokens == termes or norm(texte).replace(" ","")==expression.replace(" ",""):
                score = 3
            elif termes <= tokens:
                score = 2
            else:
                continue
            scores[c] = max(scores.get(c,0),score)
    if not scores:
        from .chat_calcul import famille
        familles = famille(termes)
        return sorted(c for c in colonnes if familles and len(termes)==1 and familles & famille(mots(c)))
    meilleur = max(scores.values())
    return sorted(c for c,v in scores.items() if v==meilleur)


def analyser_demande(q):
    q = re.sub("^"+INTRO, "", q, count=1)
    q = re.sub(rf"^{VISUEL} (?:pour |du |de |des )?(?:le |la )?", "", q, count=1)
    q = re.sub(rf" en {VISUEL}$", "", q)
    morceaux = re.split(r" (?:par|pour chaque|selon) ",q,maxsplit=1)
    if len(morceaux)!=2:
        return None
    sujet, axe = morceaux
    if re.fullmatch(LIGNES,sujet) or re.fullmatch(r"nombre (?:de|des) (?:ventes|commandes)",sujet):
        return "count",None,axe
    if sujet=="repartition":
        return "count",None,axe
    termes = sujet.split()
    if not termes:
        return None
    if termes[0] in OPERATIONS:
        op = OPERATIONS[termes.pop(0)]
    elif termes[-1] in OPERATIONS:
        op = OPERATIONS[termes.pop()]
    else:
        return None
    mesure = re.sub(r"^(?:de la |de l |des |de |du |d |la |le )", "", " ".join(termes))
    if not mesure or any(t in OPERATIONS and t != "total" for t in termes):
        return None
    return op,mesure,axe


def direct(question,d,scenario,selection=None):
    """Résout les demandes groupées simples quand les colonnes sont identifiables."""
    q=norm(question)
    sans_intro_visuelle=re.sub(rf"\b{VISUEL} pour (?:le |la |les )?", " ",q)
    if re.search(r"\b(?:et|ou|pour|avec|sans|sauf|entre|depuis|avant|apres|explique|compare|recommande)\b",sans_intro_visuelle):
        return None
    demande=analyser_demande(q)
    if not demande:
        return None
    op,mesure,axe=demande
    if axe not in PERIODES and len(candidats(d,axe,dimensions(d)))!=1:
        return None
    if axe in PERIODES and len(d.dates)!=1:
        return None
    if op!="count" and not candidats(d,mesure,mesures(d)):
        return None
    return grouper(question,[],d,scenario,selection)


def precision(d, scenario, kind, options, selection, question, grain=None):
    sujet = "la mesure" if kind=="measure" else "le regroupement"
    prompt = "Comment souhaitez-vous regrouper les données ?"
    if kind=="measure":
        prompt = "Quelle valeur souhaitez-vous analyser ?"
    elif grain:
        prompt = "Quelle date utiliser pour suivre l’évolution ?"
    donnees = table(d,scenario)
    items = []
    constants = []
    for c in options:
        serie = donnees[c]
        if kind=="measure":
            n = serie.count()
            unite = "valeur"
        else:
            n = (serie.dt.to_period({"day":"D","month":"M","year":"Y","auto":"M"}[grain])
                 if grain else serie).nunique()
            unite = {"day":"jour","month":"mois","year":"année","auto":"mois"}.get(grain,"groupe")
        if n:
            suffixe = "s" if n>1 and unite!="mois" else ""
            target = constants if kind=="group" and n==1 else items
            target.append({"column":c,"label":nom(c).capitalize(),"detail":f"{fr(n)} {unite}{suffixe}"})
    # Un champ constant ne permet pas de comparer plusieurs groupes.
    items = items or constants
    options = [item["column"] for item in items]
    choix = " ou ".join(f"« {c.replace('_',' ')} »" for c in options)
    texte = f"Quelle colonne utiliser pour {sujet} ? {choix}" if choix else f"Je ne trouve pas de colonne utilisable pour {sujet}. Vérifiez les correspondances dans Qualité."
    result = {"answer":texte,"mode":"local","tools":[]}
    if items:
        result["clarification"] = {"prompt":prompt,"kind":kind,"options":items,
                                   "selection":selection,"question":question}
    return result


def grouper(question,historique,d,scenario,selection=None):
    selection = selection or {}
    q = norm(question)
    q,n_temporel=re.subn(r" (?:dans le temps|au fil du temps)$"," par periode",q)
    cercle = bool(re.search(rf"\b{CERCLE}\b",q))
    graphique = bool(n_temporel or re.search(rf"\b{GRAPHE}\b",q))
    # Un suivi reprend le calcul du contexte actif, jamais les chiffres du texte.
    pct = r"(?:pourcentages?|poucentages?|parts? en pourcentage)"
    # Seul l’axe change. Conserver l’opération, la mesure choisie et le format.
    relance = re.fullmatch(r"(?:et )?(?:par|selon|pour chaque) (.+)",q)
    if relance:
        precedent = next((m for m in reversed(historique) if m["role"]=="user"),{})
        ancien = norm(precedent.get("content",""))
        base = ancien.removesuffix(" en pourcentage")
        if not analyser_demande(base):
            return None
        sujet = re.split(r" (?:par|pour chaque|selon) ",base,maxsplit=1)[0]
        cercle = bool(re.search(rf"\b{CERCLE}\b",base))
        graphique = bool(re.search(rf"\b{GRAPHE}\b",base))
        q = sujet+" par "+relance[1]
        if graphique and not re.search(rf"\b{GRAPHE}\b",sujet):
            q += " en camembert" if cercle else " en graphique"
        q += ancien[len(base):]
        selection = {"measure":precedent.get("selection",{}).get("measure"),**selection}
    suite = re.fullmatch(INTRO+VISUEL+r"(?: correspondant| de ces resultats| en pourcentages?)?",q)
    part = bool(re.search(rf"\b{pct}\b",q))
    if suite or re.fullmatch(rf"(?:(?:quel est|quels sont|et|donne moi|affiche|envoie|en) )?(?:le |les |leur |leurs |un )?(?:{VISUEL} (?:de |des |en )?)?{pct}",q):
        precedent = next((m for m in reversed(historique) if m["role"]=="user"),{})
        q = norm(precedent.get("content",""))
        selection = selection or precedent.get("selection",{})
    if suite and graphique and analyser_demande(q.removesuffix(" en pourcentage")):
        prefixe = "diagramme circulaire" if cercle else "graphique"
        if re.search(rf"\b{GRAPHE}\b",q):
            q = re.sub(rf"\b{GRAPHE}\b",prefixe,q,count=1)
        else:
            q = prefixe+" "+re.sub("^"+INTRO,"",q,count=1)
    if q.endswith(" en pourcentage"):
        part = True
        q = q.removesuffix(" en pourcentage")
    q,n = re.subn(r"\bpourcentages? (?:des |de )?(?=(?:releves|observations|lignes|enregistrements) )","nombre de ",q)
    part = part or bool(n)
    demande = analyser_demande(q)
    if not demande:
        return None
    op,mesure,axe = demande
    if part and op!="count":
        return {"answer":"Quel total souhaitez-vous utiliser comme référence pour ce pourcentage ?","mode":"local","tools":[]}
    grain = PERIODES.get(axe)
    if grain:
        possibles = [c for c in d.dates if not exclue(c)]
        groupes = possibles
    else:
        possibles = dimensions(d)
        groupes = candidats(d,axe,possibles)
    if selection.get("group") in (groupes or possibles):
        groupes = [selection["group"]]
    if len(groupes)!=1:
        choix = {"measure":selection["measure"]} if selection.get("measure") in mesures(d) else {}
        return precision(d,scenario,"group",groupes or possibles,choix,q if relance else question,grain)
    colonne = groupes[0]
    etiquette = axe if grain else nom(colonne)
    valeur = None
    if mesure:
        nums = mesures(d)
        choix = candidats(d,mesure,nums)
        if selection.get("measure") in (choix or nums):
            choix = [selection["measure"]]
        if len(choix)!=1:
            return precision(d,scenario,"measure",choix or nums,{"group":colonne},q if relance else question)
        valeur = choix[0]
    args = {"operation":op,"groups":[colonne],"measure":valeur,"limit":50,"date_grain":grain or "day"}
    return afficher(d,scenario,args,etiquette,q,graphique,cercle,part,selection)


def afficher(d,scenario,args,etiquette,q,graphique,cercle,part,selection):
    colonne=args["groups"][0]
    op=args["operation"]
    valeur=args.get("measure")
    grain=args.get("date_grain","day") if colonne in d.dates else None
    try:
        bilan = requete(d,args,scenario,chronologique=bool(grain))
    except ValueError as erreur:
        return {"answer":str(erreur),"mode":"local","tools":[]}
    if "error" in bilan:
        return {"answer":bilan["error"],"mode":"local","tools":[]}
    if grain=="auto":
        grain=bilan["date_grain"]
        etiquette={"day":"jour","month":"mois","year":"année"}[grain]
        args={**args,"date_grain":grain}
    points = [{"label":row["group"][colonne],"value":row["value"]} for row in bilan["rows"]]
    if not points:
        return {"answer":f"Aucune valeur utilisable pour « {etiquette} » dans ce scénario.",
                "tools":["interroger_donnees"],"mode":"local"}
    if grain:
        points.sort(key=lambda p:p["label"])
    total = bilan["matched"]-bilan["excluded"]
    entete = "Relevés" if op=="count" else TITRES[op]
    sujet = "Nombre de relevés" if op=="count" else f"{entete} de {nom(valeur)}"
    titre = f"{sujet} par {etiquette}"
    texte = f"**{fr(total)} relevés** · {bilan['groups_total']} groupes."
    if op=="count":
        texte += " Une ligne compte pour un relevé." if not valeur else f" Seules les valeurs renseignées de {nom(valeur)} sont comptées."
    if args.get("filters"):
        texte+=" Filtres conservés sur "+", ".join(dict.fromkeys(nom(f["column"]) for f in args["filters"]))+"."
    if bilan["excluded"]:
        texte += f" {fr(bilan['excluded'])} lignes sans valeur ou catégorie utilisable sont exclues."
    if bilan["truncated"]:
        texte += f" Seuls les {len(points)} derniers intervalles sont affichés." if grain else f" Seuls les {len(points)} résultats les plus élevés sont affichés."
    unite = bilan["unit"]
    lignes = [f"| {etiquette.capitalize()} | {entete} {unite} |","|---|---:|"]
    for point in points:
        label = re.sub(r"[\r\n|]", " ", point["label"])
        lignes.append(f"| {label} | {fr(point['value'])} |")
    if part:
        titre=f"Part des relevés par {etiquette}"
        unite="%"
        texte+=f" Les parts sont calculées sur les {fr(total)} relevés classés."
        lignes=[f"| {etiquette.capitalize()} | Relevés | Part |","|---|---:|---:|"]
        for point in points:
            label=re.sub(r"[\r\n|]", " ", point["label"])
            nb=point["value"]
            point["value"]=100*nb/total
            part_affichee=fr(point["value"]) if point["value"]>=0.01 else "< 0,01"
            lignes.append(f"| {label} | {fr(nb)} | {part_affichee} % |")
    reponse = {"mode":"local","tools":["interroger_donnees"],"resolved_question":q+(" en pourcentage" if part else ""),"answer":texte}
    reponse["analysis"]={**args,"visual":"donut" if cercle else "chart" if graphique else "table","percent":part}
    if selection:
        reponse["selection"] = {"group":colonne, "measure":valeur}
    if graphique:
        note = "Périodes observées uniquement" if grain else "Classement décroissant"
        if cercle:
            if op not in {"count","sum"} or any(p["value"]<0 for p in points) or not sum(p["value"] for p in points) or bilan["truncated"]:
                reponse["answer"]+=" Un cercle serait trompeur avec des données partielles, négatives ou non cumulables. Voici la comparaison."
            else:
                note="Parts du total · toutes les catégories"
                reponse["charts"]=[{"type":"donut","title":titre,"values":points,"unit":unite,"note":note}]
                return reponse
        reponse["charts"]=[{"type":"line" if grain else "bar","title":titre,"values":points,
                             "unit":unite,"note":f"{note} · colonne {colonne}"}]
    else:
        reponse["answer"] = f"**{titre}**\n\n{texte}\n\n"+"\n".join(lignes)
    return reponse
