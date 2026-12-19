"""Orchestrateur de conversation DataCoach (mode IA par outils, graphiques dans le chat, FR/EN et repli local)."""
import json
import os
import re
import httpx
import pandas as pd
from dotenv import load_dotenv
from datacoach.additivite import additive
from datacoach.chat_calcul import calculer
from datacoach.kpi_decision import evaluer
from datacoach.outils import schema_outils
from datacoach.registre import OUTILS, executer
from datacoach.reponse_locale import preuves
from datacoach.requete import dimensions, mesures, norm
from datacoach.resultats import fr, nom as libelle_col, phrase
from datacoach.selection_kpi import demande_locale
from datacoach.visualisation import etiquette_sure, graphique, repartition, temporel

if os.getenv("PYTHON_DOTENV_DISABLED") != "1":
    load_dotenv()

FOURNISSEUR = os.getenv("FOURNISSEUR", "groq").strip().lower()
MODELE = os.getenv(
    "MODELE",
    "qwen2.5:3b" if FOURNISSEUR == "ollama" else "openai/gpt-oss-20b",
).strip()

INSTRUCTIONS = """Tu es DataCoach, assistant d'analyse de données en Decision Intelligence.
Réponds dans la langue demandée (français ou anglais), de manière claire, structurée et concise.
Tu n'inventes jamais de chiffres et tu ne fais jamais de calcul mental : tu dois utiliser les outils Python fournis pour toute question chiffrée, analytique ou demande de graphique.
Outils disponibles : interroger_donnees, rechercher_categorie, evaluer_kpi (concentration HHI/CR4/Pareto, dispersion IQR/boxplot, disparité, évolution, corrélation de Spearman, V de Cramér/heatmap, ratio pondéré, objectif, statut, qualité), contribution, ratio_pondere, comparer_mois, sensibilite, associer_mesures, controle_qualite.
Quand l'utilisateur demande un graphique (chart/graph/plot/graphe/courbe/camembert/barres/boxplot/heatmap/scatter), appelle evaluer_kpi pour générer les graphiques et explique clairement ce qu'ils montrent (tendances, écarts, limites).
N'expose jamais de données personnelles ni de lignes brutes. Mentionne brièvement les limites, exclusions et unités quand elles comptent. Ne conclus jamais à une causalité."""

MAX_ETAPES = 5

_MOTS_GRAPHE = (
    "graph", "graphe", "graphique", "chart", "plot", "courbe", "line chart",
    "camembert", "pie", "donut", "anneau", "barres", "bar chart", "histogramme",
    "diagramme", "pareto", "boxplot", "boite a moustaches", "nuage", "scatter",
    "heatmap", "carte de chaleur", "trace", "tracer", "dessine", "dessiner",
    "visualise", "visualiser", "visualisation", "visualize", "show me a chart",
    "create a chart", "make a chart", "make a graph", "draw",
)

_MOTS_EN = {
    "show", "plot", "chart", "graph", "create", "make", "draw", "please",
    "what", "which", "how", "many", "average", "mean", "median", "sum",
    "total", "compare", "trend", "distribution", "correlation", "highest",
    "lowest", "cheapest", "most", "least", "rows", "lines", "explain",
    "analyze", "give", "between", "over", "time", "by", "for", "the",
    "hello", "hi", "thanks", "thank", "help", "summary", "insights",
    "risks", "actions", "quality", "missing", "duplicates", "visualize",
}

_MOTS_FR = {
    "montre", "trace", "dessine", "graphique", "graphe", "courbe", "camembert",
    "quel", "quelle", "quels", "quelles", "combien", "moyenne", "mediane",
    "somme", "compare", "comparer", "evolution", "repartition", "concentration",
    "disparite", "plus", "moins", "cher", "chere", "lignes", "explique",
    "analyse", "donne", "entre", "par", "pour", "les", "des", "dans",
    "bonjour", "salut", "bonsoir", "merci", "resume", "risques", "qualite",
    "manquant", "doublons", "et", "bilan", "fais", "calcule", "affiche",
}


