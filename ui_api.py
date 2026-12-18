"""Pont entre l'interface Gradio et le moteur DataCoach.

Fonctions courtes et testables sans Gradio. Toutes les erreurs sont
converties en messages lisibles pour l'utilisateur.
"""
import re
from datetime import datetime
from pathlib import Path

import pandas as pd

import agent
import analyseur
import calculs
import nettoyeur
import outils


# ------------------------------------------------------------
# Chargement d'un fichier (upload libre, hors dossier data/)
# ------------------------------------------------------------

def charger(chemin):
    """Charge un CSV/Excel depuis n'importe quel chemin et met à jour l'état.

    Retourne (ok: bool, message: str).
    """
    if not chemin:
        return False, "Aucun fichier sélectionné."
    try:
        df = analyseur.charger_fichier(str(chemin))
    except Exception as erreur:
        return False, f"Chargement impossible ({type(erreur).__name__})."
    if df is None or df.empty:
        return False, "Le fichier ne contient aucune donnée."
    nom = Path(chemin).name
    outils._ETAT.update(
        tableau=df,
        original=df.copy(deep=True),
        nom=nom,
        journal=[],
    )
    return True, f"Fichier chargé : {nom} — {len(df)} lignes, {len(df.columns)} colonnes."


def fichier_charge():
    """Indique si un tableau est actuellement en mémoire."""
    return outils._ETAT.get("tableau") is not None


def nom_fichier():
    return outils._ETAT.get("nom") or "—"


# ------------------------------------------------------------
# Dashboard : KPI métier + constats + série graphique
# ------------------------------------------------------------

def _serie_graphique(df):
    """Retourne (labels, valeurs, titre) pour le graphique du dashboard.

    Priorité : CA par mois (date + montant), sinon distribution de la
    première colonne numérique. Retourne None si rien d'exploitable.
    """
    colonnes = list(df.columns)
    noms = {c: str(c).lower() for c in colonnes}

    date_col = next((c for c in colonnes if "date" in noms[c]), None)
    montant_col = next(
        (c for c in colonnes
         if any(m in noms[c] for m in ("montant", "revenue", "chiffre_affaires", "vente", "prix"))),
        None,
    )

    if date_col and montant_col:
        try:
            dates = calculs._date(df, date_col)
            montants = calculs._num(df, montant_col)
            mois = dates.dt.to_period("M").astype("string")
            tab = pd.DataFrame({"mois": mois, "montant": montants}).dropna(subset=["mois"])
            serie = tab.groupby("mois")["montant"].sum(min_count=1).dropna().sort_index()
            if not serie.empty:
                return {
                    "labels": [str(x) for x in serie.index.tolist()],
                    "valeurs": [round(float(v), 2) for v in serie.values],
                    "titre": f"Évolution mensuelle — {montant_col}",
                    "unite": "FCFA",
                }
        except Exception:
            pass

    # Fallback : première colonne numérique
    _, classes = analyseur.preparer_donnees(df)
    if classes["numeriques"]:
        col = classes["numeriques"][0]
        valeurs = pd.to_numeric(df[col], errors="coerce").dropna()
        if not valeurs.empty:
            hist, edges = pd.cut(valeurs, bins=10, retbins=True)
            compte = hist.value_counts().sort_index()
            labels = [f"{edges[i]:.0f}–{edges[i + 1]:.0f}" for i in range(len(compte))]
            return {
                "labels": labels,
                "valeurs": [int(v) for v in compte.values],
                "titre": f"Distribution — {col}",
                "unite": "observations",
            }
    return None


