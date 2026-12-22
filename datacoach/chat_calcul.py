"""Résolution locale prudente des questions chiffrées simples, sans noms de fichiers."""
import re
from .schema import ANNEES_SORTIE, identifiant
from .resultats import nom as libelle
from .requete import dimensions, mesures, norm, requete, valeur_sure

LEXIQUE = {
    "prix": {"prix","price","cher","chere","chers","cheres","couteux","cost","cout","cheap","cheapest","expensive"},
    "temperature": {"temperature","temperatures","temp","chaleur"},
    "quantite": {"quantite","quantites","quantity","volume","unites","units"},
    "duree": {"duree","duration","temps","time","retard","delay"},
    "score": {"score","scores","note","notes","grade","grades"},
    "consommation": {"consommation","consumption","energie","energy","kwh"},
    "montant": {"montant","amount","revenue","chiffre","vente","ventes","sale","sales"},
    "marche": {"marche","marches","market","markets"},
    "ville": {"ville","villes","city","cities"},
    "machine": {"machine","machines","equipment","equipement"},
    "produit": {"produit","produits","commodity","commodities","product","products","article"},
    "region": {"region","regions","zone","zones","area"},
    "departement": {"departement","department","admin2"},
    "pays": {"pays","country"},
    "categorie": {"categorie","category"},
    "espece": {"espece","species"},
    "statut": {"statut","status"},
}
def mots(v): return set(norm(v).split())
def famille(words):
    return {k for k,v in LEXIQUE.items() if words & v}
def correspond(col, q):
    c=mots(col)
    return bool(c & q or famille(c) & famille(q))

def cible_mesure(d, nums, q, qw):
    # Le nom du fichier source reste utilisable après une correction de colonne.
    explicites = {d.mapping.get(c,c) for c in d.original.columns
                  if d.mapping.get(c,c) in nums and f" {norm(c)} " in f" {q} "}
    if explicites:
        return list(explicites)
    if qw & {"annee","year"} and qw & {"sortie","release","released"}:
        return [c for c in nums if c in ANNEES_SORTIE]
    organes = {"sepal":"sepale","petal":"petale"}
    axes = {"length":"longueur","width":"largeur"}
    tokens = {w.removesuffix("s") for w in qw}
    if tokens & (set(organes) | set(organes.values())):
        def compatible(c):
            texte = c.replace("_","")
            for lexique in (organes, axes):
                demandes = [(a,b) for a,b in lexique.items() if tokens & {a,b}]
                if demandes and not all(a in texte or b in texte for a,b in demandes):
                    return False
            return all(u in texte for u in tokens & {"cm","mm"})
        return [c for c in nums if compatible(c)]
    candidates = [c for c in nums if correspond(c,qw)]
    exact = [c for c in candidates if f" {norm(c)} " in f" {q} "]
    return exact or candidates