def pret() -> bool:
    """Indique si un fournisseur LLM est configuré et prêt à être appelé."""
    if FOURNISSEUR == "ollama":
        return True
    if FOURNISSEUR == "groq":
        return bool(os.getenv("GROQ_API_KEY", "").strip())
    return False


def _detecter_langue(message: str, lang: str | None = None) -> str:
    """Détermine la langue de réponse ('fr' ou 'en') à partir du paramètre ou du message."""
    if lang in ("fr", "en"):
        return lang
    q_raw = str(message or "")
    if re.search(r"[àâäéèêëîïôöùûüçœæ]", q_raw.lower()):
        return "fr"
    mots = set(norm(q_raw).split())
    score_en = len(mots & _MOTS_EN)
    score_fr = len(mots & _MOTS_FR)
    if score_en > score_fr and score_en >= 1:
        return "en"
    return "fr"


def _fmt(valeur, lang: str) -> str:
    if valeur is None or (isinstance(valeur, float) and pd.isna(valeur)):
        return "N/A" if lang == "en" else "non calculable"
    if lang == "en":
        return f"{valeur:,.2f}".rstrip("0").rstrip(".")
    return fr(valeur)


def _resoudre_suivi(message: str, historique: list | None) -> str:
    """Résout un suivi simple (« Et pour <valeur> ? », « Et le maximum ? », « And for X? »)."""
    if not historique:
        return message
    derniere_question = next(
        (
            str(item.get("content", "")).strip()
            for item in reversed(historique)
            if isinstance(item, dict) and item.get("role") == "user" and str(item.get("content", "")).strip()
        ),
        "",
    )
    if not derniere_question:
        return message
    m_filtre = re.fullmatch(r"\s*(?:et|and)\s+(?:pour|dans|sur|for|in|on)\s+(.+?)\s*\??\s*", message, flags=re.I)
    if m_filtre:
        nouvelle_valeur = m_filtre.group(1).strip()
        remplacement = re.sub(
            r"(\b(?:pour|dans|sur|for|in|on)\s+)[^?.,;]+",
            lambda match: match.group(1) + nouvelle_valeur,
            derniere_question,
            count=1,
            flags=re.I,
        )
        return remplacement if remplacement != derniere_question else message
    m_op = re.fullmatch(
        r"\s*(?:et|and)\s+(?:le|la|l'|l’|the)?\s*(moyenne|mediane|médiane|minimum|min|maximum|max|somme|total|average|mean|median|sum)\s*\??\s*",
        message,
        flags=re.I,
    )
    if m_op:
        nouvelle_op = m_op.group(1).strip().lower()
        remplacement = re.sub(
            r"\b(moyenne|mediane|médiane|minimum|min|maximum|max|somme|total|average|mean|median|sum)\b",
            nouvelle_op,
            derniere_question,
            count=1,
            flags=re.I,
        )
        return remplacement if remplacement != derniere_question else message
    return message


def _demande_graphique(message: str) -> bool:
    q = norm(message)
    return any(re.search(r"(?<!\w)" + re.escape(mot) + r"(?!\w)", q) for mot in _MOTS_GRAPHE)


def _type_graphique_souhaite(q: str) -> str | None:
    if any(k in q for k in ("camembert", "pie", "donut", "anneau")):
        return "donut"
    if any(k in q for k in ("pareto", "80")):
        return "pareto"
    if any(k in q for k in ("boxplot", "boite", "quartile", "dispersion", "interquartile")):
        return "box"
    if any(k in q for k in ("scatter", "nuage", "correlation", "corrélation")):
        return "scatter"
    if any(k in q for k in ("heatmap", "chaleur", "cramer", "croise")):
        return "heatmap"
    if any(k in q for k in ("courbe", "line", "evolution", "tendance", "trend", "temps", "time", "mois", "month", "annee", "year")):
        return "line"
    if any(k in q for k in ("barre", "bar", "histogramme", "classement", "ranking", "top")):
        return "bar"
    return None


