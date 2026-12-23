"""Suggestions exécutables construites sur le scénario et le dernier calcul."""
import re

from .additivite import additive
from .requete import dimensions, mesures, norm, table, personnel, requete
from .resultats import nom

OPERATIONS = {"sum":"Somme", "mean":"Moyenne", "median":"Médiane", "min":"Minimum", "max":"Maximum", "count":"Nombre de relevés"}


def proposer_relances(d, scenario="current", analyse=None, objectif="", historique=(), question="", limite=4):
    df = table(d, scenario)
    if df.empty:
        return []
    nums = [c for c in mesures(d) if df[c].count() >= 2]
    groupes = [c for c in dimensions(d) if 2 <= df[c].nunique() <= 30]
    dates = [c for c in d.dates if c in df and not personnel(c) and df[c].dt.to_period("M").nunique() >= 2]
    mots = set(re.findall(r"\w+", norm(objectif)))
    mots_question = set(re.findall(r"\w+", norm(question)))
    def score(c):
        termes = set(norm(c + " " + nom(c)).split())
        return 2 * len(mots_question & termes) + len(mots & termes)
    nums.sort(key=lambda c: -score(c))
    groupes.sort(key=lambda c: -score(c))
    dates.sort(key=lambda c: -score(c))
    precedent = analyse if isinstance(analyse, dict) else {}
    mesure = precedent.get("measure")
    if mesure not in nums:
        mesure = nums[0] if nums else None
    operation = precedent.get("operation")
    if operation not in OPERATIONS or (operation != "count" and not mesure):
        operation = "sum" if mesure and additive(mesure) else "median" if mesure else "count"
    if operation == "sum" and not additive(mesure or ""):
        operation = "median"
    if operation == "count" and not precedent.get("measure"):
        mesure = None
    axes = precedent.get("groups") or []
    filtres = precedent.get("filters") or []
    deja = {norm(question)} | {norm(m.get("content", "")) for m in historique if m.get("role") == "user"}
    propositions, signatures = [], set()

    def ajouter(op, m, axe, grain="day", visuel="table", contexte=""):
        if len(propositions) >= limite:
            return
        plan = {"operation":op, "groups":[axe] if axe else [], "filters":filtres, "date_grain":grain, "visual":visuel}
        if m:
            plan["measure"] = m
        signature = repr(plan)
        libelle = f"{OPERATIONS[op]}" + (f" de {nom(m)}" if m else "")
        libelle += (f" par {nom(axe)}" if axe not in dates else f" par mois · {nom(axe)}") if axe else " · ensemble du fichier"
        if visuel == "chart":
            libelle = "Afficher le graphique · " + libelle
        if norm(libelle) in deja or signature in signatures:
            return
        try:
            bilan = requete(d, plan, scenario)
            if "error" in bilan or not bilan.get("observations_used"):
                return
        except (ValueError, TypeError, KeyError):
            return
        signatures.add(signature)
        propositions.append({"question":libelle, "context":contexte, "analysis":plan})

    if precedent and len(axes) == 1 and axes[0] in groupes + dates:
        axe = axes[0]
        if precedent.get("visual", "table") == "table":
            ajouter(operation, mesure, axe, precedent.get("date_grain", "day"), "chart", "Visualiser le calcul précédent.")
        if mesure and operation in {"mean", "median", "sum", "min", "max"}:
            alternatif = "median" if operation == "mean" else "mean"
            ajouter(alternatif, mesure, axe, precedent.get("date_grain", "day"), contexte="Comparer une autre mesure de tendance centrale.")
    for axe in groupes:
        if axe not in axes:
            ajouter(operation, mesure, axe, contexte="Comparer les groupes du fichier actif.")
    for date in dates:
        if date not in axes:
            ajouter(operation, mesure, date, "month", "chart", "Examiner les périodes observées.")
    if mesure:
        for autre in nums:
            if autre == mesure:
                continue
            for axe in groupes:
                op = "sum" if additive(autre) else "median"
                ajouter(op, autre, axe, contexte="Explorer une autre mesure disponible.")
                if len(propositions) >= limite:
                    break
    if len(propositions) < limite and mesure:
        for op in ("median", "mean", "min", "max"):
            ajouter(op, mesure, None, contexte="Examiner la mesure sur l’ensemble du fichier.")
    return propositions[:limite]


