
"""
nettoyeur.py
============

Module responsable du nettoyage des fichiers CSV et Excel.

Fonctionnalités :
- Importation des fichiers CSV et Excel.
- Diagnostic de la qualité des données.
- Détection et suppression des doublons.
- Normalisation des textes.
- Conversion des dates et des nombres.
- Traitement des valeurs manquantes.
- Journalisation des corrections.
- Exportation des données nettoyées.

Le DataFrame original n'est jamais modifié.
"""

from pathlib import Path
from datetime import datetime
import re

import pandas as pd


# ============================================================
# 1. IMPORTATION DES FICHIERS
# ============================================================

def charger_fichier(chemin):
    """Charge un fichier CSV ou Excel avec pandas."""

    chemin = Path(chemin)

    if not chemin.exists():
        raise FileNotFoundError(f"Fichier introuvable : {chemin}")

    extension = chemin.suffix.lower()

    if extension == ".csv":
        try:
            df = pd.read_csv(chemin, encoding="utf-8-sig")
        except UnicodeDecodeError:
            df = pd.read_csv(chemin, encoding="latin-1")

    elif extension in (".xlsx", ".xls"):
        df = pd.read_excel(chemin)

    else:
        raise ValueError("Format accepté : CSV, XLS ou XLSX.")

    if df.empty:
        raise ValueError("Le fichier ne contient aucune donnée.")

    # Préserver les zéros initiaux des colonnes d'identifiants.
    for colonne in df.columns:
        nom = str(colonne).lower()

        if any(mot in nom for mot in
               ("id", "code", "telephone", "téléphone", "phone", "zip")):
            df[colonne] = df[colonne].astype("string")

    return df


# ============================================================
# 2. DIAGNOSTIC DES DONNÉES
# ============================================================

def diagnostiquer(df):
    """Examine les valeurs manquantes, les doublons et les types."""

    if not isinstance(df, pd.DataFrame):
        raise TypeError("Le paramètre doit être un DataFrame.")

    # Reconnaître les chaînes représentant des valeurs vides.
    valeurs_vides = {"", "na", "n/a", "null", "none", "nan"}

    manquants = df.isna().copy()

    for colonne in df.select_dtypes(include=["object", "string"]):
        texte = df[colonne].astype("string").str.strip().str.lower()
        manquants[colonne] = manquants[colonne] | texte.isin(valeurs_vides)

    nombre_par_colonne = manquants.sum()
    valeurs_manquantes = {
        colonne: int(nombre)
        for colonne, nombre in nombre_par_colonne.items()
        if nombre > 0
    }

    colonnes_vides = [
        colonne for colonne in df.columns
        if manquants[colonne].all()
    ]

    return {
        "nombre_lignes": len(df),
        "nombre_colonnes": len(df.columns),
        "valeurs_manquantes": valeurs_manquantes,
        "total_valeurs_manquantes": int(manquants.sum().sum()),
        "doublons": int(df.duplicated().sum()),
        "types_colonnes": {
            colonne: str(type_colonne)
            for colonne, type_colonne in df.dtypes.items()
        },
        "colonnes_vides": colonnes_vides
    }


# ============================================================
# 3. JOURNAL DES CORRECTIONS
# ============================================================

def _ajouter_action(journal, action, colonne, nombre, methode,
                    statut="effectue"):
    """Enregistre une opération réalisée ou non réalisée."""

    journal.append({
        "date": datetime.now().isoformat(timespec="seconds"),
        "action": action,
        "colonne": str(colonne),
        "nombre": int(nombre),
        "methode": methode,
        "statut": statut
    })


# ============================================================
# 4. NORMALISATION DES TEXTES
# ============================================================

