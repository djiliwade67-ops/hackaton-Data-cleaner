"""Mémoire des calculs et résolution des références dans un fil de discussion."""
from copy import deepcopy
from contextvars import ContextVar
from dataclasses import dataclass, field
import re
from threading import RLock

from .requete import norm, requete
from .resultats import fr, nom

style_reponse = ContextVar("style_reponse", default="standard")


@dataclass
class Memoire:
    courant: dict | None = None
    precedents: list = field(default_factory=list)
    messages: list = field(default_factory=list)
    style: str = "standard"
    verrou: RLock = field(default_factory=RLock)

    def enregistrer(self, question, reponse, donnees, scenario, retour=False):
        plan = reponse.get("analysis")
        valide = None
        if isinstance(plan, dict) and not plan.get("pending_axis") and not reponse.get("clarification"):
            try:
                bilan = requete(donnees, plan, scenario)
                if "error" not in bilan and bilan.get("observations_used", 0):
                    valide = deepcopy(plan)
            except (ValueError, TypeError, KeyError):
                pass
        if valide and valide != self.courant:
            if self.courant and not retour:
                self.precedents.append(deepcopy(self.courant))
                self.precedents = self.precedents[-20:]
            self.courant = valide
        message = {"role":"user", "content":question[:4000]}
        if valide:
            message["analysis"] = valide
        self.messages.extend([message, {"role":"assistant", "content":str(reponse.get("answer", ""))[:4000]}])
        self.messages = self.messages[-20:]


def _executer(donnees, scenario, plan, question):
    from .groupements import afficher
    groupes = plan.get("groups", [])
    if len(groupes) == 1 and plan.get("operation") in {"sum", "mean", "median", "min", "max", "count"}:
        visuel = plan.get("visual", "table")
        resultat = afficher(donnees, scenario, plan, nom(groupes[0]), question,
                           visuel in {"chart", "donut"}, visuel == "donut", plan.get("percent", False), {})
    else:
        bilan = requete(donnees, plan, scenario)
        if "error" in bilan:
            return {"answer":bilan["error"], "mode":"local", "tools":[]}
        lignes = []
        for ligne in bilan["rows"][:50]:
            libelle = " · ".join(str(v) for v in ligne["group"].values())
            lignes.append(f"{libelle + ' · ' if libelle else ''}{fr(ligne['value'])} {bilan['unit']}".rstrip())
        resultat = {"answer":"\n".join(lignes), "mode":"local", "tools":["interroger_donnees"], "analysis":plan}
    resultat["resolved_question"] = question
    return resultat


