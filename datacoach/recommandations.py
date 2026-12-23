"""Classement explicable d’actions à partir des résultats du rapport."""
import re
import math

from .requete import norm
from .resultats import fr


def _mots(texte):
    mots = set(re.findall(r"\b\w{4,}\b", norm(texte or "")))
    return mots - {"avec", "dans", "pour", "plus", "avant", "surveiller", "quelles", "priorite"}


def construire_recommandations(rapport, objectif="", limite=5):
    """Classe les vérifications proposées. Les priorités restent à valider métier."""
    if type(limite) is not int or not 1 <= limite <= 10:
        raise ValueError("La limite doit être comprise entre 1 et 10.")
    if not isinstance(objectif, str) or len(objectif) > 1000:
        raise ValueError("Objectif invalide.")
    diagnostic = rapport.get("diagnostic", {})
    candidats = []

    def ajouter(identifiant, titre, action, preuve, limite_preuve, niveau):
        if not titre or not action:
            return
        candidats.append({"id":identifiant, "titre":titre, "action":action,
                          "preuve":preuve, "limite":limite_preuve, "niveau":niveau})

    suspects = diagnostic.get("suspects", 0)
    if suspects and rapport.get("scenario", "current") == "current":
        ajouter("doublons", "Confirmer les répétitions possibles",
                "Recouper les références et justificatifs avant tout retrait.",
                f"{suspects} répétition(s) suspecte(s) dans le diagnostic.",
                "Des lignes semblables peuvent décrire des opérations distinctes.", 0)
    for i, c in enumerate(diagnostic.get("coverage", [])):
        total, disponible = c.get("total", 0), c.get("available", 0)
        if total and 0 <= disponible < total:
            ajouter(f"couverture-{i}", f"Compléter la couverture de {c['column']}",
                    "Vérifier les valeurs absentes auprès de la source avant de généraliser.",
                    f"{disponible} valeurs exploitables sur {total}.",
                    "Les valeurs absentes peuvent concerner des groupes particuliers.", 0)

    for i, controle in enumerate(diagnostic.get("bias_checks", [])):
        ajouter(f"biais-{i}", controle.get("titre"),
                "Comparer la collecte par groupe et rechercher les causes des absences auprès de la source.",
                controle.get("detail"), "Un écart de couverture ne démontre pas sa cause.", 0)

    for i, preuve in enumerate(rapport.get("evidence", [])):
        p = preuve.get("result", {})
        if preuve.get("id") == "comparaison_mensuelle":
            t, mois = p.get("total", {}), p.get("months", [])
            if len(mois) == 2 and t.get("delta") not in (None, 0):
                unite = p.get("unit") or "unités source"
                ajouter(f"periode-{i}", "Vérifier la variation entre périodes",
                        "Comparer la couverture des périodes et examiner les contributions par groupe avant de modifier les prévisions.",
                        f"Écart de {fr(t['delta'])} {unite} entre {mois[0]} et {mois[1]}, sur {t.get('before_used', 0)} et {t.get('after_used', 0)} mesures.",
                        "Les mois peuvent être incomplets ou saisonniers. L’écart ne démontre aucune cause.", 2)
        if preuve.get("id") == "contribution":
            lignes = p.get("rows", [])
            if lignes and p.get("categories", 0) > 1:
                premier = lignes[0]
                ajouter(f"contribution-{i}", "Examiner la concentration des contributions",
                        "Vérifier la stabilité des contributions par groupe sur plusieurs périodes comparables.",
                        f"Le premier groupe représente {fr(premier['share'])} % du total connu parmi {p['categories']} groupes.",
                        "La part décrit les montants disponibles. Elle ne mesure pas à elle seule le risque métier.", 2)

    for i, a in enumerate(rapport.get("actions", [])):
        if rapport.get("scenario") == "without" and re.search(r"\b(?:doublons?|repetitions?)\b", norm(a.get("title", ""))):
            continue
        niveau = 1 if norm(a.get("priority", "")) == "prioritaire" else 2
        termes_action = {m.rstrip("s") for m in _mots(a.get("title", ""))}
        constats = []
        for constat in rapport.get("findings", []):
            communs = termes_action & {m.rstrip("s") for m in _mots(constat.get("title", ""))}
            if communs and constat.get("detail"):
                constats.append((len(communs), constat["detail"]))
        preuve = ("Constat du rapport à rapprocher · " + max(constats, key=lambda x: x[0])[1]
                  if constats else "Action proposée par le rapport pour le scénario actif.")
        ajouter(f"action-{i}", a.get("title"), a.get("detail"),
                preuve,
                "La pertinence de cette action dépend du contexte métier.", niveau)
    for i, k in enumerate(rapport.get("decision_metrics", [])):
        if k.get("value") is None or not k.get("action"):
            continue
        unite = k.get("unit", "")
        preuve = f"{k.get('display_label') or k['label']} · {fr(k['value'])} {unite}".strip()
        preuve += ". " + (k.get("display_detail") or k.get("detail", ""))
        ajouter(f"indicateur-{i}", k.get("display_label") or k["label"], k["action"], preuve,
                "Indicateur descriptif à interpréter selon sa couverture et le contexte.", 2)

    termes = _mots(objectif or rapport.get("objective", ""))
    def pertinence(c):
        return len(termes & _mots(c["titre"] + " " + c["action"] + " " + c["preuve"]))

    candidats.sort(key=lambda c: (c["niveau"], -pertinence(c)))
    vus, retenus = set(), []
    for c in candidats:
        cle = norm(c["titre"])
        if cle in vus:
            continue
        vus.add(cle)
        c["priorite"] = ("Fiabilité des données", "Prioritaire selon le rapport", "À examiner")[c.pop("niveau")]
        retenus.append(c)
        if len(retenus) == limite:
            break
    for position, c in enumerate(retenus, 1):
        c["rang"] = position
        c["pertinence_objectif"] = pertinence(c)
    indicateurs = [{"id":f"indicateur-{i}", "libelle":k.get("display_label") or k.get("label"),
                    "valeur":k.get("value"), "unite":k.get("unit", "")}
                   for i, k in enumerate(rapport.get("decision_metrics", [])) if k.get("value") is not None]
    return {"scenario":rapport.get("scenario", "current"), "recommandations":retenus,
            "indicateurs":indicateurs[:20],
            "methode":"Fiabilité des données, priorité déclarée par le rapport, puis nombre de termes communs avec l’objectif à priorité égale.",
            "limite":"Classement indicatif. Confirmer les seuils et les actions avec le responsable métier."}