def normaliser_textes(df, journal):
    """Supprime les espaces inutiles et reconnaît les textes vides."""

    valeurs_vides = {"", "na", "n/a", "null", "none", "nan"}

    for colonne in df.select_dtypes(include=["object", "string"]):

        ancienne = df[colonne].copy()

        df[colonne] = df[colonne].apply(
            lambda valeur: (
                pd.NA if pd.isna(valeur)
                else re.sub(r"\s+", " ", str(valeur)).strip()
            )
        )

        df[colonne] = df[colonne].apply(
            lambda valeur: (
                pd.NA if isinstance(valeur, str)
                and valeur.lower() in valeurs_vides
                else valeur
            )
        )

        nombre = int(
            (ancienne.fillna("").astype(str) !=
             df[colonne].fillna("").astype(str)).sum()
        )

        if nombre:
            _ajouter_action(
                journal,
                "Normalisation du texte",
                colonne,
                nombre,
                "Suppression des espaces et reconnaissance des textes vides"
            )

    return df


# ============================================================
# 5. CONVERSION DES FORMATS
# ============================================================

def corriger_formats(df, journal):
    """Convertit les dates et nombres uniquement si la conversion est sûre."""

    identifiants = (
        "id", "code", "telephone", "téléphone", "phone", "postal", "zip"
    )

    for colonne in df.columns:

        nom = str(colonne).lower()
        serie = df[colonne]
        valeurs = serie.dropna()

        if valeurs.empty:
            continue

        if pd.api.types.is_numeric_dtype(serie):
            continue

        if pd.api.types.is_datetime64_any_dtype(serie):
            continue

        if any(mot in nom for mot in identifiants):
            continue

        if "date" in nom:
            dates = pd.to_datetime(
                serie,
                errors="coerce",
                format="mixed",
                dayfirst=True
            )

            if dates.loc[valeurs.index].notna().all():
                df[colonne] = dates

                _ajouter_action(
                    journal,
                    "Conversion du format de date",
                    colonne,
                    len(valeurs),
                    "Conversion en datetime"
                )

            else:
                _ajouter_action(
                    journal,
                    "Conversion de date ignorée",
                    colonne,
                    len(valeurs),
                    "Certaines valeurs ne sont pas des dates valides",
                    "non_corrige"
                )

            continue

        nombres = pd.to_numeric(serie, errors="coerce")

        if nombres.loc[valeurs.index].notna().all():
            df[colonne] = nombres

            _ajouter_action(
                journal,
                "Conversion du format numérique",
                colonne,
                len(valeurs),
                "Conversion avec pandas.to_numeric"
            )

    return df


# ============================================================
# 6. TRAITEMENT DES VALEURS MANQUANTES
# ============================================================

def _convertir_nombre_local(valeur):
    """Lit nombres locaux et montants FCFA sans modifier les valeurs ambiguës."""
    if pd.isna(valeur):
        return float("nan")
    texte = str(valeur).strip().replace("\u00a0", " ")
    texte = re.sub(r"(?i)fcfa|cfa", "", texte)
    texte = re.sub(r"(?i)(?<=\d)f\b", "", texte)
    texte = re.sub(r"[^0-9,.-]", "", texte)
    if not texte or texte in ("-", ".", ","):
        return float("nan")

    if "," in texte and "." in texte:
        if texte.rfind(",") > texte.rfind("."):
            texte = texte.replace(".", "").replace(",", ".")
        else:
            texte = texte.replace(",", "")
    elif "," in texte or "." in texte:
        separateur = "," if "," in texte else "."
        morceaux = texte.split(separateur)
        if len(morceaux) > 2:
            if all(len(morceau) == 3 for morceau in morceaux[1:]):
                texte = "".join(morceaux)
            else:
                return float("nan")
        elif len(morceaux) == 2:
            # Pour des montants FCFA, 15.000 ou 1,750 désignent ici des milliers.
            if len(morceaux[1]) == 3:
                texte = "".join(morceaux)
            else:
                texte = texte.replace(separateur, ".")
    try:
        return float(texte)
    except ValueError:
        return float("nan")