def _expliquer_chart(chart: dict, lang: str) -> str:
    """Rédige une explication claire et factuelle d'un graphique généré."""
    titre = chart.get("title", "Graphique" if lang == "fr" else "Chart")
    unite = chart.get("unit", "")
    if unite == "unité source":
        unite = ""
    u_sfx = f" {unite}" if unite else ""
    ctype = chart.get("type", "bar")
    values = [v for v in (chart.get("values") or []) if isinstance(v.get("value"), (int, float))]

    if ctype == "box" and chart.get("boxes"):
        boxes = sorted(chart["boxes"], key=lambda b: b.get("median", 0), reverse=True)
        top, low = boxes[0], boxes[-1]
        if lang == "en":
            return (
                f"**{titre}** — Comparing **{len(boxes)}** groups using box plots (quartiles and median). "
                f"Highest median: **{top['label']}** ({_fmt(top['median'], lang)}{u_sfx}); "
                f"lowest median: **{low['label']}** ({_fmt(low['median'], lang)}{u_sfx})."
            )
        return (
            f"**{titre}** — Comparaison de **{len(boxes)}** groupes par boîtes à moustaches (quartiles et médiane). "
            f"Médiane la plus élevée : **{top['label']}** ({_fmt(top['median'], lang)}{u_sfx}) ; "
            f"plus faible : **{low['label']}** ({_fmt(low['median'], lang)}{u_sfx})."
        )

    if ctype == "scatter" and chart.get("points"):
        pts = chart["points"]
        if lang == "en":
            return (
                f"**{titre}** — Aggregated scatter plot across **{len(pts)}** point clusters "
                f"comparing `{chart.get('x_label', 'X')}` vs `{chart.get('y_label', 'Y')}`. "
                "Larger circles represent more observations; correlation does not imply causation."
            )
        return (
            f"**{titre}** — Nuage agrégé de **{len(pts)}** regroupements "
            f"croisant `{chart.get('x_label', 'X')}` et `{chart.get('y_label', 'Y')}`. "
            "Les cercles les plus larges regroupent davantage de relevés ; une corrélation ne prouve pas la causalité."
        )

    if ctype == "heatmap" and chart.get("rows"):
        if lang == "en":
            return (
                f"**{titre}** — Cross-tabulated heatmap showing **{len(chart['rows'])}** rows "
                f"× **{len(chart.get('columns', []))}** columns. Darker cells represent higher shares within each row."
            )
        return (
            f"**{titre}** — Carte de chaleur croisant **{len(chart['rows'])}** lignes "
            f"× **{len(chart.get('columns', []))}** colonnes. Les cases plus foncées indiquent une part plus élevée dans chaque ligne."
        )

    if not values:
        return f"**{titre}** — " + (chart.get("note") or ("Chart generated from available data." if lang == "en" else "Graphique généré à partir des données disponibles."))

    if ctype == "line":
        premier, dernier = values[0], values[-1]
        haut = max(values, key=lambda v: v["value"])
        bas = min(values, key=lambda v: v["value"])
        delta = dernier["value"] - premier["value"]
        signe = "+" if delta > 0 else ""
        if lang == "en":
            return (
                f"**{titre}** — Across **{len(values)}** observed periods, the series moves from "
                f"**{_fmt(premier['value'], lang)}{u_sfx}** ({premier['label']}) to "
                f"**{_fmt(dernier['value'], lang)}{u_sfx}** ({dernier['label']}), "
                f"a change of **{signe}{_fmt(delta, lang)}{u_sfx}**. "
                f"Peak: **{haut['label']}** ({_fmt(haut['value'], lang)}{u_sfx}); "
                f"low: **{bas['label']}** ({_fmt(bas['value'], lang)}{u_sfx})."
            )
        return (
            f"**{titre}** — Sur **{len(values)}** périodes observées, la série passe de "
            f"**{_fmt(premier['value'], lang)}{u_sfx}** ({premier['label']}) à "
            f"**{_fmt(dernier['value'], lang)}{u_sfx}** ({dernier['label']}), "
            f"soit une variation de **{signe}{_fmt(delta, lang)}{u_sfx}**. "
            f"Pic : **{haut['label']}** ({_fmt(haut['value'], lang)}{u_sfx}) ; "
            f"creux : **{bas['label']}** ({_fmt(bas['value'], lang)}{u_sfx})."
        )

    tries = sorted(values, key=lambda v: v["value"], reverse=True)
    top = tries[0]
    total = sum(v["value"] for v in values if v["value"] >= 0)
    if ctype in ("donut", "pareto") and total > 0:
        part_top = (top["value"] / total * 100) if ctype == "donut" else top["value"]
        if lang == "en":
            return (
                f"**{titre}** — Distribution across **{len(values)}** groups. "
                f"Leading group: **{top['label']}** (**{_fmt(part_top, lang)} %**)"
                + (f" out of {_fmt(total, lang)}{u_sfx}." if ctype == "donut" else ".")
            )
        return (
            f"**{titre}** — Répartition sur **{len(values)}** groupes. "
            f"Groupe en tête : **{top['label']}** (**{_fmt(part_top, lang)} %**)"
            + (f" sur un total de {_fmt(total, lang)}{u_sfx}." if ctype == "donut" else ".")
        )

    bas = tries[-1]
    if lang == "en":
        return (
            f"**{titre}** — Comparing **{len(values)}** categories. "
            f"Highest: **{top['label']}** (**{_fmt(top['value'], lang)}{u_sfx}**); "
            f"lowest: **{bas['label']}** ({_fmt(bas['value'], lang)}{u_sfx})."
        )
    return (
        f"**{titre}** — Comparaison de **{len(values)}** catégories. "
        f"En tête : **{top['label']}** (**{_fmt(top['value'], lang)}{u_sfx}**) ; "
        f"en bas : **{bas['label']}** ({_fmt(bas['value'], lang)}{u_sfx})."
    )


