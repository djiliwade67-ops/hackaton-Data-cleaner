"""Sélection d'indicateurs par objectif et structure, indépendamment du secteur."""
from .kpi_decision import CATALOGUE, evaluer, additive
from .requete import dimensions, mesures, norm
from .inference import exclue
from .resultats import nom
from .profils import detecter

# Les préférences métier départagent les colonnes sans mention explicite.
PREFERENCES = {
    "ventes": ("montant_total","produit","date_vente"),
    "commandes": ("montant_commande","statut_commande","date_commande"),
    "paiements": ("montant_paye","statut_paiement","date_paiement"),
    "industrie": ("defauts","machine","atelier"),
    "energie": ("consommation","kwh","site"),
    "stock": ("stock","produit"),
    "clients": ("ville","date_inscription"),
    "botanique": ("species","espece"),
    "audiovisuel": ("type","format","date_added"),
}

def mention(c,q):
    noms = {norm(c), norm(nom(c))}
    if c=="montant_total":
        noms.update({"chiffre d affaires","ca"})
    return max((len(n) for n in noms if n and re.search(r"\b"+re.escape(n)+r"s?\b",q)),default=0)

import re

MOTS={
 "concentration":("concentration","hhi","gini","shannon","pareto","contribution","dependance","repartition","diversite","dominant","cr4","pese le plus","depend on","trop dependant"),
 "dispersion":("dispersion","variabilite","variation","volatil","atypique","aberrant","extreme","interquartile","stabilite","fluctue","stable","irregulier","coefficient de variation"),
 "evolution":("evolution","croissance","decroissance","tendance","progresse","en hausse","en baisse","augmente","diminue","au fil du temps","temporel","mensuel","annuel","volatil","periode"),
 "disparite":("disparite","ecart","compar","difference","inegal","performance","contrast"),
 "association":("correlation","spearman","pearson","association","relation","facteur"),
 "association_categories":("cramer","tableau croise","dependance categorielle"),
 "ratio":("ratio","rendement","conversion","reussite","echec","efficacite","efficience","utilisation","non conformite"),
 "objectif":("objectif","cible","seuil","conformite","atteinte"),
 "statut":("statut","etat"),
 "qualite":("qualite","completude","couverture","doublon","validite","manquant")
}
def prioritaires(question):
    q=norm(question)
    # Évolution et dispersion sont distinctes : la volatilité temporelle a priorité.
    order=["evolution","concentration","association_categories","association","disparite","objectif","ratio","dispersion","statut","qualite"]
    return [op for op in order if any(re.search(r"(?<!\w)"+re.escape(x),q) for x in MOTS[op])]

def plan_local(d,objectif,secteur=None):
    nums=mesures(d); cats=dimensions(d); dates=[c for c in d.dates if not exclue(c)]
    q=norm(objectif)
    prefs=PREFERENCES.get(secteur or detecter(d.propre.columns),())
    def mentions(c):
        tokens=set(norm(c).split())
        return (mention(c,q),sum(len(x) for x in tokens & set(q.split()) if len(x)>2),
                any(x==c or x in tokens for x in prefs))
    dates.sort(key=mentions,reverse=True)
    nums=sorted(nums,key=lambda c:(mentions(c),c=="montant_total",additive(c)),reverse=True)
    cats=sorted(cats,key=lambda c:(mentions(c), c not in {"currency","devise","unit","unite","pricetype","priceflag","price_type"}),reverse=True)
    plans=[]
    m=nums[0] if nums else None; g=cats[0] if cats else None; dt=dates[0] if dates else None
    if m and dt: plans.append({"operation":"evolution","measure":m,"date":dt})
    if g and (not m or additive(m) or not objectif.strip() or "concentration" in prioritaires(objectif)):
        plans.append({"operation":"concentration","group":g,**({"measure":m} if m and additive(m) else {})})
    if m and g: plans.append({"operation":"disparite","measure":m,"group":g})
    if m: plans.append({"operation":"dispersion","measure":m,"ratio_scale":bool(additive(m))})
    if len(nums)>=2: plans.append({"operation":"association","measure":m,"related":nums[1]})
    if len(cats)>=2: plans.append({"operation":"association_categories","group":g,"related":cats[1]})
    plans.append({"operation":"qualite",**({"measure":m} if m else {})})
    prior=prioritaires(objectif)
    return sorted(plans,key=lambda x:prior.index(x["operation"]) if x["operation"] in prior else len(prior))

def valider_plans(plans,d):
    if not isinstance(plans,list): return []
    valid=[]
    cols=set(mesures(d)+dimensions(d)+d.dates)
    allowed={"operation","measure","group","related","date","denominator","target","direction","status","aggregation","grain","ratio_scale","filters"}
    for p in plans[:5]:
        if not isinstance(p,dict) or not isinstance(p.get("operation"),str) or p["operation"] not in CATALOGUE:continue
        clean={k:v for k,v in p.items() if k in allowed}
        if any(not isinstance(clean[k],str) or clean[k] not in cols for k in {"measure","group","related","date","denominator","target"} & clean.keys()):continue
        if clean not in valid:valid.append(clean)
    return valid