def planifier_action(recommandation, responsable="", echeance=""):
    """Prépare un plan à valider, sans affecter de tâche ni modifier la source."""
    for valeur in (responsable, echeance):
        if not isinstance(valeur, str) or len(valeur) > 120:
            raise ValueError("Responsable ou échéance invalide.")
    ident = recommandation["id"]
    if ident == "doublons":
        verification = "Comparer les références et justificatifs des répétitions suspectes."
        validation = "Faire confirmer les opérations réellement répétées avant tout retrait."
    elif ident.startswith(("couverture-", "biais-")):
        verification = "Identifier les champs et groupes concernés par les absences auprès de la source."
        validation = "Documenter les absences restantes et vérifier leur effet sur la comparaison."
    elif ident.startswith("periode-"):
        verification = "Vérifier les dates, effectifs et unités des périodes comparées."
        validation = "Confirmer la comparabilité des périodes avant d’interpréter l’écart."
    elif ident.startswith("contribution-"):
        verification = "Comparer les contributions par groupe sur des périodes comparables."
        validation = "Confirmer la stabilité des parts et leur importance métier."
    else:
        verification = "Vérifier la source et confirmer le périmètre de l’observation."
        validation = "Confirmer le résultat et les seuils métier avec le responsable avant décision."
    return {"id":ident, "titre":recommandation["titre"],
            "statut":"À valider", "responsable":responsable or "À désigner",
            "echeance":echeance or "À définir", "priorite":recommandation["priorite"],
            "preuve":recommandation["preuve"], "limite":recommandation["limite"],
            "etapes":[verification,
                      recommandation["action"],
                      "Consigner la vérification et décider de la suite avec le responsable métier."],
            "validation":validation}


