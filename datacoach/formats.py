"""Interprétation prudente des nombres et des dates, sans imputation."""
import re
import math
from datetime import datetime
import pandas as pd

FCFA = re.compile(r"\b(?:FCFA|CFA|XOF|XAF|F)\b", re.I)

def texte_propre(valeur):
    if pd.isna(valeur):
        return pd.NA
    texte = str(valeur).strip()
    if texte.lower() in {"", "null", "none", "nan", "n/a", "na"}:
        return pd.NA
    return texte

def nombre(valeur, fcfa=False):
    """Renvoie (nombre, statut). Un millier ambigu non confirmé reste manquant."""
    if pd.isna(valeur):
        return None, "absent"
    texte = str(valeur).strip()
    texte = FCFA.sub("", texte).strip()
    texte = re.sub(r"[\s\u202f\u00a0]", "", texte)
    if re.fullmatch(r"[+-]?\d+", texte):
        valeur = float(texte)
        return (valeur, "ok") if math.isfinite(valeur) and abs(valeur) <= 1e100 else (None, "invalide")
    if re.fullmatch(r"[+-]?\d{1,3}(?:[.,]\d{3})+", texte) and not re.fullmatch(r"[+-]?0[.,]\d+", texte):
        if fcfa:
            valeur = float(re.sub(r"[.,]", "", texte))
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
    if not re.fullmatch(r"[+-]?\d+\.\d+", texte):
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
    return re.sub(r"[ T](?:[01]?\d|2[0-3]):[0-5]\d(?::[0-5]\d)?$", "", texte)

def convention_date(serie):
    """Déduit jour/mois seulement si un exemple le démontre."""
    jour = mois = False
    for v in serie.dropna():
        m = re.fullmatch(r"(\d{1,2})[./-](\d{1,2})[./-]\d{4}", sans_heure(str(v).strip()))
        if m:
            a, b = map(int, m.groups())
            jour |= a > 12 and b <= 12
            mois |= b > 12 and a <= 12
    return "DMY" if jour and not mois else "MDY" if mois and not jour else None

def date(valeur, convention):
    if pd.isna(valeur):
        return pd.NaT, "absent"
    brut = str(valeur).strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?", brut):
        try:
            valeur = datetime.fromisoformat(brut.replace("Z", "+00:00"))
            return (pd.Timestamp(valeur.date()), "ok") if 1678 <= valeur.year <= 2261 else (pd.NaT, "invalide")
        except ValueError:
            return pd.NaT, "invalide"
    texte = sans_heure(brut)
    if texte and any(c.isalpha() for c in texte):
        from .schema import normaliser
        morceaux = normaliser(texte).split("_")
        if len(morceaux)==3:
            a,b,an = morceaux
            jour,mois = (b,a) if a in MOIS else (a,b)
            if mois in MOIS and jour.isdigit() and len(jour)<=2 and an.isdigit() and len(an)==4:
                texte = f"{an}-{MOIS[mois]}-{jour}"
    if re.fullmatch(r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}(?:[ T]\d{2}:\d{2}:\d{2})?", texte):
        texte = re.sub(r"[/.]", "-", texte.replace("T"," "))
        try:
            format_date = "%Y-%m-%d %H:%M:%S" if " " in texte else "%Y-%m-%d"
            valeur = datetime.strptime(texte, format_date)
            valeur = valeur.replace(hour=0,minute=0,second=0)
            return (pd.Timestamp(valeur), "ok") if 1678 <= valeur.year <= 2261 else (pd.NaT,"invalide")
        except ValueError:
            return pd.NaT, "invalide"
    m = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", texte)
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