def selectionner(d,objectif,scenario,secteur=None):
    plans=valider_plans(d.plan.get("decision_kpis",[]),d)+plan_local(d,objectif,secteur)
    prior=prioritaires(objectif)
    if prior:
        plans.sort(key=lambda p:prior.index(p["operation"]) if p["operation"] in prior else len(prior))
    chosen=[]; seen=set(); metrics=[]; charts=[]; evidence=[]; actions=[]
    for p in plans:
        op=p["operation"]
        if op in seen:continue
        try:
            res=evaluer(d,p,scenario)
        except (ValueError,KeyError,TypeError,AttributeError,OverflowError):continue
        if not res["metrics"]:continue
        # Qualité reste dans sa propre rubrique et ne remplace pas un KPI métier.
        if op=="qualite":continue
        seen.add(op); chosen.append(p)
        top = res["metrics"][:2]
        if op == "concentration":
            top = top[::-1]
        metrics+=top; charts+=res["charts"][:1]
        for k in top:
            evidence.append({"id":"KPI · "+k["label"],"method":k["formula"],"used":k["used"],"excluded":k["excluded"],"note":k["interpretation"]})
        actions.append({"title":top[0]["display_label"],"detail":top[0]["action"],"priority":top[0]["criticality"]})
        if len(chosen)>=3:break
    # Compléter les vues avec les distributions et associations calculables.
    # Les KPI prioritaires restent ceux du plan sélectionné ci-dessus.
    types = {c["type"] for c in charts}
    for p in plans:
        if len(charts)>=6:break
        if p["operation"] in seen or p["operation"] not in {"dispersion","disparite","association","association_categories"}:
            continue
        try:
            res=evaluer(d,p,scenario)
        except (ValueError,KeyError,TypeError,AttributeError,OverflowError):continue
        for c in res["charts"]:
            if c["type"] not in types:
                charts.append(c); types.add(c["type"])
        seen.add(p["operation"])
    quality=[]
    try: quality=evaluer(d,{"operation":"qualite"},scenario)["metrics"]
    except (ValueError,TypeError,KeyError):pass
    return {"decision_metrics":metrics[:6],"decision_charts":charts[:6],"decision_actions":actions,
            "decision_evidence":evidence,"quality_metrics":quality,"decision_plan":chosen}

def demande_locale(question,d,scenario,override=None):
    """Ne devine pas les paramètres de questions composites ni les modalités absentes."""
    q=norm(question); ops=override or prioritaires(question)
    if re.search(r"\b(pour|concernant|durant|dans|202[0-9]|201[0-9]|filtre|sauf|sans|versus)\b",q):return None
    if len(ops)>1 and override is None:
        results=[demande_locale(question,d,scenario,[op]) for op in ops[:3]]
        if len(ops)<=3 and all(results):
            return {"metrics":[k for r in results for k in r["metrics"][:2]],"charts":[c for r in results for c in r["charts"][:1]]}
        return None
    if len(ops)!=1:return None
    op=ops[0]
    if op not in {"concentration","dispersion","evolution","disparite","association","association_categories","qualite"}:return None
    nums=mesures(d); cats=dimensions(d); dates=[c for c in d.dates if not exclue(c)]
    for col in cats:
        for val in d.propre[col].dropna().unique():
            token=norm(val)
            if len(token)>2 and token!=norm(col) and re.search(r"(?<!\w)"+re.escape(token)+r"(?!\w)",q):
                return None
    foundm=[m for m in nums if mention(m,q)]
    foundg=[g for g in cats if mention(g,q)]
    def choose(found,all):return found[0] if len(found)==1 else all[0] if not found and len(all)==1 else None
    m=choose(foundm,nums);g=choose(foundg,cats);dt=choose([c for c in dates if mention(c,q)],dates)
    p={"operation":op}
    if op in {"evolution","dispersion","disparite"}:
        if not m:return None
        p["measure"]=m
    if op in {"disparite","concentration","association_categories"}:
        if not g:return None
        p["group"]=g
    if op=="concentration" and len(foundm)==1:p["measure"]=foundm[0]
    if op=="dispersion":p["ratio_scale"]=bool(m and additive(m))
    if op=="evolution":
        if not dt:return None
        p["date"]=dt
        if "annuel" in q:p["grain"]="year"
    if op=="association":
        pair=foundm if len(foundm)==2 else nums if len(nums)==2 else []
        if len(pair)!=2:return None
        p.update(measure=pair[0],related=pair[1])
    if op=="association_categories":
        pair=foundg if len(foundg)==2 else cats if len(cats)==2 else []
        if len(pair)!=2:return None
        p.update(group=pair[0],related=pair[1])
    if op=="qualite" and len(foundm)==1:p["measure"]=foundm[0]
    try:return evaluer(d,p,scenario)
    except (ValueError,TypeError,KeyError,AttributeError):return None