def _chercher_colonne(q: str, colonnes: list[str], synonymes: dict[str, tuple[str, ...]] | None = None) -> str | None:
    """Trouve la colonne la plus explicitement citée dans la question."""
    q_mots = set(q.split())
    meilleur, score_max = None, 0
    for col in colonnes:
        nc = norm(col)
        score = 0
        if nc and re.search(r"(?<!\w)" + re.escape(nc) + r"(?!\w)", q):
            score = 100 + len(nc)
        else:
            tokens = {t for t in nc.split("_") if len(t) > 2}
            communs = tokens & q_mots
            score = sum(len(t) for t in communs)
            if not score and synonymes:
                for cle, alias in synonymes.items():
                    if cle in nc and (q_mots & set(alias)):
                        score = 40
                        break
        if score > score_max:
            meilleur, score_max = col, score
    return meilleur


_SYN_MESURES = {
    "montant": ("sales", "ventes", "revenue", "chiffre", "amount", "ca"),
    "price": ("prix", "price", "cost", "cout"),
    "prix": ("prix", "price", "cost", "cout"),
    "quantite": ("quantite", "quantity", "volume", "units", "unites"),
    "quantity": ("quantite", "quantity", "volume", "units", "unites"),
    "score": ("score", "note", "grade"),
    "temperature": ("temperature", "temp"),
    "duree": ("duree", "duration", "temps", "time", "retard", "delay"),
    "stock": ("stock", "inventory", "inventaire"),
    "production": ("production", "output", "yield", "rendement"),
    "consommation": ("consommation", "consumption", "energie", "energy", "kwh"),
}

_SYN_GROUPES = {
    "produit": ("product", "produit", "produits", "commodity", "article", "articles"),
    "product": ("product", "produit", "produits", "commodity", "article"),
    "commodity": ("produit", "produits", "product", "commodity", "denree"),
    "categorie": ("category", "categorie", "categories", "type"),
    "category": ("category", "categorie", "categories", "type"),
    "ville": ("city", "ville", "villes", "market", "marche"),
    "market": ("market", "marche", "marches", "ville", "city"),
    "region": ("region", "regions", "zone", "zones", "area", "admin1"),
    "admin1": ("region", "regions", "zone", "admin1"),
    "statut": ("status", "statut", "state", "etat"),
    "site": ("site", "sites", "atelier", "machine", "station"),
    "machine": ("machine", "machines", "equipment", "site"),
}