def interpreter(question, memoire, donnees, scenario):
    """Résout les références explicites. Renvoie aussi si le plan a été restauré."""
    q = norm(question)
    styles = {"reponds brievement":"concis", "sois plus concis":"concis", "reponses courtes":"concis",
              "detaille davantage":"detaille", "reponds en detail":"detaille", "reponses detaillees":"detaille",
              "reponses normales":"standard"}
    if q in styles:
        memoire.style = styles[q]
        return {"answer":"Préférence de réponse enregistrée pour ce fil.", "mode":"local", "tools":[]}, False
    plan = deepcopy(memoire.courant)
    if re.fullmatch(r"(?:reviens|retourne|retour)(?: au| a la| a l)? (?:calcul|analyse|resultat) precedent(?:e)?", q):
        if not memoire.precedents:
            return {"answer":"Aucun calcul précédent à restaurer dans ce fil.", "mode":"local", "tools":[]}, False
        ancien = memoire.precedents[-1]
        resultat = _executer(donnees, scenario, ancien, question)
        memoire.precedents.pop()
        return resultat, True
    if re.fullmatch(r"(?:annule|retire|enleve)(?: le| les| tous les)? (?:dernier )?filtres?", q):
        if not plan or not plan.get("filters"):
            return {"answer":"Aucun filtre actif à retirer.", "mode":"local", "tools":[]}, False
        plan["filters"] = [] if "tous" in q else plan["filters"][:-1]
        return _executer(donnees, scenario, plan, question), False

    if re.fullmatch(r"(?:et )?(?:compare(?: avec| au| a)? (?:le )?mois precedent|(?:explique|pourquoi) (?:la baisse|la hausse|ca baisse|ca monte|cet ecart|cette variation))", q):
        if not plan or not plan.get("measure"):
            return {"answer":"Quel indicateur souhaitez-vous comparer dans le temps ?", "mode":"local", "tools":[]}, False
        return comparer_periodes(donnees, scenario, plan, question), False

    explicite = re.fullmatch(r"(?:et )?(?:pour|dans) (.+)", q)
    if explicite and plan and len(plan.get("groups", [])) == 1:
        from .requete import dimensions, table, valeur_sure
        axe = plan["groups"][0]
        if axe in dimensions(donnees):
            valeurs = [str(v) for v in table(donnees, scenario)[axe].dropna().unique()
                       if valeur_sure(v) and norm(v) == explicite[1]]
            if len(valeurs) == 1:
                filtres = [f for f in plan.get("filters", []) if f.get("column") != axe]
                plan["filters"] = filtres + [{"column":axe, "operator":"eq", "value":valeurs[0]}]
                return _executer(donnees, scenario, plan, question), False

    reference = re.fullmatch(r"(?:et )?(?:(?:pour|dans|avec) )?(celui la|celle la|les autres|les autres groupes|lui|elle|les autres alors)", q)
    pourquoi = bool(re.fullmatch(r"(?:et )?pourquoi(?: celui la| celle la| lui| elle| ce groupe| ce resultat| ca| cette difference)?", q))
    if reference or pourquoi:
        if not plan:
            return {"answer":"Quel calcul souhaitez-vous reprendre ? Aucun calcul actif n’est mémorisé.", "mode":"local", "tools":[]}, False
        try:
            bilan = requete(donnees, plan, scenario)
        except (ValueError, TypeError, KeyError):
            return {"answer":"Le dernier calcul n’est plus disponible dans ce scénario.", "mode":"local", "tools":[]}, False
        lignes = bilan.get("rows", [])
        axes = plan.get("groups", [])
        if len(axes) != 1 or not lignes or not lignes[0].get("group") or bilan.get("first_value_ties", 0) > 1:
            choix = [str(l["group"].get(axes[0])) for l in lignes[:5]] if len(axes) == 1 else []
            precision = " Groupes affichés · " + ", ".join(choix) + "." if choix else ""
            return {"answer":"Plusieurs résultats peuvent correspondre. Précisez le groupe ou le calcul visé." + precision,
                    "mode":"local", "tools":[]}, False
        axe, ligne = axes[0], lignes[0]
        if axe in donnees.dates:
            return {"answer":"Précisez la période à reprendre dans le calcul précédent.", "mode":"local", "tools":[]}, False
        valeur = ligne["group"].get(axe)
        if valeur is None:
            return None
        if pourquoi:
            unite = bilan.get("unit") or "unité source"
            return {"answer":f"« {valeur} » a obtenu {fr(ligne['value'])} {unite} sur {ligne['used']} relevés dans le classement précédent. "
                              "Ce classement décrit les valeurs observées. Il ne permet pas d’établir une cause.",
                    "mode":"local", "tools":["interroger_donnees"], "analysis":plan}, False
        exclure = reference[1].startswith("les autres")
        filtres = plan.get("filters", [])
        filtres = [f for f in filtres if f.get("column") != axe]
        filtres.append({"column":axe, "operator":"ne" if exclure else "eq", "value":str(valeur)})
        plan["filters"] = filtres
        resultat = _executer(donnees, scenario, plan, question)
        if not exclure:
            resultat["answer"] = f"J’ai repris le premier du classement, « {valeur} ».\n\n" + resultat["answer"]
        return resultat, False
    return None, False


