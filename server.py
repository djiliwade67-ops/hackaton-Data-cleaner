"""Serveur web DataCoach : sert l'interface (static/index.html) et expose l'API.

Lancement : python app.py  (puis http://127.0.0.1:8000)
Chaque conversation possède sa propre session : un fichier importé n'est jamais
visible depuis une autre conversation.
"""
import base64
import io
import re
import shutil
import tempfile
import threading
from collections import OrderedDict, defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # pas de fenêtre : les figures sont renvoyées en PNG
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import agent
import analyseur
import calculs
import outils

RACINE = Path(__file__).resolve().parent
STATIC = RACINE / "static"
TMP = Path(tempfile.gettempdir()) / "datacoach_imports"
TAILLE_MAX = 20 * 1024 * 1024          # 20 Mo par fichier
EXTENSIONS = {".csv", ".xlsx", ".xls"}
SESSIONS_MAX = 25                       # au-delà, la plus ancienne est oubliée
ID_VALIDE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")

app = FastAPI(title="DataCoach", docs_url=None, redoc_url=None)
_recentes = OrderedDict()
_verrous = defaultdict(threading.Lock)
_verrou_global = threading.Lock()


# --------------------------------------------------------------------------
# Sessions
# --------------------------------------------------------------------------
def _session(identifiant):
    sid = str(identifiant or "")
    if not ID_VALIDE.match(sid):
        raise HTTPException(400, "Identifiant de conversation invalide.")
    with _verrou_global:
        _recentes[sid] = True
        _recentes.move_to_end(sid)
        while len(_recentes) > SESSIONS_MAX:
            ancien, _ = _recentes.popitem(last=False)
            outils.supprimer_session(ancien)
            _verrous.pop(ancien, None)
            shutil.rmtree(TMP / ancien, ignore_errors=True)
    return sid


def _fichier_info(sid):
    etat = outils.etat_session(sid)
    if not etat or etat["tableau"] is None:
        return None
    df = etat["tableau"]
    return {"nom": etat["nom"], "lignes": int(len(df)), "colonnes": int(len(df.columns)),
            "nettoye": bool(etat["journal"])}


def _avec_session(sid, fonction, *args, **kwargs):
    """Exécute fonction avec la session active (isolation des données)."""
    with _verrous[sid]:
        jeton = outils.utiliser_session(sid)
        try:
            return fonction(*args, **kwargs)
        finally:
            outils.quitter_session(jeton)


# --------------------------------------------------------------------------
# Pages et statut
# --------------------------------------------------------------------------
@app.get("/")
def accueil():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/api/statut")
def statut(session: str = ""):
    cle_ok = agent.FOURNISSEUR == "ollama" or bool(agent.os.getenv("GROQ_API_KEY"))
    donnees = {"modele": agent.MODELE, "fournisseur": agent.FOURNISSEUR, "pret": cle_ok,
               "fichier": None}
    if ID_VALIDE.match(session or ""):
        donnees["fichier"] = _fichier_info(session)
    return donnees


# --------------------------------------------------------------------------
# Import du fichier
# --------------------------------------------------------------------------
@app.post("/api/import")
def importer(session: str = Form(...), fichier: UploadFile = File(...)):
    sid = _session(session)
    nom_origine = Path(fichier.filename or "").name
    extension = Path(nom_origine).suffix.lower()
    if extension not in EXTENSIONS:
        raise HTTPException(400, "Format non pris en charge : utilisez un fichier CSV ou Excel (.csv, .xlsx, .xls).")
    nom = re.sub(r"[^\w.\- ]", "_", nom_origine)[:80] or f"fichier{extension}"
    dossier = TMP / sid
    shutil.rmtree(dossier, ignore_errors=True)
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = dossier / nom

    taille = 0
    with open(chemin, "wb") as sortie:
        while bloc := fichier.file.read(1024 * 1024):
            taille += len(bloc)
            if taille > TAILLE_MAX:
                sortie.close()
                shutil.rmtree(dossier, ignore_errors=True)
                raise HTTPException(413, "Fichier trop volumineux (20 Mo maximum).")
            sortie.write(bloc)
    try:
        _avec_session(sid, outils.charger_depuis_chemin, chemin)
    except HTTPException:
        raise
    except Exception as erreur:
        shutil.rmtree(dossier, ignore_errors=True)
        message = str(erreur) if isinstance(erreur, ValueError) else "Impossible de lire ce fichier (format ou encodage non reconnu)."
        raise HTTPException(400, message)
    return _fichier_info(sid)


@app.delete("/api/fichier")
def retirer(session: str):
    sid = _session(session)
    outils.supprimer_session(sid)
    shutil.rmtree(TMP / sid, ignore_errors=True)
    return {"ok": True}


# --------------------------------------------------------------------------
# Chat
# --------------------------------------------------------------------------
class Message(BaseModel):
    role: str
    content: str = Field(max_length=8000)


class DemandeChat(BaseModel):
    session: str
    message: str = Field(min_length=1, max_length=4000)
    historique: list[Message] = []


def _figure_en_png():
    figure = outils._ETAT["graphique"]
    if figure is None:
        return None
    outils._ETAT["graphique"] = None
    try:
        tampon = io.BytesIO()
        figure.savefig(tampon, format="png", dpi=130, bbox_inches="tight")
        return base64.b64encode(tampon.getvalue()).decode("ascii")
    finally:
        plt.close(figure)