def _graphe_demande(message: str, donnees, rapport: dict | None, scenario: str, lang: str) -> dict | None:
    """Construit un ou plusieurs graphiques réels et leur explication pour une demande explicite de graphe."""
    if donnees is None:
        return None
    q = norm(message)
    souhaite = _type_graphique_souhaite(q)
    df = donnees.propre.drop(index=donnees.suspects, errors="ignore") if scenario == "without" else donnees.propre
    nums = mesures(donnees)
    cats = dimensions(donnees)
    dates = list(donnees.dates)

    # 1. Essayer les KPI décisionnels pour pareto/box/scatter/heatmap/line
    kpi_op = {
        "pareto": "concentration",
        "box": "disparite",
        "scatter": "association",
        "heatmap": "association_categories",
        "line": "evolution",
    }.get(souhaite)

    if kpi_op:
        params: dict = {"operation": kpi_op}
        m = _chercher_colonne(q, nums, _SYN_MESURES) or (nums[0] if nums else None)
        g = _chercher_colonne(q, cats, _SYN_GROUPES) or (cats[0] if cats else None)
        dt = _chercher_colonne(q, dates) or (dates[0] if dates else None)
        if kpi_op in ("evolution", "disparite", "association"):
            if m:
                params["measure"] = m
        if kpi_op == "concentration" and m and additive(m):
            params["measure"] = m
        if kpi_op in ("concentration", "disparite", "association_categories") and g:
            params["group"] = g
        if kpi_op == "evolution" and dt:
            params["date"] = dt
        if kpi_op == "association" and len(nums) >= 2:
            autres = [c for c in nums if c != m]
            params["related"] = _chercher_colonne(q, autres, _SYN_MESURES) or autres[0]
        if kpi_op == "association_categories" and len(cats) >= 2:
            autres = [c for c in cats if c != g]
            params["related"] = _chercher_colonne(q, autres, _SYN_GROUPES) or autres[0]
        try:
            res = evaluer(donnees, params, scenario)
            if res.get("charts"):
                chart = res["charts"][0]
                explication = _expliquer_chart(chart, lang)
                note = (
                    "Built directly from the active dataset. Missing values are excluded."
                    if lang == "en"
                    else "Construit directement à partir du fichier actif. Les valeurs manquantes sont exclues."
                )
                return {
                    "answer": f"{explication}\n\n{note}",
                    "mode": "local",
                    "tools": ["evaluer_kpi"],
                    "metrics": res.get("metrics", []),
                    "charts": res["charts"][:1],
                }
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
            pass

    # 2. Graphique direct (bar / donut / line) sur les colonnes mentionnées
    m = _chercher_colonne(q, nums, _SYN_MESURES) or (nums[0] if nums else None)
    g = _chercher_colonne(q, cats, _SYN_GROUPES) or (cats[0] if cats else None)
    dt = _chercher_colonne(q, dates) or (dates[0] if dates else None)

    if souhaite == "line" and m and dt:
        serie = temporel(df, dt, m)
        if serie:
            unite = donnees.unites.get(m, "") or ""
            titre = (f"Trend of {libelle_col(m)}" if lang == "en" else f"Évolution de {libelle_col(m)}")
            note = ("Observed periods only." if lang == "en" else "Périodes observées uniquement.")
            chart = graphique(titre, serie, unite, "line", note)
            return {
                "answer": _expliquer_chart(chart, lang) + f"\n\n{note}",
                "mode": "local",
                "tools": ["generer_graphique"],
                "charts": [chart],
            }

    if m and g and g in df and m in df:
        est_additif = additive(m)
        if est_additif:
            serie = repartition(df, g, m, limite=8)
            methode_fr, methode_en = "Total", "Total"
        else:
            agg = df[[g, m]].dropna(subset=[m]).copy()
            agg[g] = agg[g].fillna("Non renseigné").map(etiquette_sure)
            s = agg.groupby(g)[m].median().sort_values(ascending=False).head(8)
            serie = [{"label": str(k), "value": float(v)} for k, v in s.items()]
            methode_fr, methode_en = "Médiane", "Median"
        if serie:
            unite = donnees.unites.get(m, "") or ""
            positifs = all(v["value"] >= 0 for v in serie) and sum(v["value"] for v in serie) > 0
            type_final = "donut" if (souhaite == "donut" and est_additif and positifs and len(serie) <= 7) else "bar"
            if lang == "en":
                titre = f"{methode_en} of {libelle_col(m)} by {libelle_col(g)}"
                note = "Calculated locally on valid rows; missing values excluded."
            else:
                titre = f"{methode_fr} de {libelle_col(m)} par {libelle_col(g)}"
                note = "Calculé localement sur les lignes valides ; valeurs manquantes exclues."
            chart = graphique(titre, serie, unite, type_final, note)
            return {
                "answer": _expliquer_chart(chart, lang) + f"\n\n{note}",
                "mode": "local",
                "tools": ["generer_graphique"],
                "charts": [chart],
            }

    # 3. Repli : réutiliser les meilleurs graphiques déjà calculés dans le rapport
    if rapport:
        candidats = list(rapport.get("charts") or []) + list(rapport.get("decision_charts") or [])
        candidats = [c for c in candidats if c and (c.get("values") or c.get("boxes") or c.get("points") or c.get("rows"))]
        if souhaite:
            preferes = [c for c in candidats if c.get("type") == souhaite]
            if preferes:
                candidats = preferes + [c for c in candidats if c not in preferes]
        if candidats:
            choisis = candidats[:2]
            explications = [_expliquer_chart(c, lang) for c in choisis]
            intro = (
                "Here are the most relevant charts from your dataset:"
                if lang == "en"
                else "Voici les graphiques les plus pertinents pour vos données :"
            )
            return {
                "answer": intro + "\n\n" + "\n\n".join(explications),
                "mode": "local",
                "tools": ["generer_graphique"],
                "charts": choisis,
            }

    return None


