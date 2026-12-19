"""Orchestration et construction d'un rapport à partir de résultats calculés."""
from .profils import PROFILS, detecter
from .ventes import analyser_ventes
from .operations import statuts, stock, clients
from .secteurs import industrie, energie, generique, catalogue_video, botanique
from .questions import proposer
from .diagnostic import diagnostic
from .mapping import ROLES
from .objectif_rapport import prioriser
from .approfondissement import enrichir
from .adaptatif import analyser_adaptatif

def analyser(donnees, nom, secteur="auto", scenario="current", objectif=""):
    base = donnees.propre
    df = base.drop(index=donnees.suspects,errors="ignore") if scenario=="without" else base
    detecte = detecter(df.columns)
    profil = detecte if secteur=="auto" else secteur
    if profil not in PROFILS:
        raise ValueError("Secteur non reconnu.")
    if profil=="ventes":
        r=analyser_ventes(df,base,donnees.suspects,donnees)
    elif profil in {"paiements","commandes"}:
        r=statuts(df,donnees,profil)
    elif profil=="stock":
        r=stock(df,donnees)
    elif profil=="clients":
        r=clients(df,donnees)
    elif profil=="audiovisuel":
        r=catalogue_video(df,donnees)
    elif profil=="botanique":
        r=botanique(df,donnees)
    elif profil=="industrie":
        r=industrie(df,donnees)
    elif profil=="energie":
        r=energie(df,donnees)
    else:
        r=None
    if r is None:
        r=generique(df,donnees)
        if not r["metrics"]:
            r=analyser_adaptatif(df,donnees,objectif) or r
        if profil!="generique":
            r["limits"].insert(0,"Le secteur choisi ne possède pas les mesures indispensables : résultats génériques seulement.")
    r = enrichir(r, df, donnees, profil)
    from .selection_kpi import selectionner
    r.update(selectionner(donnees,objectif,scenario,profil))
    qualite = diagnostic(df, donnees)
    source = donnees.anomalies
    if scenario == "without":
        source = [dict(a, titre="Avant simulation · " + a["titre"]) for a in source]
    date_metier = {"ventes":"date_vente","commandes":"date_commande","paiements":"date_paiement","clients":"date_inscription","energie":"date_mesure"}.get(profil)
    colonnes_date = ([date_metier] if date_metier in donnees.dates else donnees.dates)
    dates = [df[c].dropna() for c in colonnes_date]
    dates = [d for d in dates if len(d)]
    periode = f"{dates[0].min():%d/%m/%Y} – {dates[0].max():%d/%m/%Y}" if dates else "Période non déterminée"
    prioriser(r,objectif)
    questions = proposer(r, donnees, profil)
    r.update({"filename":nom,"sector":profil,"sector_label":("Exploration adaptative · secteur à confirmer" if profil=="generique" and r.get("adaptive_mode") else PROFILS[profil]),"detected_sector":detecte,"sectors":PROFILS,
              "scenario":scenario,"rows":len(df),"source_rows":len(donnees.original),"columns":len(df.columns),
              "period":periode,"suspects":len(donnees.suspects),"quality":source + qualite["bias_checks"],"diagnostic":qualite,
              "schema":donnees.source_schema,"mapping_roles":sorted(ROLES),
              "journal":donnees.journal,"questions":questions[:4],"objective":objectif,
              "summary":" ".join(x["detail"] for x in r["findings"]) or "Aucun constat métier démontré.",
              "method":"Original conservé; formats interprétés avec contrôles; doublons exacts avec identifiant supprimés; doublons suspects conservés sauf scénario explicite; aucune imputation."})
    if r.get("decision_metrics"):
        from .resultats import phrase
        conclusions = []
        for indicateur in r["decision_metrics"]:
            if indicateur["label"] in {"Concentration HHI", "Variation relative", "Coefficient de variation"}:
                continue
            conclusions.append(phrase(indicateur))
            if len(conclusions) == 3:
                break
        r["summary"]=" ".join(conclusions)+" "+r["summary"]
        r["method"] += " KPI décisionnels sélectionnés selon l'objectif et la structure des données; critères et hypothèses explicités."
        r["limits"].append("Les KPI descriptifs ne justifient pas à eux seuls un seuil métier, une causalité ou une décision automatique.")
    if r.get("adaptive_mode"):
        if profil=="generique" and r["adaptive_mode"]=="ia" and donnees.plan.get("sector_hint"):
            r["sector_label"] = donnees.plan["sector_hint"]+" · hypothèse IA"
            r["limits"].append("Le secteur proposé est une hypothèse du modèle, pas une classification confirmée.")
        r["method"] += " Analyse adaptative : opérations sélectionnées par plan borné, exécutées et contrôlées par Python."
        r["objective_status"] = ("Plan IA validé; calculs locaux." if r["adaptive_mode"]=="ia" else "Comparaisons exploratoires locales; contexte à confirmer.")
    if not r["metrics"] and profil=="generique":
        from .plan_adaptatif import catalogue
        mesures = catalogue(donnees)["measures"]
        if mesures:
            nom_mesure = mesures[0]["column"]
            r["questions"].insert(0,{"question":f"Quelle décision peut-on étudier à partir de {nom_mesure} si je précise son unité et le contexte ?",
                                     "context":"Mesure détectée; comparaison fiable non disponible."})
            r["questions"] = r["questions"][:4]
    if donnees.derivees:
        r["method"] += " Mesure dérivée : montant_total = quantite × prix_unitaire sur lignes valides."
    r["limits"].append("La source ne garantit pas la représentativité de l'échantillon ni l'absence de biais.")
    from .rapport import construire
    r["brief"] = construire(df, donnees, r, colonnes_date)
    return r