def calculer(question,d,scenario,*,strict=False,plan=None):
    """Ne devine pas une opération complexe, une colonne ambiguë ou une valeur absente."""
    q=norm(question); qw=mots(question)
    if re.search(r"\b(moyenne|moyen|average|mean)\b",q): op="mean"
    elif re.search(r"\b(median|mediane|medianes)\b",q): op="median"
    elif re.search(r"\b(plus ancienne|plus ancien|oldest|minimum|minimal|minimale|plus bas|plus basse|moins cher|moins chere|plus faible|lowest|cheapest|smallest|minimum|min)\b",q): op="min"
    elif re.search(r"\b(plus recente|plus recent|newest|maximum|maximal|maximale|plus haut|plus haute|plus eleve|plus elevee|plus cher|plus chere|plus grand|plus grande|highest|largest|maximum|max)\b",q): op="max"
    elif re.search(r"\b(somme|total|sum)\b",q): op="sum"
    elif re.search(r"\b(combien de films|combien de series|combien de lignes|nombre de lignes|nombre d observations|how many rows)\b",q): op="count"
    else: return None
    # Comparaisons composées, ratios, négations et questions en plusieurs opérations -> IA.
    if re.search(r"\b(compar|compare|comparaison|ratio|pourcentage|sans|sauf|entre|versus|contre|difference|ecart|evolution)\b",q): return None
    if re.search(r"\b(moyenne|moyen|average|mean|mediane|median)\b",q) and re.search(r"\b(minimum|maximum|plus bas|plus haut|plus faible|plus eleve|moins cher|plus cher|lowest|highest)\b",q): return None
    nums=mesures(d)
    if any(identifiant(d.mapping.get(c,c)) and f" {norm(c)} " in f" {q} " for c in d.original):
        return None
    candidates=cible_mesure(d,nums,q,qw)
    measure=None if op=="count" else (candidates[0] if len(candidates)==1 else None)
    if op!="count" and measure is None:
        if qw & {"sepal","sepale","sepales","petal","petale","petales","cm","mm","annee","year","ancienne","ancien","oldest","newest"}:
            return None
        if not strict and len(nums)==1 and not candidates and nums[0] not in ANNEES_SORTIE: measure=nums[0]
        else: return None
    cats=dimensions(d)
    filters=[]
    # Recherche des catégories citées sur le fichier lui-même. Pas d'exemple codé.
    stop={"de","du","la","le","les","un","une","des","en","a","et","ou","par","dans","sur","prix","date","jour","total","min","max","moyenne"}
    for c in cats:
        matches=[]
        for v in d.propre[c].dropna().unique():
            if not valeur_sure(v): continue
            n=norm(v)
            if len(n)<2 or n in stop: continue
            if c in {"type","format","content_type"}:
                termes = {"movie":{"films","film"}, "film":{"films","film"},
                          "tv show":{"serie","series"}, "series":{"serie","series"}}
                if qw & termes.get(n,set()):
                    matches.append((len(n),str(v),"eq"))
                    continue
            if re.search(r"(?<!\w)"+re.escape(n)+r"(?!\w)",q):
                matches.append((len(n),str(v),"eq"))
            elif re.search(r"\([^()]+\)",str(v)):
                # Les catégories multilingues peuvent contenir une appellation alternative.
                for part in re.findall(r"\(([^()]+)\)",str(v)):
                    n2=norm(part)
                    if len(n2)>2 and re.search(r"(?<!\w)"+re.escape(n2)+r"(?!\w)",q):
                        matches.append((len(n2),str(v),"eq"))
        if matches:
            # Si plusieurs modalités citées, ne réduit pas arbitrairement la question.
            values={v for _,v,_ in matches}
            if len(values)>1: return None
            filters.append({"column":c,"operator":"eq","value":matches[0][1]})
    if filters and re.search(r"\bpour\b.*\b(et|ou)\b",q):
        return None
    if not filters and op=="count":
        # Une recherche explicite dans une ville peut légitimement ne rien trouver.
        ville = re.fullmatch(r"(?:combien de lignes|nombre de lignes) (?:pour|dans) la ville de ([a-z]+(?: [a-z]+){0,3})",q)
        if ville and "ville" in cats and not qw & {"et","ou","avec","en","par"}:
            filters.append({"column":"ville","operator":"eq","value":ville[1]})
        elif qw & {"film","films","serie","series"}:
            return None
    groups=[c for c in cats if correspond(c,qw) and not any(f["column"]==c for f in filters)]
    date_demandee=bool(qw & {"date","dates","jour","jours","quand","when","mois","month","annee","year"})
    if measure in ANNEES_SORTIE: date_demandee=False
    if date_demandee and len(d.dates)==1: groups.append(d.dates[0])
    elif date_demandee and len(d.dates)>1:
        named=[c for c in d.dates if norm(c) in q]
        if len(named)!=1: return None
        groups.extend(named)
    if len(groups)>4: return None
    if op in {"min","max"} and not groups and re.search(r"\b(quel|quelle|ou|where|which)\b",q):
        # Une question de localisation sans dimension identifiable appelle une clarification.
        if qw & {"ou","where","quand","when"}: return None
    if re.search(r"\b\d{4}\b",q): return None # dates explicites -> plan IA
    # Empêche une réponse globale erronée si une entité semble demandée mais non reconnue.
    if cats and not filters and re.search(r"\b(pour|concernant|du|de la|of|etait|etait il|a ete|was|were)\b",q):
        return None
    args={"operation":op,"groups":groups,"filters":filters,"limit":50 if op in {"min","max"} else 10,
          "order":"asc" if op=="min" else "desc",
          "date_grain":"month" if qw & {"mois","month"} else "year" if qw & {"annee","year"} else "day"}
    if measure: args["measure"]=measure
    if op == "sum" and measure:
        from .additivite import additive
        if not additive(measure):
            return "Je ne peux pas justifier une somme pour cette mesure. Précisez son unité et ce que représente une ligne."
    r=requete(d,args,scenario)
    if "error" in r: return r["error"]+" "+str(r.get("context",{}))
    if (not r["matched"] and op!="count") or not r["rows"] or r["rows"][0]["value"] is None:
        return "Aucune observation exploitable ne correspond aux filtres sélectionnés."
    if plan is not None:
        plan.update(args)
    nom={"min":"Minimum","max":"Maximum","mean":"Moyenne","median":"Médiane","sum":"Somme","count":"Nombre"}[op]
    unit=r["unit"]
    if not unit:
        for c in ("currency","devise","unit","unite"):
            x=r["context"].get(c,{})
            if x.get("distinct")==1: unit += (" " if unit else "")+x["values"][0]
    rows=r["rows"]
    if op in {"min","max"}: rows=[x for x in rows if x["value"]==rows[0]["value"]]
    def fmt(x):
        if measure in ANNEES_SORTIE:
            return format(x,".10g")
        return format(x,",.10g").replace(","," ")
    lines=[f"{nom} — {libelle(measure) if measure else 'observations'}"+(f" ({'; '.join(f['column']+' = '+f['value'] for f in filters)})" if filters else "")+" :"]
    for x in rows:
        label=" · ".join(f"{k} : {v}" for k,v in x["group"].items())
        lines.append(f"{label+' — ' if label else ''}{fmt(x['value'])}{' '+unit if unit else ''} ({x['used']} observation(s) dans ce groupe)")
    if op=="count" and filters and not r["matched"]:
        lines.append("Aucune correspondance exacte dans ce fichier. Vérifiez l’orthographe et les valeurs absentes.")
    if op in {"min","max"} and r["first_value_ties"]>len(rows): lines.append(f"{r['first_value_ties']} groupes ex æquo au total; affichage limité.")
    elif op not in {"min","max"} and r["truncated"]: lines.append(f"Affichage de {len(rows)} groupes sur {r['groups_total']}.")
    for c,info in r["context"].items():
        if info["distinct"]>1: lines.append(f"Contexte : {c} présente {info['distinct']} modalités; vérifier la comparabilité.")
    lines.append(f"Source : fichier actif, {r['matched']} observations après filtrage, {r['excluded']} exclues (valeurs/dimensions manquantes). Outil : interroger_donnees.")
    return "\n\n".join(lines)