def comparer_classements(courant, sans):
    """Compare les titres des actions entre deux scénarios indépendamment de leurs identifiants."""
    def indexer(resultat):
        return {norm(r["titre"]):r for r in resultat["recommandations"]}
    a, b = indexer(courant), indexer(sans)
    lignes = []
    for cle in dict.fromkeys([*a, *b]):
        avant, apres = a.get(cle), b.get(cle)
        lignes.append({"titre":(avant or apres)["titre"],
                       "rang_courant":avant["rang"] if avant else None,
                       "rang_sans_repetitions":apres["rang"] if apres else None})
    return {"comparaison":lignes,
            "limite":"Les actions sont rapprochées par titre. Une absence peut provenir de la limite d’affichage. Le retrait reste hypothétique."}


def evaluer_cible(indicateur, cible, sens):
    """Compare un indicateur observé à une cible fournie dans la même unité."""
    if sens not in {"minimum", "maximum"} or type(cible) not in (int, float) or not math.isfinite(cible):
        raise ValueError("Cible finie et sens minimum ou maximum requis.")
    valeur = indicateur.get("value")
    if valeur is None or not math.isfinite(float(valeur)):
        raise ValueError("Indicateur non calculable.")
    atteint = valeur >= cible if sens == "minimum" else valeur <= cible
    return {"indicateur":indicateur.get("display_label") or indicateur.get("label"),
            "observe":valeur, "cible":cible, "sens":sens, "unite":indicateur.get("unit", ""),
            "ecart_signe":valeur-cible, "atteinte":atteint,
            "limite":"Cible fournie par l’utilisateur, dans l’unité de l’indicateur. Aucun effet futur n’est estimé."}


def formater_recommandations(resultat):
    lignes = ["**Recommandations à examiner**"]
    for i, r in enumerate(resultat["recommandations"], 1):
        lignes.append(f"**{i}. {r['titre']}** · {r['priorite']} · {r['id']}\n"
                      f"{r['action']}\nJustification · {r['preuve']}\nLimite · {r['limite']}")
    if len(lignes) == 1:
        lignes.append("Aucune action étayée disponible. Précisez l’objectif et les mesures utiles.")
    lignes.append(resultat["limite"])
    return "\n\n".join(lignes)


def demande_recommandations(question):
    q = norm(question)
    return q == "recommandations" or bool(re.fullmatch(r"(?:et )?(?:donne(?: moi)?|propose(?: moi)?|fais|liste|affiche|quelles sont) "
                             r"(?:les |mes |des |des principales |les principales )?recommandations"
                             r"(?: (?:prioritaires|d action|pour ce fichier))?", q))


def identifiant_demande(question):
    correspondance = re.fullmatch(r"(?:explique|detaille)(?: moi)? (?:la )?recommandation ([a-z]+)(?: (\d+))?", norm(question))
    return "-".join(x for x in correspondance.groups() if x) if correspondance else None


def plan_demande(question):
    correspondance = re.fullmatch(r"(?:prepare|propose|fais)(?: moi)? (?:un )?plan (?:d action )?(?:pour la |de la |la )?recommandation ([a-z]+)(?: (\d+))?", norm(question))
    return "-".join(x for x in correspondance.groups() if x) if correspondance else None


def comparaison_demandee(question):
    return bool(re.fullmatch(r"compare(?: moi)? (?:les )?recommandations (?:avec et sans|sans et avec) (?:les )?(?:doublons|repetitions)(?: suspectes?)?", norm(question)))