def comparer_periodes(donnees, scenario, plan, question=""):
    """Compare les deux derniers mois observés sur le périmètre actif."""
    from .requete import table, filtrer, personnel
    from .additivite import additive
    from .requete import dimensions
    from .visualisation import etiquette_sure
    mesure = plan["measure"]
    dates = [c for c in plan.get("groups", []) if c in donnees.dates]
    dates = dates or [c for c in donnees.dates if not personnel(c)]
    if len(dates) != 1:
        return {"answer":"Précisez la colonne de date à utiliser pour comparer les mois.", "mode":"local", "tools":[]}
    date = dates[0]
    try:
        controle = requete(donnees, {**plan, "groups":[], "operation":"median"}, scenario)
        if "error" in controle:
            return {"answer":controle["error"], "mode":"local", "tools":[]}
        df = filtrer(donnees, table(donnees, scenario), plan.get("filters", [])).dropna(subset=[date, mesure])
        mois = df[date].dt.to_period("M")
        presents = sorted(mois.unique())
        if len(presents) < 2 or presents[-2] != presents[-1] - 1:
            return {"answer":"Les deux derniers mois consécutifs ne sont pas renseignés sur ce périmètre.", "mode":"local", "tools":[]}
        avant, apres = presents[-2:]
        op = "sum" if additive(mesure) else "median"
        series = [df.loc[mois.eq(p), mesure] for p in (avant, apres)]
        a, b = [float(getattr(s, op)()) for s in series]
        unite = donnees.unites.get(mesure) or "unités source"
        texte = (f"**{nom(mesure)}** · {avant} : {fr(a)}, {apres} : {fr(b)} {unite}. "
                 f"Écart observé de {fr(b-a)} {unite}, sur {len(series[0])} et {len(series[1])} relevés. "
                 f"Calcul par {'somme' if op == 'sum' else 'médiane'} sur les valeurs connues.")
        if "baisse" in norm(question) and b >= a:
            texte += " La baisse évoquée ne se confirme pas sur ces deux mois."
        if "hausse" in norm(question) and b <= a:
            texte += " La hausse évoquée ne se confirme pas sur ces deux mois."
        if op == "sum" and b != a:
            axes = [c for c in plan.get("groups", []) if c in dimensions(donnees)]
            if not axes:
                axes = [c for c in dimensions(donnees) if 2 <= df[c].nunique() <= 20][:1]
            if len(axes) == 1 and df[axes[0]].notna().all():
                axe = axes[0]
                parts = [df.loc[mois.eq(p)].groupby(axe)[mesure].sum() for p in (avant, apres)]
                ecarts = (parts[1] - parts[0]).dropna()
                ecarts = ecarts.reindex(ecarts.abs().sort_values(ascending=False).index).head(3)
                contributions = [f"{etiquette_sure(v)} ({fr(float(delta))} {unite})"
                                 for v, delta in ecarts.items() if etiquette_sure(v) != "Autres (masqué)"]
                if contributions:
                    texte += f" Principales contributions comparables par {nom(axe)} · " + ", ".join(contributions) + "."
                    texte += " Seuls les groupes présents dans les deux mois sont comparés."
        texte += " Vérifiez la couverture des mois avant toute conclusion causale."
        return {"answer":texte, "mode":"local", "tools":["comparer_periodes"], "analysis":plan,
                "trace":{"operation":op, "mesure":mesure, "groupes":plan.get("groups", []),
                         "filtres":plan.get("filters", []), "scenario":scenario,
                         "periodes":[str(avant), str(apres)], "unite":unite,
                         "lignes_source":len(donnees.propre), "lignes_utilisees":sum(map(len, series))}}
    except (ValueError, TypeError, KeyError):
        return {"answer":"La comparaison temporelle n’est pas disponible pour ce calcul.", "mode":"local", "tools":[]}


def tracer(donnees, scenario, plan):
    """Décrit le périmètre et les exclusions du calcul exécuté."""
    try:
        bilan = requete(donnees, plan, scenario)
        if "error" in bilan:
            return None
        return {"operation":plan.get("operation"), "mesure":plan.get("measure"),
                "groupes":plan.get("groups", []), "filtres":plan.get("filters", []),
                "granularite":bilan.get("date_grain"), "scenario":scenario,
                "unite":bilan.get("unit"), "lignes_source":bilan.get("source_rows"),
                "lignes_filtrees":bilan.get("matched"), "lignes_utilisees":bilan.get("observations_used"),
                "lignes_exclues":bilan.get("excluded")}
    except (ValueError, TypeError, KeyError):
        return None


def adapter_presentation(resultat, style):
    """Conserve le texte complet accessible lorsque la présentation est condensée."""
    texte = resultat.get("answer", "")
    if style != "concis" or len(texte) <= 700 or resultat.get("social"):
        return resultat
    paragraphes = texte.split("\n\n")
    if len(paragraphes) < 3:
        return resultat
    resultat["detail_complet"] = texte
    resultat["answer"] = "\n\n".join(paragraphes[:2])
    return resultat
