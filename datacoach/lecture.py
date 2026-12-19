"""Lecture locale CSV/Excel avec limites et détection stricte des en-têtes."""
import csv
from io import BytesIO, StringIO
from pathlib import Path
from zipfile import ZipFile
import pandas as pd
from .schema import normaliser

TAILLE_MAX = 20 * 1024 * 1024
LIGNES_MAX = 100_000
COLONNES_MAX = 100
DECOMPRESSE_MAX = 100 * 1024 * 1024

def valider_entetes(entetes):
    noms = [normaliser(c) if pd.notna(c) else "" for c in entetes]
    noms = [nom or f"colonne_{i+1}" for i,nom in enumerate(noms)]
    if len(noms)>COLONNES_MAX:
        raise ValueError("Limite de 100 colonnes.")
    if len(noms)!=len(set(noms)):
        raise ValueError("Deux en-têtes deviennent identiques après normalisation. Renommez-les.")
    return noms

def lire_csv(contenu):
    try:
        texte = contenu.decode("utf-8-sig")
    except UnicodeDecodeError:
        texte = contenu.decode("cp1252")
    try:
        dialecte = csv.Sniffer().sniff(texte[:16384], delimiters=",;\t|")
        separateur = dialecte.delimiter
    except csv.Error:
        # Si les lignes sont irrégulières, Sniffer peut échouer. Ne pas relire
        # un CSV à points-virgules comme une colonne unique.
        premiere = next((ligne for ligne in texte.splitlines() if ligne.strip()), "")
        tailles = {}
        for candidat in ",;\t|":
            try:
                tailles[candidat] = len(next(csv.reader([premiere],delimiter=candidat,strict=True)))
            except csv.Error:
                tailles[candidat] = 0
        maximum = max(tailles.values())
        possibles = [c for c,n in tailles.items() if n==maximum]
        if maximum>1 and len(possibles)>1:
            raise ValueError("Séparateur CSV ambigu. Vérifier les en-têtes.")
        separateur = possibles[0] if maximum>1 else ","
    try:
        lecteur = csv.reader(StringIO(texte),delimiter=separateur,strict=True)
        entetes = next((ligne for ligne in lecteur if ligne),[])
        noms = valider_entetes(entetes)
        for index, ligne in enumerate(lecteur,start=2):
            if ligne and len(ligne)!=len(noms):
                raise ValueError(f"Ligne CSV irrégulière ({index}) : vérifier séparateur et guillemets.")
            if index>LIGNES_MAX+1:
                raise ValueError("Limite de 100 000 lignes.")
    except csv.Error as erreur:
        raise ValueError("Guillemets CSV mal formés.") from erreur
    df = pd.read_csv(StringIO(texte),sep=separateur,dtype=str,
                     keep_default_na=False,nrows=LIGNES_MAX+1)
    df.columns = noms
    return df

def lire_excel(contenu,extension):
    if extension==".xlsx":
        with ZipFile(BytesIO(contenu)) as archive:
            infos = archive.infolist()
            if len(infos)>5000 or sum(i.file_size for i in infos)>DECOMPRESSE_MAX:
                raise ValueError("Classeur Excel décompressé trop volumineux.")
    # header=None évite la déduplication silencieuse des noms de colonnes de pandas.
    df = pd.read_excel(BytesIO(contenu),header=None,dtype=str,keep_default_na=False,
                       nrows=LIGNES_MAX+2)
    if df.empty:
        raise ValueError("Fichier Excel vide.")
    noms = valider_entetes(df.iloc[0])
    df = df.iloc[1:].reset_index(drop=True)
    df.columns = noms
    return df

def lire(nom, contenu):
    if len(contenu)>TAILLE_MAX:
        raise ValueError("Le fichier dépasse 20 Mo.")
    extension = Path(nom).suffix.lower()
    if extension==".csv":
        df = lire_csv(contenu)
    elif extension in {".xlsx",".xls"}:
        df = lire_excel(contenu,extension)
    else:
        raise ValueError("Formats acceptés : CSV, XLSX et XLS.")
    if df.empty or not len(df.columns):
        raise ValueError("Le fichier ne contient pas de données exploitables.")
    if len(df)>LIGNES_MAX or len(df.columns)>COLONNES_MAX:
        raise ValueError("Limite : 100 000 lignes et 100 colonnes.")
    return df