def dashboard():
    """Retourne un dict prêt pour l'UI (KPI, constats, graphique, alertes)."""
    df = outils._ETAT.get("tableau")
    if df is None or df.empty:
        return None

    diag = analyseur.analyser_donnees(df)
    kpis_metier = calculs.kpi_ventes(df)

    cartes = []
    for k in kpis_metier.get("kpi", [])[:4]:
        cartes.append({
            "label": str(k.get("indicateur", "")),
            "valeur": k.get("valeur"),
            "unite": k.get("unite") or "",
        })

    if not cartes:
        cartes = [
            {"label": "Lignes", "valeur": diag["nombre_lignes"], "unite": "observations"},
            {"label": "Colonnes", "valeur": diag["nombre_colonnes"], "unite": "variables"},
            {"label": "Valeurs manquantes", "valeur": int(diag["taux_manquantes_global"]), "unite": "%"},
            {"label": "Doublons", "valeur": diag["doublons"], "unite": "lignes"},
        ]

    constats = list(kpis_metier.get("constats", []))
    alertes = list(diag.get("alertes", []))
    if alertes:
        constats = alertes + constats

    return {
        "nom": nom_fichier(),
        "lignes": diag["nombre_lignes"],
        "colonnes": diag["nombre_colonnes"],
        "cartes": cartes,
        "constats": constats[:6],
        "graphique": _serie_graphique(df),
        "alertes": alertes,
    }


# ------------------------------------------------------------
# Suggestions dynamiques (chips)
# ------------------------------------------------------------

def chips():
    """Retourne 3-4 suggestions courtes adaptées au fichier chargé."""
    df = outils._ETAT.get("tableau")
    if df is None or df.empty:
        return [
            "Quelle heure est-il à Dakar ?",
            "C'est quoi le Sénégal ?",
            "Que dit le règlement sur les équipes ?",
        ]
    idees = analyseur.proposer_analyses(df)
    return idees[:4] if idees else ["Résume les données.", "Quelles sont les anomalies ?"]


# ------------------------------------------------------------
# Nettoyage et export
# ------------------------------------------------------------

def nettoyer():
    """Nettoie une copie en mémoire et retourne (ok, message, journal_texte)."""
    try:
        df = outils._ETAT.get("tableau")
        if df is None:
            return False, "Aucun fichier chargé.", ""
        propre, journal = nettoyeur.nettoyer_donnees(df)
        outils._ETAT.update(tableau=propre, journal=journal)
        lignes = []
        for action in journal:
            lignes.append(
                f"• {action.get('action','')} — {action.get('colonne','')} "
                f"({action.get('nombre',0)}) : {action.get('methode','')} "
                f"[{action.get('statut','')}]"
            )
        texte = "\n".join(lignes) if lignes else "Aucune correction nécessaire."
        return True, f"Nettoyage terminé — {len(journal)} action(s).", texte
    except Exception as erreur:
        return False, f"Nettoyage impossible ({type(erreur).__name__}).", ""


def exporter():
    """Exporte le tableau courant en CSV horodaté dans le dossier temporaire.

    Retourne (chemin_ou_None, message).
    """
    df = outils._ETAT.get("tableau")
    if df is None or df.empty:
        return None, "Aucun fichier à exporter."
    try:
        horodatage = datetime.now().strftime("%Y%m%d_%H%M%S")
        nom = f"export_{horodatage}.csv"
        chemin = Path(outils.DATA) / nom
        chemin.parent.mkdir(parents=True, exist_ok=True)
        nettoyeur.exporter_donnees(df, chemin)
        return str(chemin), f"Export prêt : {nom}"
    except Exception as erreur:
        return None, f"Export impossible ({type(erreur).__name__})."


# ------------------------------------------------------------
# Chat (délègue à agent.repondre)
# ------------------------------------------------------------

def discuter(message, historique):
    """Répond à un message et renvoie (texte_affichable, outils_utilises)."""
    message = (message or "").strip()
    if not message:
        return "", []
    hist = [
        {"role": m.get("role"), "content": str(m.get("content", ""))}
        for m in (historique or [])
        if isinstance(m, dict) and m.get("role") in ("user", "assistant")
    ]
    reponse, utilises = agent.repondre(message, hist)
    return reponse, utilises


def formater_reponse(reponse, utilises):
    """Ajoute la ligne discrète des outils utilisés sous la réponse."""
    if utilises:
        return f"{reponse}\n\n_🔧 Outils : {', '.join(utilises)}_"
    return reponse