def executer_relance(d, scenario, plan):
    """Valide le calcul proposé avec le moteur de requêtes avant affichage."""
    from .groupements import afficher
    if not isinstance(plan, dict) or len(plan.get("groups", [])) > 1:
        raise ValueError("Au maximum une dimension de regroupement est autorisée.")
    plan = {**plan, "limit":50, "visual":plan.get("visual", "table")}
    if plan["visual"] not in {"table", "chart"}:
        raise ValueError("Visualisation invalide.")
    bilan = requete(d, plan, scenario)
    if "error" in bilan:
        raise ValueError(bilan["error"])
    if not plan.get("groups"):
        from .resultats import fr
        valeur = bilan["rows"][0]["value"]
        titre = OPERATIONS.get(plan.get("operation"), "Calcul")
        if plan.get("measure"):
            titre += " de " + nom(plan["measure"])
        return {"answer":f"**{titre}** · {fr(valeur)} {bilan['unit']} ({bilan['observations_used']} relevés).",
                "mode":"local", "tools":["interroger_donnees"], "analysis":plan}
    axe = plan["groups"][0]
    return afficher(d, scenario, plan, nom(axe), "Relance", plan["visual"] == "chart", False, False, {})


def repondre_adaptatif(question, rapport):
    """Répond à une suggestion adaptative avec la preuve qui l’a produite."""
    for i, suggestion in enumerate(rapport.get("adaptive_questions", [])):
        if norm(suggestion["question"]) != norm(question):
            continue
        preuves = rapport.get("evidence", [])
        if i >= len(preuves):
            return None
        preuve = preuves[i]
        p, ident = preuve["result"], preuve["id"]
        from .resultats import fr
        if ident == "ratio_adaptatif":
            t = p["total"]
            texte = f"Ratio observé · {fr(t['rate'])} % ({fr(t['numerator'])} / {fr(t['denominator'])}, {t['used']} paires)."
        elif ident == "contribution_adaptatif":
            t = p["rows"][0]
            texte = f"« {t['label']} » représente {fr(t['share'])} % du total connu. {p['categories_80']} groupes sur {p['categories']} couvrent 80 % du total."
        elif ident == "association_adaptative":
            texte = f"Corrélation de rang · {fr(p['coefficient'])} sur {p['used']} paires. Cette association ne démontre aucune cause."
        elif ident == "comparaison_adaptative":
            lignes = p["rows"]
            texte = "Médianes observées · " + ", ".join(f"{x['label']} · {fr(x['value'])} ({x['used']} relevés)" for x in (lignes[0], lignes[-1])) + "."
        else:
            return None
        return {"answer":texte + "\n\n" + preuve.get("method", ""), "mode":"local", "tools":[ident]}
    return None


def relances_recommandations(resultat, historique=(), question=""):
    """Propose la suite des actions réellement retournées par le rapport."""
    deja = {norm(question)} | {norm(m.get("content", "")) for m in historique if m.get("role") == "user"}
    recs = resultat.get("recommendations", {}).get("recommandations", [])
    ident = (resultat.get("recommendation") or resultat.get("plan") or {}).get("id")
    candidats = []
    if ident and "plan" not in resultat:
        candidats.append(f"Prépare un plan d’action pour la recommandation {ident}")
    for rec in recs:
        candidats.append(f"Explique la recommandation {rec['id']}")
    if recs and any(r["id"] == "doublons" for r in recs):
        candidats.append("Compare les recommandations avec et sans doublons")
    return [{"question":q, "context":"Poursuivre les recommandations du scénario actif."}
            for q in candidats if norm(q) not in deja][:4]