def _discuter(message, historique):
    reponse, utilises = agent.repondre(message, historique)
    return reponse, utilises, _figure_en_png()


@app.post("/api/chat")
def chat(demande: DemandeChat):
    sid = _session(demande.session)
    historique = [m.model_dump() for m in demande.historique[-20:]
                  if m.role in ("user", "assistant")]
    reponse, utilises, graphique = _avec_session(sid, _discuter, demande.message.strip(), historique)
    return {"reponse": reponse, "outils": utilises, "graphique": graphique,
            "fichier": _fichier_info(sid)}


# --------------------------------------------------------------------------
# Rapport (tableau de bord) : calculé par le moteur Python, pas dans le navigateur
# --------------------------------------------------------------------------
def _texte_cellule(valeur):
    if valeur is None or (not isinstance(valeur, str) and pd.isna(valeur)):
        return ""
    return str(valeur)


def _fr(nombre, decimales=2):
    """1234567.891 -> '1 234 567,89' (format français)."""
    texte = f"{nombre:,.{decimales}f}"
    return texte.replace(",", "\u202f").replace(".", ",")


def _milliers(texte):
    """Remplace les séparateurs de milliers anglais (75,000) par des espaces."""
    return re.sub(r"(?<=\d),(?=\d{3}\b)", "\u202f", str(texte))


def _calcul_rapport():
    df = outils._ETAT["tableau"]
    nom = outils._ETAT["nom"]
    propre, classes = analyseur.preparer_donnees(df)
    diag = analyseur.analyser_donnees(df)
    lignes, colonnes = len(df), len(df.columns)
    manquantes = int(df.isna().sum().sum())
    cellules = lignes * colonnes
    doublons = int(diag["doublons"])

    constats = [f"Le jeu de données contient {_fr(lignes, 0)} observations réparties sur {colonnes} variables."]
    constats.append(
        f"{_fr(manquantes, 0)} cellule(s) vide(s) détectée(s). Leur traitement dépend du sens de chaque variable."
        if manquantes else "Aucune cellule vide détectée.")
    constats.append(
        f"{_fr(doublons, 0)} ligne(s) identique(s). Vérifiez avant de décider de les supprimer."
        if doublons else "Aucun doublon exact détecté.")

    kpis_metier = []
    try:
        metier = calculs.kpi_ventes(df)
        indicateurs = {k["indicateur"]: k for k in metier.get("kpi", [])}
        if "Chiffre d'affaires interprétable" in indicateurs:
            for cle, titre in (("Chiffre d'affaires interprétable", "CHIFFRE D'AFFAIRES"),
                               ("Montant moyen par vente connue", "MONTANT MOYEN PAR VENTE"),
                               ("Produit n°1 en chiffre d'affaires", "PRODUIT N°1"),
                               ("Mois au CA le plus élevé", "MOIS LE PLUS FORT")):
                if cle in indicateurs:
                    i = indicateurs[cle]
                    kpis_metier.append({"titre": titre, "valeur": i["valeur"],
                                        "unite": _milliers(i["unite"]) if i.get("unite") else None})
            constats = [_milliers(c) for c in metier.get("constats", [])] + constats
    except Exception:
        pass  # le rapport générique reste disponible

    nums = classes["numeriques"]
    if nums:
        s = propre[nums[0]].dropna()
        if not s.empty:
            constats.append(f"« {nums[0]} » : moyenne {_fr(s.mean())}, de {_fr(s.min())} à {_fr(s.max())}.")

    graphique = None
    cats = classes["categories"]
    if cats:
        frequences = propre[cats[0]].value_counts().head(8)
        graphique = {"titre": f"Répartition — {cats[0]}", "legende": "Nombre d'observations",
                     "etiquettes": [str(k) for k in frequences.index], "valeurs": [int(v) for v in frequences.values]}
        haut = frequences.index[0]
        constats.append(f"Pour « {cats[0]} », la modalité la plus fréquente est « {haut} » ({int(frequences.iloc[0])} observations).")
    elif nums:
        s = propre[nums[0]].dropna()
        if len(s) >= 2:
            effectifs, bornes = np.histogram(s, bins=6)
            graphique = {"titre": f"Distribution — {nums[0]}", "legende": "Effectif",
                         "etiquettes": [f"{_fr(bornes[i], 0)}–{_fr(bornes[i+1], 0)}" for i in range(6)],
                         "valeurs": [int(v) for v in effectifs]}

    colonnes_apercu = list(df.columns[:7])
    apercu = [[_texte_cellule(v) for v in ligne] for ligne in df[colonnes_apercu].head(5).itertuples(index=False, name=None)]
    return {"fichier": nom, "lignes": lignes, "colonnes": colonnes, "manquantes": manquantes,
            "pct_manquantes": round(manquantes / cellules * 100, 1) if cellules else 0.0,
            "doublons": doublons, "kpis_metier": kpis_metier, "constats": constats,
            "graphique": graphique, "alertes": diag["alertes"],
            "apercu": {"colonnes": [str(c) for c in colonnes_apercu], "lignes": apercu},
            "nettoye": bool(outils._ETAT["journal"])}


@app.get("/api/rapport")
def rapport(session: str):
    sid = _session(session)
    if not _fichier_info(sid):
        raise HTTPException(400, "Importez d'abord un fichier CSV ou Excel.")
    try:
        return _avec_session(sid, _calcul_rapport)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(500, "Le rapport n'a pas pu être calculé pour ce fichier.")
