"""Interprétation prudente des nombres et des dates, sans imputation."""
import re
import math
from datetime import datetime
import pandas as pd

FCFA = re.compile(r"\b(?:FCFA|CFA|XOF|XAF|F)\b", re.I)
_ESPACES = re.compile(r"[\s\u202f\u00a0]")
_ENTIER = re.compile(r"[+-]?\d+")
_MILLIERS = re.compile(r"[+-]?[1-9]\d{0,2}(?:[.,]\d{3})+")
_DECIMAL = re.compile(r"[+-]?\d+\.\d+")
_HEURE = re.compile(r"[ T](?:[01]?\d|2[0-3]):[0-5]\d(?::[0-5]\d(?:\.\d{1,9})?)?(?:Z|[+-]\d{2}:?\d{2})?$")
_DMY_MDY = re.compile(r"(\d{1,2})[./-](\d{1,2})[./-](\d{4})")
_ISO = re.compile(r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}(?:[ T]\d{2}:\d{2}:\d{2})?")
_SEP_DATE = re.compile(r"[/.]")
_VALS_VIDES = {"", "null", "none", "nan", "n/a", "na"}

def texte_propre(valeur):
    if isinstance(valeur, str):
        texte = valeur.strip()
        return pd.NA if texte.lower() in _VALS_VIDES else texte
    if valeur is None or pd.isna(valeur):
        return pd.NA
    texte = str(valeur).strip()
    return pd.NA if texte.lower() in _VALS_VIDES else texte

def nombre(valeur, fcfa=False):
    """Renvoie (nombre, statut). Un millier ambigu non confirmé reste manquant."""
    if isinstance(valeur, str):
        texte = valeur.strip()
    elif valeur is None or pd.isna(valeur):
        return None, "absent"
    else:
        texte = str(valeur).strip()
    if any(ch.isalpha() for ch in texte):
        texte = FCFA.sub("", texte).strip()
    texte = _ESPACES.sub("", texte)
    if _ENTIER.fullmatch(texte):
        valeur = float(texte)
        return (valeur, "ok") if math.isfinite(valeur) and abs(valeur) <= 1e100 else (None, "invalide")
    if _MILLIERS.fullmatch(texte):
        if fcfa:
            valeur = float(texte.replace(".", "").replace(",", ""))
            return (valeur, "convention_fcfa") if math.isfinite(valeur) and abs(valeur) <= 1e100 else (None, "invalide")
        return None, "ambigu"
    if "." in texte and "," in texte:
        separateur = "." if texte.rfind(".") > texte.rfind(",") else ","
        milliers = "," if separateur == "." else "."
        if not re.fullmatch(r"[+-]?\d{1,3}(?:" + re.escape(milliers) + r"\d{3})+" + re.escape(separateur) + r"\d+", texte):
            return None, "invalide"
        texte = texte.replace(milliers, "").replace(separateur, ".")
    else:
        texte = texte.replace(",", ".")
    if not _DECIMAL.fullmatch(texte):
        return None, "invalide"
    valeur = float(texte)
    if not math.isfinite(valeur) or abs(valeur) > 1e100:
        return None, "invalide"
    return valeur, "ok"

MOIS = {}
for i, noms in enumerate(("january janvier", "february fevrier", "march mars", "april avril",
                          "may mai", "june juin", "july juillet", "august aout", "september septembre",
                          "october octobre", "november novembre", "december decembre"),1):
    for mois in noms.split():
        MOIS[mois] = MOIS[mois[:3]] = i
MOIS.update(janv=1, fevr=2, juin=6, juil=7, juill=7, sept=9)
MOIS.pop("jui", None)  # juin et juillet

def sans_heure(texte):
    return _HEURE.sub("", texte)

def convention_date(serie):
    """Déduit jour/mois seulement si un exemple le démontre."""
    jour = mois = False
    for v in serie.dropna().unique():
        m = _DMY_MDY.fullmatch(sans_heure(str(v).strip()))
        if m:
            a, b, _ = map(int, m.groups())
            jour |= a > 12 and b <= 12
            mois |= b > 12 and a <= 12
            if jour and mois:
                return None
    return "DMY" if jour and not mois else "MDY" if mois and not jour else None

def date(valeur, convention):
    if isinstance(valeur, str):
        texte = sans_heure(valeur.strip())
    elif valeur is None or pd.isna(valeur):
        return pd.NaT, "absent"
    else:
        texte = sans_heure(str(valeur).strip())
    if texte and any(c.isalpha() for c in texte):
        from .schema import normaliser
        morceaux = normaliser(texte).split("_")
        if len(morceaux)==3:
            a,b,an = morceaux
            jour,mois = (b,a) if a in MOIS else (a,b)
            if mois in MOIS and jour.isdigit() and len(jour)<=2 and an.isdigit() and len(an)==4:
                texte = f"{an}-{MOIS[mois]}-{jour}"
    if _ISO.fullmatch(texte):
        texte = _SEP_DATE.sub("-", texte.replace("T"," "))
        try:
            format_date = "%Y-%m-%d %H:%M:%S" if " " in texte else "%Y-%m-%d"
            valeur = datetime.strptime(texte, format_date)
            valeur = valeur.replace(hour=0,minute=0,second=0)
            return (pd.Timestamp(valeur), "ok") if 1678 <= valeur.year <= 2261 else (pd.NaT,"invalide")
        except ValueError:
            return pd.NaT, "invalide"
    m = _DMY_MDY.fullmatch(texte)
    if not m:
        return pd.NaT, "invalide"
    a,b,annee = map(int,m.groups())
    if a <= 12 and b <= 12 and a != b and not convention:
        return pd.NaT, "ambigu"
    jour,mois = (b,a) if convention == "MDY" or (b > 12 and a <= 12) else (a,b)
    try:
        return (pd.Timestamp(datetime(annee,mois,jour)), "ok") if 1678 <= annee <= 2261 else (pd.NaT,"invalide")
    except ValueError:
        return pd.NaT, "invalide"