def _reponse_rapport(rapport: dict | None, lang: str = "fr") -> str:
    """Construit une synthèse locale prudente à partir du rapport déjà calculé."""
    if not rapport:
        if lang == "en":
            return (
                "No dataset is loaded yet. Upload a CSV or Excel file to start analyzing, "
                "or ask me a question once your file is attached."
            )
        return (
            "Aucun fichier n’est chargé. Importez un CSV ou un classeur Excel pour lancer une analyse, "
            "ou précisez votre objectif."
        )
    if lang == "en":
        sections = [
            f"Active file: **{rapport.get('filename', 'dataset')}** — "
            f"**{rapport.get('rows', 0)}** rows analyzed, **{rapport.get('columns', 0)}** columns "
            f"({rapport.get('period', 'period undetermined')})."
        ]
        metrics = [k for k in (rapport.get("metrics") or []) if k.get("value") is not None][:3]
        if metrics:
            lignes = [
                f"• **{k.get('display_label') or k.get('label')}**: {_fmt(k['value'], 'en')}"
                + (f" {k['unit']}" if k.get("unit") and k.get("unit") != "unité source" else "")
                for k in metrics
            ]
            sections.append("Key metrics:\n" + "\n".join(lignes))
        if rapport.get("quality"):
            sections.append(
                f"Data quality alerts detected: **{len(rapport['quality'])}**. "
                "Open the Quality tab to inspect missing values, formats, or duplicates."
            )
        sections.append(
            "Ask me to **show a chart**, compute an average/sum/min/max, or compare categories."
        )
        return "\n\n".join(sections)

    sections = []
    if rapport.get("summary"):
        sections.append(rapport["summary"])
    findings = rapport.get("findings") or []
    if findings:
        sections.append(
            "Constats clés :\n" + "\n".join(f"• {f['title']} : {f['detail']}" for f in findings[:4])
        )
    actions = rapport.get("actions") or []
    if actions:
        sections.append(
            "Actions à examiner :\n" + "\n".join(f"• {a['title']} : {a['detail']}" for a in actions[:4])
        )
    limits = rapport.get("limits") or []
    if limits:
        sections.append("Limites : " + " ".join(limits[:2]))
    return "\n\n".join(sections) or "Le rapport ne contient pas encore de constat calculable."


