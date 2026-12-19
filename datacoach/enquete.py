"""Enquêtes de variation sur des périodes observées dans le scénario actif."""
import re
from .additivite import additive
from .groupements import candidats, precision
from .inference import exclue
from .requete import dimensions, mesures, norm, table, valeur_sure
from .resultats import fr, nom

SENS = {"baisse":-1,"chute":-1,"recul":-1,"diminution":-1,"hausse":1,"augmentation":1,"progression":1}
SUJETS = {
    "ventes": ("montant_total","sales","revenue","quantite","units_sold"),
    "chiffre d affaires": ("montant_total","revenue","sales"),
    "ca": ("montant_total","revenue","sales"),
    "volumes": ("quantite","volume","units_sold"),
}

def intention(question):
    q = norm(question)
    grain = "Y" if q.endswith(" par an") else "M"
    q = re.sub(" par (?:mois|an)$","",q)
    m = re.fullmatch(r"(?:explique(?: moi)?|analyse|d ou vient|comment expliquer) (?:la |le |l )?(\w+) (?:de la |de l |des |du |de |d )(.+)",q)
    if m and m[1] in SENS:
        return m[2],SENS[m[1]],grain
    m = re.fullmatch(r"pourquoi (?:mes |nos |les |le |la |mon |ma |l )?(.+?) (?:sont en |est en |ont |a )?(baiss|diminu|chut|recul|augment|progress|mont|hauss)(?:e|ent|ee)?(?: t il| t elle| ils| elles)?",q)
    if m:
        return m[1],(-1 if m[2] in {"baiss","diminu","chut","recul"} else 1),grain


def local(texte):
    return {"answer":texte,"mode":"local","tools":["analyser_variation"]}


def enqueter(question,d,scenario,selection=None):
    demande = intention(question)
    if not demande:
        return None
    sujet,sens,grain = demande
    choix = selection or {}
    df = table(d,scenario)
    nums = mesures(d)
    options = [c for c in SUJETS[sujet] if c in nums] if sujet in SUJETS else candidats(d,sujet,nums)
    if not options:
        return None
    mesure = choix.get("measure")
    if mesure not in options:
        if len(options)>1:
            return precision(d,scenario,"measure",options,{},question)
        mesure = options[0]
    dates = [c for c in d.dates if not exclue(c)]
    if not dates:
        return local("Pour vérifier cette évolution, il faut une date par observation. Vérifiez les correspondances dans Qualité.")
    date = choix.get("group")
    if date not in dates:
        if len(dates)>1:
            return precision(d,scenario,"group",dates,{"measure":mesure},question,"year" if grain=="Y" else "month")
        date = dates[0]
    for c in df:
        if set(c.split("_")) & {"currency","devise","unit","unite","pricetype"} and df[c].nunique(dropna=False)>1:
            return local(f"Plusieurs valeurs de {nom(c)} sont présentes. Séparez les séries comparables avant de mesurer leur évolution.")
    periodes = df[date].dt.to_period(grain)
    recentes = periodes.dropna().sort_values().unique()[-2:]
    if len(recentes)<2:
        return local("Il faut au moins deux années observées." if grain=="Y" else "Il faut au moins deux mois observés.")
    avant,apres = recentes
    parties = [df.loc[periodes.eq(p)] for p in recentes]
    bases = [x.dropna(subset=[mesure]) for x in parties]
    if not all(len(x) for x in bases):
        return local("Une des deux dernières périodes ne contient aucune mesure exploitable. Impossible de confirmer la variation.")
    cumul = additive(mesure)
    op = "sum" if cumul else "mean"
    a,b = [float(x[mesure].agg(op)) for x in bases]
    delta = b-a
    titre = ("Total" if cumul else "Moyenne")+" · "+nom(mesure)
    if mesure=="montant_total":
        titre="Montant total des ventes" if "produit" in df else "Montant total"
    unite = d.unites.get(mesure) or ""
    suffixe = f" {unite}" if unite else ""
    variation = f"{fr(delta)}{suffixe}"
    if a>0:
        variation += f" ({fr(100*delta/a)} %)"
    attendu = "baisse" if sens<0 else "hausse"
    verdict = f"{attendu.capitalize()} observée" if delta*sens>0 else f"La {attendu} demandée ne se confirme pas"
    lignes = [f"**{verdict}**",f"{titre} de {fr(a)}{suffixe} en {avant} à {fr(b)}{suffixe} en {apres}. Écart de {variation}.",
              f"Deux dernières périodes observées selon {nom(date)}. {len(bases[0])} puis {len(bases[1])} lignes utilisables. Vérifiez que les périodes sont complètes."]
    exclus = len(df)-periodes.count()+sum(len(x)-len(y) for x,y in zip(parties,bases))
    if exclus:
        lignes.append(f"{exclus} lignes sans date ou sans mesure sur les périodes étudiées ont été écartées.")
    if apres.ordinal-avant.ordinal>1:
        lignes.append("Les périodes ne sont pas consécutives.")
    if delta:
        lignes.extend(facteurs(d,bases,mesure,op,delta))
    lignes.append("**À vérifier** Comparez la couverture des deux périodes avant d’attribuer une cause à cet écart.")
    r = local("\n\n".join(lignes))
    r["selection"] = {"measure":mesure,"group":date}
    r["charts"] = [{"type":"bar","title":titre,"unit":unite,"note":"Deux dernières périodes observées",
                    "values":[{"label":str(p),"value":v} for p,v in zip(recentes,[a,b])]}]
    return r


def facteurs(d,bases,mesure,op,delta):
    pistes = []
    for c in dimensions(d):
        if any(x[c].isna().any() or x[c].nunique()>100 for x in bases):
            continue
        # Une moyenne se décompose en sommes pondérées par l’effectif global.
        a,b = [x.groupby(c)[mesure].sum()/(len(x) if op=="mean" else 1) for x in bases]
        if len(a.index.union(b.index))<2:
            continue
        ecarts = b.sub(a,fill_value=0)
        cle = ecarts.idxmax() if delta>0 else ecarts.idxmin()
        if not valeur_sure(cle):
            continue
        note = " (absent sur une période)" if cle not in a or cle not in b else ""
        pistes.append((abs(ecarts[cle]),f"- {nom(c).capitalize()} · {cle}{note} contribue à hauteur de {fr(ecarts[cle])} à l’écart global."))
    if pistes:
        yield "**Principales contributions par axe**\n"+"\n".join(t for _,t in sorted(pistes,reverse=True)[:3])
        if len(pistes)>1:
            yield "Ces axes se recoupent. Leurs contributions ne s’additionnent pas."
        if op=="mean":
            yield "Chaque groupe est pondéré par son poids dans la période."
    if mesure=="montant_total" and "quantite" in mesures(d):
        if any(x.quantite.isna().any() or (x.quantite<=0).any() for x in bases):
            return
        (q1,p1),(q2,p2) = [(x.quantite.sum(),x[mesure].sum()/x.quantite.sum()) for x in bases]
        yield (f"**Quantités et montant par unité**\nÀ montant unitaire initial constant, la variation des quantités représente {fr((q2-q1)*p1)}. "
               f"Le reste, {fr(q2*(p2-p1))}, reflète la variation du montant moyen par unité. Le mélange de produits peut aussi l’expliquer.")