def traiter_valeurs_manquantes(df, journal):
    """Impute les nombres par médiane et catégories par valeur la plus fréquente."""
    for colonne in df.columns:
        nombre = int(df[colonne].isna().sum())
        if nombre == 0:
            continue

        nom = str(colonne).lower()
        sensible = any(mot in nom for mot in (
            "id", "code", "reference", "référence", "email", "mail",
            "telephone", "téléphone", "phone", "adresse",
        ))
        if sensible:
            _ajouter_action(
                journal, "Valeurs manquantes conservées", colonne, nombre,
                "Identifiant ou coordonnée : aucune valeur ne peut être déduite sans risque",
                "non_corrige"
            )
            continue

        serie = df[colonne]
        numerique = pd.api.types.is_numeric_dtype(serie)
        conversion = None

        if not numerique:
            existantes = serie.dropna()
            candidats = existantes.map(_convertir_nombre_local)
            proportion = float(candidats.notna().mean()) if len(candidats) else 0.0
            if proportion >= 0.8:
                conversion = pd.Series(
                    serie.map(_convertir_nombre_local),
                    index=serie.index,
                    dtype="float64",
                )
                numerique = True

        if numerique:
            cible = conversion if conversion is not None else serie
            mediane = cible.median()
            if pd.notna(mediane):
                df[colonne] = cible.fillna(mediane)
                methode = f"Remplacement par la médiane ({mediane:g})"
                if conversion is not None:
                    methode += " après conversion du format numérique/FCFA"
                _ajouter_action(
                    journal, "Imputation des valeurs manquantes",
                    colonne, nombre, methode
                )
            else:
                _ajouter_action(
                    journal, "Valeurs manquantes conservées", colonne, nombre,
                    "Aucune valeur numérique disponible", "non_corrige"
                )
            continue

        modes = serie.mode(dropna=True)
        if not modes.empty:
            mode = modes.iloc[0]
            df[colonne] = serie.fillna(mode)
            _ajouter_action(
                journal, "Imputation des valeurs manquantes",
                colonne, nombre, f"Remplacement par le mode ({mode})"
            )
        else:
            _ajouter_action(
                journal, "Valeurs manquantes conservées", colonne, nombre,
                "La colonne ne contient aucune valeur pour calculer un mode",
                "non_corrige"
            )

    return df


# ============================================================
# 7. NETTOYAGE COMPLET
# ============================================================

def nettoyer_donnees(df):
    """Nettoie une copie du DataFrame et retourne son journal."""

    if not isinstance(df, pd.DataFrame):
        raise TypeError("Le paramètre doit être un DataFrame.")

    if df.empty:
        raise ValueError("Impossible de nettoyer un DataFrame vide.")

    df_nettoye = df.copy(deep=True)
    journal = []

    df_nettoye = normaliser_textes(df_nettoye, journal)
    df_nettoye = corriger_formats(df_nettoye, journal)

    doublons = int(df_nettoye.duplicated().sum())

    if doublons:
        df_nettoye = df_nettoye.drop_duplicates()

        _ajouter_action(
            journal,
            "Suppression des doublons exacts",
            "Toutes les colonnes",
            doublons,
            "Conservation de la première occurrence"
        )

    df_nettoye = traiter_valeurs_manquantes(
        df_nettoye, journal
    )

    return df_nettoye, journal


# ============================================================
# 8. EXPORTATION
# ============================================================

def exporter_donnees(df, chemin):
    """Exporte un DataFrame au format CSV ou Excel."""

    if not isinstance(df, pd.DataFrame):
        raise TypeError("Le paramètre doit être un DataFrame.")

    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)

    if chemin.suffix.lower() == ".csv":
        df.to_csv(chemin, index=False, encoding="utf-8-sig")

    elif chemin.suffix.lower() == ".xlsx":
        df.to_excel(chemin, index=False)

    else:
        raise ValueError("Format d'exportation accepté : CSV ou XLSX.")

    return str(chemin)