def _repondre_local(
    message: str,
    historique: list | None,
    donnees,
    rapport: dict | None,
    scenario: str,
    lang: str,
) -> dict:
    """Exécute la chaîne de résolution locale déterministe sans appel LLM."""
    resolved = _resoudre_suivi(message, historique)
    q = message.strip().lower()
    if q in {"bonjour", "salut", "bonsoir", "merci", "hello", "hi", "hey", "thanks", "thank you"} and not donnees:
        texte = (
            "Hello! Upload a CSV or Excel file to start analyzing your data and generating charts."
            if lang == "en"
            else "Bonjour ! Importez un fichier CSV ou Excel pour commencer l’analyse et créer des graphiques."
        )
        return {"answer": texte, "mode": "local", "tools": []}

    if donnees is not None:
        # 1. Priorité aux demandes explicites de graphiques dans le chat
        if _demande_graphique(resolved):
            graphe = _graphe_demande(resolved, donnees, rapport, scenario, lang)
            if graphe:
                if resolved != message:
                    graphe["resolved_question"] = resolved
                return graphe

        # 2. Questions chiffrées directes (moyenne, min, max, somme, comptage, filtres)
        try:
            calcul = calculer(resolved, donnees, scenario)
        except (ValueError, TypeError, KeyError, AttributeError):
            calcul = None
        if calcul:
            resultat = {"answer": calcul, "mode": "local", "tools": ["interroger_donnees"]}
            if resolved != message:
                resultat["resolved_question"] = resolved
            return resultat

        # 3. KPI décisionnels (concentration, disparité, dispersion, évolution, corrélation, heatmap)
        kpi_res = demande_locale(resolved, donnees, scenario)
        if kpi_res and kpi_res.get("metrics"):
            lignes = [phrase(k) for k in kpi_res["metrics"]]
            resultat = {
                "answer": "\n\n".join(lignes),
                "mode": "local",
                "tools": ["evaluer_kpi"],
                "metrics": kpi_res.get("metrics", []),
                "charts": kpi_res.get("charts", []),
            }
            if resolved != message:
                resultat["resolved_question"] = resolved
            return resultat

    if rapport is not None:
        preuve = preuves(resolved, rapport)
        if preuve:
            resultat = {"answer": preuve, "mode": "local", "tools": []}
            if resolved != message:
                resultat["resolved_question"] = resolved
            return resultat

    if re.fullmatch(r"\s*(?:et|and)\s+(?:pour|dans|sur|for|in|on)\s+.+?\s*\??\s*", message, flags=re.I) and resolved == message:
        texte = (
            "Please specify the measure and calculation you want for this filter (e.g., average, sum, min, max, or row count)."
            if lang == "en"
            else "Précisez la mesure et le calcul souhaités pour ce filtre (par exemple : moyenne, somme, minimum ou nombre de lignes)."
        )
        return {"answer": texte, "mode": "local", "tools": []}

    return {"answer": _reponse_rapport(rapport, lang), "mode": "local", "tools": []}


def _url_et_headers() -> tuple[str, dict]:
    if FOURNISSEUR == "ollama":
        return "http://localhost:11434/v1/chat/completions", {}
    return (
        "https://api.groq.com/openai/v1/chat/completions",
        {"Authorization": "Bearer " + os.environ["GROQ_API_KEY"]},
    )


def _message_valide(data) -> dict:
    if not isinstance(data, dict):
        raise ValueError("Réponse fournisseur invalide.")
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise ValueError("Aucun choix dans la réponse fournisseur.")
    msg = choices[0].get("message")
    if not isinstance(msg, dict):
        raise ValueError("Message fournisseur invalide.")
    return msg


def _extraire_texte(msg: dict) -> str:
    content = msg.get("content")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Contenu fournisseur invalide.")
    return content.strip()


def repondre(
    message: str,
    historique=None,
    donnees=None,
    rapport=None,
    scenario: str = "current",
    lang: str | None = None,
) -> dict:
    """Répond à une question via le fournisseur IA (avec outils Python) ou en mode local déterministe."""
    historique = historique or []
    langue = _detecter_langue(message, lang)
    if not pret():
        return _repondre_local(message, historique, donnees, rapport, scenario, langue)

    try:
        url, headers = _url_et_headers()
        systeme = INSTRUCTIONS + ("\nLangue de réponse : anglais (English)." if langue == "en" else "\nLangue de réponse : français.")
        if donnees is not None:
            systeme += "\n\nSchéma disponible : " + json.dumps(schema_outils(donnees), ensure_ascii=False)
        messages = [{"role": "system", "content": systeme}]
        for item in historique[-16:]:
            if isinstance(item, dict) and item.get("role") in {"user", "assistant"}:
                content = item.get("content")
                if isinstance(content, str):
                    messages.append({"role": item["role"], "content": content[:4000]})
        messages.append({"role": "user", "content": str(message)[:4000]})

        outils_utilises: list[str] = []
        metrics: list[dict] = []
        charts: list[dict] = []
        relance_outil_faite = False

        with httpx.Client(timeout=30) as client:
            for _ in range(MAX_ETAPES):
                payload: dict = {
                    "model": MODELE,
                    "messages": messages,
                    "temperature": 0,
                }
                if donnees is not None:
                    payload["tools"] = OUTILS
                    if relance_outil_faite and not outils_utilises:
                        payload["tool_choice"] = "required"
                reponse = client.post(url, headers=headers, json=payload)
                reponse.raise_for_status()
                msg = _message_valide(reponse.json())
                appels = msg.get("tool_calls") or []
                if appels and donnees is not None:
                    messages.append(msg)
                    for appel in appels[:6]:
                        fn = appel.get("function") or {}
                        nom = fn.get("name", "")
                        try:
                            args = json.loads(fn.get("arguments") or "{}")
                            sortie = executer(donnees, nom, args, scenario)
                            outils_utilises.append(nom)
                            if nom == "evaluer_kpi" and isinstance(sortie, dict):
                                metrics.extend(sortie.get("metrics") or [])
                                charts.extend(sortie.get("charts") or [])
                        except (ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
                            sortie = {"error": str(exc)}
                        messages.append({
                            "role": "tool",
                            "tool_call_id": appel.get("id", ""),
                            "content": json.dumps(sortie, ensure_ascii=False, default=str),
                        })
                    continue

                if donnees is not None and not outils_utilises and not relance_outil_faite:
                    relance_outil_faite = True
                    messages.append({
                        "role": "user",
                        "content": (
                            "N'affirme pas que tu n'as pas accès aux données : utilise les outils Python "
                            "fournis pour effectuer le calcul demandé avant de répondre."
                        ),
                    })
                    continue

                texte = _extraire_texte(msg)
                if _demande_graphique(message) and not charts and donnees is not None:
                    graphe = _graphe_demande(message, donnees, rapport, scenario, langue)
                    if graphe and graphe.get("charts"):
                        charts.extend(graphe["charts"])
                        if "generer_graphique" not in outils_utilises:
                            outils_utilises.append("generer_graphique")
                resultat = {"answer": texte, "mode": "ia", "tools": outils_utilises}
                if metrics:
                    resultat["metrics"] = metrics
                if charts:
                    resultat["charts"] = charts
                return resultat
    except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError, AttributeError, OverflowError):
        return _repondre_local(message, historique, donnees, rapport, scenario, langue)

    return _repondre_local(message, historique, donnees, rapport, scenario, langue)
