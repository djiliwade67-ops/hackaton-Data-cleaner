"""Moteur EDA générique pour fichiers CSV et Excel. Dépendances : pandas, matplotlib."""
from pathlib import Path
import re
import pandas as pd
import matplotlib.pyplot as plt

DATE_RE = re.compile(r"^(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4})")


def charger_fichier(chemin, **kwargs):
    """Charge un CSV ou Excel ; les options supplémentaires sont transmises à Pandas."""
    extension = Path(chemin).suffix.lower()
    if extension in (".xlsx", ".xls"):
        return pd.read_excel(chemin, **kwargs)
    if extension == ".csv":
        options = {"sep": None, "engine": "python", "encoding": "utf-8-sig"}
        options.update(kwargs)
        try:
            return pd.read_csv(chemin, **options)
        except UnicodeDecodeError:
            options["encoding"] = "cp1252"
            return pd.read_csv(chemin, **options)
    raise ValueError("Format non pris en charge : utilisez un fichier CSV ou Excel.")


def _normaliser_nombre(valeur):
    """Convertit une valeur numérique textuelle sans deviner les formats ambigus."""
    if pd.isna(valeur):
        return float("nan")
    s = str(valeur).strip().replace("\u00a0", " ")
    if not s:
        return float("nan")
    pourcentage = s.endswith("%")
    s = re.sub(r"[€$£%\s]", "", s)
    # Avec point et virgule, le dernier séparateur est considéré décimal.
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        morceaux = s.split(",")
        if len(morceaux) == 2 and len(morceaux[1]) in (1, 2):
            s = s.replace(",", ".")
        elif len(morceaux) > 2 or (len(morceaux[-1]) == 3 and len(morceaux[0]) <= 3):
            return float("nan")  # ambigu : 1,250 peut être décimal ou millier
        else:
            s = s.replace(",", ".")
    elif s.count(".") > 1:
        morceaux = s.split(".")
        if all(len(x) == 3 for x in morceaux[1:]):
            s = "".join(morceaux)
        else:
            return float("nan")
    try:
        nombre = float(s)
        return nombre / 100 if pourcentage else nombre
    except ValueError:
        return float("nan")


def convertir_nombres(serie):
    return serie.map(_normaliser_nombre).astype(float)


def convertir_dates(serie):
    """Convertit les dates reconnues ; les valeurs non interprétables deviennent NaT."""
    texte = serie.astype("string").str.strip()
    non_vides = texte.dropna()
    if non_vides.empty:
        return pd.to_datetime(serie, errors="coerce")
    iso = non_vides.str.match(r"^\d{4}[-/]").mean() >= 0.8
    try:
        dates = pd.to_datetime(serie, format="mixed", dayfirst=not iso, errors="coerce", utc=True)
    except (TypeError, ValueError):  # anciennes versions de Pandas
        dates = pd.to_datetime(serie, dayfirst=not iso, errors="coerce", utc=True)
    try:
        return dates.dt.tz_convert(None)
    except (AttributeError, TypeError):
        return pd.to_datetime(dates, errors="coerce")


def _nom_mots(nom):
    nom = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(nom)).lower()
    return set(re.findall(r"[a-z]+|[0-9]+", nom))


def classer_colonne(serie, nom):
    """Retourne (classe, série convertie). Les cas douteux restent généraux."""
    valeurs = serie.dropna()
    if valeurs.empty:
        return "vides", serie.copy()
    if valeurs.nunique(dropna=True) <= 1:
        return "constantes", serie.copy()
    mots = _nom_mots(nom)
    id_mots = {"id", "code", "numero", "number", "phone", "telephone", "zip", "postal", "reference", "ref"}
    lat_mots, lon_mots = {"lat", "latitude"}, {"lon", "lng", "longitude"}
    if pd.api.types.is_datetime64_any_dtype(serie):
        return "dates", serie.copy()
    if pd.api.types.is_bool_dtype(serie):
        return "indicateurs", serie.astype("float64")
    if pd.api.types.is_numeric_dtype(serie):
        numerique = pd.to_numeric(serie, errors="coerce")
        v = numerique.dropna()
        if mots & id_mots:
            return "identifiants", serie.copy()
        if mots & lat_mots and v.between(-90, 90).all():
            return "geographiques", numerique
        if mots & lon_mots and v.between(-180, 180).all():
            return "geographiques", numerique
        if len(v) and v.between(1800, 2200).all() and (mots & {"year", "annee", "année"}):
            return "dates", pd.to_datetime(numerique.astype("Int64").astype("string"), format="%Y", errors="coerce")
        if set(v.unique()).issubset({0, 1}):
            return "indicateurs", numerique.astype(float)
        return "numeriques", numerique

    texte = valeurs.astype("string").str.strip()
    # Les identifiants textuels, notamment ceux commençant par zéro, restent intacts.
    if mots & id_mots or texte.str.match(r"^0\d+$").mean() >= 0.2:
        return "identifiants", serie.copy()
    if texte.str.match(DATE_RE).mean() >= 0.8:
        dates = convertir_dates(serie)
        if dates.notna().sum() / len(valeurs) >= 0.8:
            return "dates", dates
    bas = texte.str.lower()
    if set(bas.unique()).issubset({"oui", "non", "yes", "no", "true", "false", "0", "1"}):
        mapping = {"oui": 1, "yes": 1, "true": 1, "1": 1, "non": 0, "no": 0, "false": 0, "0": 0}
        return "indicateurs", serie.astype("string").str.strip().str.lower().map(mapping).astype(float)
    nombres = convertir_nombres(serie)
    if nombres.notna().sum() / len(valeurs) >= 0.9:
        return "numeriques", nombres
    if valeurs.nunique() <= min(50, max(10, len(valeurs) // 2)):
        return "categories", serie.copy()
    return "textuelles", serie.copy()


def preparer_donnees(df):
    propre = df.copy()
    classes = {t: [] for t in ("numeriques", "indicateurs", "categories", "textuelles", "dates", "identifiants", "geographiques", "constantes", "vides")}
    for col in df.columns:
        type_col, conversion = classer_colonne(df[col], col)
        propre[col] = conversion
        classes[type_col].append(col)
    return propre, classes


def detecter_colonnes(df):
    return preparer_donnees(df)[1]


def analyser_donnees(df):
    if df is None or df.empty:
        return {"erreur": "Le jeu de données est vide."}
    propre, classes = preparer_donnees(df)
    manquantes = df.isna().sum()
    taux = float(df.isna().to_numpy().mean() * 100) if df.size else 0.0
    doublons = int(df.duplicated().sum())
    inutilisables = len(classes["vides"]) + len(classes["constantes"])
    alertes = []
    if taux >= 20: alertes.append("Proportion importante de valeurs manquantes.")
    if doublons: alertes.append("Des lignes dupliquées sont présentes.")
    if inutilisables: alertes.append("Certaines colonnes sont vides ou constantes.")
    if not alertes: alertes.append("Aucun problème majeur détecté par les contrôles simples.")
    return {"nombre_lignes": len(df), "nombre_colonnes": len(df.columns), "colonnes": list(df.columns),
            "types_originaux": df.dtypes.astype(str).to_dict(), "classification": classes,
            "valeurs_manquantes": manquantes.astype(int).to_dict(),
            "pourcentage_manquantes": (manquantes / len(df) * 100).round(2).to_dict(),
            "doublons": doublons, "colonnes_constantes": classes["constantes"],
            "colonnes_vides": classes["vides"], "taux_manquantes_global": round(taux, 2), "alertes": alertes}


def statistiques_descriptives(df):
    propre, classes = preparer_donnees(df)
    resultat = {}
    nums = classes["numeriques"]
    if nums:
        d = propre[nums].describe().T
        d["mediane"] = propre[nums].median()
        d["etendue"] = d["max"] - d["min"]
        d["variance"] = propre[nums].var()
        resultat["numeriques"] = d.round(3).to_dict("index")
    resultat["categories"] = {}
    for col in classes["categories"]:
        frequences = propre[col].value_counts(dropna=False).head(15)
        resultat["categories"][col] = {"nombre_categories": int(propre[col].nunique()),
            "effectifs_top15": frequences.astype(int).to_dict(),
            "frequences_top15": (frequences / len(propre)).round(4).to_dict()}
    return resultat or {"message": "Aucune variable statistique exploitable."}


def analyser_colonne(df, colonne):
    if colonne not in df.columns: raise KeyError(f"Colonne inconnue : {colonne}")
    propre, classes = preparer_donnees(df)
    type_col = next(t for t, cols in classes.items() if colonne in cols)
    s = propre[colonne]
    return {"type": type_col, "manquantes": int(s.isna().sum()), "valeurs_distinctes": int(s.nunique()),
            "resume": s.describe().to_dict() if type_col not in ("textuelles", "identifiants", "vides") else s.astype("string").describe().to_dict()}


def analyser_categories(df, colonne, mesure=None, limite=15):
    propre, classes = preparer_donnees(df)
    if colonne not in classes["categories"]: raise ValueError("La colonne doit être catégorielle.")
    if mesure is None:
        return propre[colonne].value_counts(dropna=False).head(limite).astype(int).to_dict()
    if mesure not in classes["numeriques"] + classes["indicateurs"]: raise ValueError("La mesure doit être numérique.")
    return propre.groupby(colonne, dropna=False)[mesure].agg(["count", "mean", "median", "sum"]).sort_values("count", ascending=False).head(limite).round(3).to_dict("index")


def analyser_correlations(df, seuil=0.7, minimum=3):
    propre, classes = preparer_donnees(df)
    cols = classes["numeriques"] + classes["indicateurs"]
    cols = [c for c in cols if propre[c].nunique() > 1 and propre[c].notna().sum() >= minimum]
    if len(cols) < 2: return {"message": "Deux variables numériques non constantes avec assez de données sont nécessaires."}
    corr = propre[cols].corr(min_periods=minimum)
    fortes = [{"variable_1": a, "variable_2": b, "correlation": round(float(corr.loc[a, b]), 4),
               "sens": "positive" if corr.loc[a, b] > 0 else "negative"}
              for i, a in enumerate(cols) for b in cols[i+1:] if pd.notna(corr.loc[a, b]) and abs(corr.loc[a, b]) >= seuil]
    redondances = [r for r in fortes if abs(r["correlation"]) >= 0.999]
    return {"matrice": corr.round(4).to_dict(), "relations_fortes": fortes,
            "redondances_possibles": redondances,
            "interpretation": "Une corrélation décrit une association, pas une causalité. Une corrélation presque parfaite peut signaler deux colonnes redondantes ou calculées l'une à partir de l'autre."}


def detecter_anomalies(df, minimum_groupe=10):
    """Repère les valeurs atypiques par groupe homogène si possible, sinon globalement."""
    propre, classes = preparer_donnees(df)
    mots_prix = {"price", "prix", "usdprice"}
    colonnes_groupe = classes["categories"] + classes["textuelles"]
    groupes_prix = [c for c in colonnes_groupe
                    if 2 <= propre[c].nunique() <= 500
                    and _nom_mots(c) & {"unit", "unite", "commodity", "produit", "product"}]
    resultats = {}

    for col in classes["numeriques"]:
        groupes = groupes_prix[:2] if _nom_mots(col) & mots_prix else []
        donnees = propre[[col] + groupes].dropna(subset=[col])
        if len(donnees) < minimum_groupe:
            continue

        tests = []
        if groupes:
            for _, bloc in donnees.groupby(groupes, dropna=False):
                valeurs = bloc[col]
                if len(valeurs) < minimum_groupe:
                    continue
                q1, q3 = valeurs.quantile([.25, .75])
                iqr = q3 - q1
                if pd.notna(iqr) and iqr > 0:
                    bas, haut = q1 - 1.5 * iqr, q3 + 1.5 * iqr
                    atypiques = bloc[(valeurs < bas) | (valeurs > haut)].copy()
                    if not atypiques.empty:
                        atypiques["borne_basse"], atypiques["borne_haute"] = bas, haut
                        tests.append(atypiques)

        comparaison = "par " + " + ".join(groupes) if tests and groupes else "globale"
        if not tests:
            q1, q3 = donnees[col].quantile([.25, .75])
            iqr = q3 - q1
            if pd.isna(iqr) or iqr <= 0:
                continue
            bas, haut = q1 - 1.5 * iqr, q3 + 1.5 * iqr
            atypiques = donnees[(donnees[col] < bas) | (donnees[col] > haut)].copy()
            atypiques["borne_basse"], atypiques["borne_haute"] = bas, haut
            tests = [atypiques]
            comparaison = "globale"

        exemples = pd.concat(tests).sort_values(col, ascending=False).head(5)
        nombre = sum(len(t) for t in tests)
        resultats[col] = {
            "methode": "IQR (Q1 - 1,5 × IQR ; Q3 + 1,5 × IQR)",
            "comparaison_par": comparaison, "nombre": int(nombre),
            "pourcentage": round(nombre / len(donnees) * 100, 2),
            "exemples": exemples.to_dict("records"),
            "remarque": "Valeurs à vérifier, pas nécessairement erronées. Aucune donnée n'est supprimée."
        }
    return resultats


def analyser_temps(df, colonne_date, mesure=None, frequence="M"):
    propre, classes = preparer_donnees(df)
    if colonne_date not in classes["dates"]: raise ValueError("La colonne doit être reconnue comme date.")
    if mesure is not None and mesure not in classes["numeriques"] + classes["indicateurs"]: raise ValueError("Mesure non numérique.")
    donnees = propre.dropna(subset=[colonne_date]).copy()
    if donnees.empty: return {}
    periode = donnees[colonne_date].dt.to_period(frequence).astype(str)
    if mesure is None: return periode.value_counts().sort_index().astype(int).to_dict()
    return donnees.groupby(periode)[mesure].agg(["count", "mean", "sum"]).round(3).to_dict("index")


def comparer_donnees(df_avant, df_apres):
    return {nom: {"lignes": len(df), "colonnes": len(df.columns), "manquantes": int(df.isna().sum().sum()),
                  "doublons": int(df.duplicated().sum())} for nom, df in (("avant", df_avant), ("apres", df_apres))}


def proposer_analyses(df):
    propre, classes = preparer_donnees(df)
    idees = []
    if classes["numeriques"]: idees.extend(f"Étudier la distribution de '{c}'." for c in classes["numeriques"][:5])
    if classes["categories"]:
        idees.extend(f"Étudier la répartition de '{c}'." for c in classes["categories"][:5])
    for cat in classes["categories"][:3]:
        for num in classes["numeriques"][:3]: idees.append(f"Comparer '{num}' selon '{cat}'.")
    if len(classes["numeriques"] + classes["indicateurs"]) >= 2: idees.append("Examiner les corrélations entre mesures numériques.")
    for date in classes["dates"][:2]:
        idees.append(f"Étudier le nombre d'observations par période pour '{date}'.")
        if classes["numeriques"]: idees.append(f"Étudier l'évolution de '{classes['numeriques'][0]}' selon '{date}'.")
    if len(classes["geographiques"]) >= 2: idees.append("Explorer la répartition des observations selon les coordonnées géographiques.")
    if classes["indicateurs"]: idees.append("Étudier la proportion de chaque indicateur binaire.")
    return list(dict.fromkeys(idees))


def creer_graphique(df, colonne, mesure=None, type_graphique=None):
    propre, classes = preparer_donnees(df)
    if colonne not in propre: raise KeyError(f"Colonne inconnue : {colonne}")
    fig, ax = plt.subplots(figsize=(9, 5))
    if colonne in classes["dates"]:
        donnees = propre.dropna(subset=[colonne]).copy().set_index(colonne).sort_index()
        if mesure and mesure in donnees:
            donnees[mesure].resample("ME" if tuple(map(int, pd.__version__.split(".")[:2])) >= (2, 2) else "M").mean().plot(ax=ax)
            ax.set_ylabel(mesure)
        else: donnees.resample("ME" if tuple(map(int, pd.__version__.split(".")[:2])) >= (2, 2) else "M").size().plot(ax=ax)
        ax.set_xlabel(colonne)
    elif colonne in classes["geographiques"] and len(classes["geographiques"]) >= 2:
        a, b = classes["geographiques"][:2]
        lat = next((c for c in classes["geographiques"] if _nom_mots(c) & {"lat", "latitude"}), a)
        lon = b if lat == a else a
        propre.plot.scatter(x=lon, y=lat, ax=ax, alpha=0.6)
        ax.set_xlabel(lon); ax.set_ylabel(lat)
    elif colonne in classes["numeriques"]:
        if mesure and mesure in classes["numeriques"]:
            propre.plot.scatter(x=colonne, y=mesure, ax=ax, alpha=0.6)
        else: propre[colonne].dropna().plot.hist(bins=30, ax=ax)
        ax.set_xlabel(colonne)
    elif colonne in classes["categories"]:
        if mesure and mesure in classes["numeriques"] + classes["indicateurs"]:
            donnees = propre.groupby(colonne)[mesure].median().sort_values(ascending=False).head(15)
            donnees.plot.bar(ax=ax); ax.set_ylabel(f"Médiane de {mesure}")
        else: propre[colonne].value_counts().head(15).sort_values().plot.barh(ax=ax)
        ax.set_xlabel(colonne)
    else:
        plt.close(fig)
        raise ValueError("Graphique non proposé pour cette colonne (texte libre, identifiant ou colonne inutilisable).")
    ax.set_title(f"{mesure} selon {colonne}" if mesure else f"Distribution de {colonne}")
    fig.tight_layout()
    return fig


def rapport_automatique(df):
    if df is None or df.empty: return {"erreur": "Le jeu de données est vide."}
    propre, classes = preparer_donnees(df)
    return {"diagnostic": analyser_donnees(df), "statistiques": statistiques_descriptives(df),
        "categories": {c: analyser_categories(df, c) for c in classes["categories"][:5]},
        "correlations": analyser_correlations(df), "anomalies": detecter_anomalies(df),
        "temps": {d: analyser_temps(df, d, frequence="Y") for d in classes["dates"][:2]},
        "analyses_proposees": proposer_analyses(df),
        "limites": ["Les types sont inférés automatiquement et doivent être vérifiés.",
                    "Les corrélations ne prouvent pas une causalité ; les redondances signalées restent à vérifier.",
                    "Les anomalies de prix sont comparées par unité et produit lorsque les groupes sont assez grands.",
                    "Les valeurs atypiques sont signalées, jamais supprimées automatiquement."]}

def repondre_question(df, question):
    """Calcule des réponses chiffrées sans modifier le tableau, dont les ventes en FCFA."""
    import unicodedata

    if not isinstance(df, pd.DataFrame):
        raise TypeError("df doit être un DataFrame pandas.")
    if df.empty:
        return {"message": "Le tableau est vide."}

    def normaliser(texte):
        valeur = unicodedata.normalize("NFKD", str(texte).lower())
        valeur = "".join(c for c in valeur if not unicodedata.combining(c))
        return re.sub(r"[^a-z0-9]+", " ", valeur).strip()

    def convertir_montant(valeur):
        if pd.isna(valeur):
            return float("nan")
        texte = str(valeur).strip().replace(" ", " ")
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
                if all(len(m) == 3 for m in morceaux[1:]):
                    texte = "".join(morceaux)
                else:
                    return float("nan")
            elif len(morceaux) == 2:
                # FCFA utilise couramment le séparateur de milliers.
                if len(morceaux[1]) == 3:
                    texte = "".join(morceaux)
                else:
                    texte = texte.replace(separateur, ".")
        try:
            return float(texte)
        except ValueError:
            return float("nan")

    colonnes = list(df.columns)
    noms = {col: normaliser(col) for col in colonnes}
    colonnes_montant = [
        col for col in colonnes
        if any(mot in noms[col] for mot in ("montant", "amount", "chiffre affaires", "revenue", "vente", "prix"))
    ]
    colonnes_montant.sort(
        key=lambda col: (("montant" in noms[col] and "total" in noms[col]), "montant" in noms[col]),
        reverse=True,
    )

    q = normaliser(question)
    demande_stats = any(mot in q for mot in (
        "statistique", "statistiques", "resume", "resumer", "description",
        "moyenne", "ecart type", "min", "maximum", "mediane"
    ))
    if demande_stats:
        statistiques = {}
        colonnes_exclues = ("id", "code", "telephone", "phone", "date", "reference")
        for col in df.columns:
            nom = normaliser(col)
            if any(mot in nom for mot in colonnes_exclues):
                continue
            if not (pd.api.types.is_numeric_dtype(df[col]) or col in colonnes_montant):
                continue
            valeurs = df[col].map(convertir_montant).dropna()
            if valeurs.empty:
                continue
            statistiques[str(col)] = {
                "effectif": int(valeurs.count()),
                "valeurs_manquantes_ou_ambigues": int(df[col].map(convertir_montant).isna().sum()),
                "moyenne": round(float(valeurs.mean()), 2),
                "ecart_type": round(float(valeurs.std()), 2) if valeurs.count() > 1 else None,
                "minimum": round(float(valeurs.min()), 2),
                "mediane": round(float(valeurs.median()), 2),
                "maximum": round(float(valeurs.max()), 2),
                "total": round(float(valeurs.sum()), 2),
                "unite": "FCFA" if col in colonnes_montant else None,
            }
        return {
            "nombre_lignes": int(len(df)),
            "statistiques": statistiques,
            "note": "Les statistiques utilisent les valeurs numériques interprétables; les cellules manquantes ou ambiguës sont exclues.",
        }

    demande_ventes = any(mot in q for mot in ("vente", "ventes", "chiffre affaires", "chiffre d affaires", "montant total"))
    demande_total = any(mot in q for mot in ("total", "somme", "chiffre affaires", "chiffre d affaires", "revenu"))
    demande_moyenne = any(mot in q for mot in ("moyenne", "moyen"))
    demande_comptage = any(mot in q for mot in ("nombre", "combien", "effectif"))
    date_col = next(
        (col for col in df.columns if "date" in noms[col]),
        next((col for col in df.columns if pd.api.types.is_datetime64_any_dtype(df[col])), None),
    )

    # Regroupement temporel générique : même outil, période choisie selon la question.
    periode = None
    if any(mot in q for mot in ("mois", "mensuel", "mensuellement")):
        periode = "M"
    elif any(mot in q for mot in ("annee", "annuel", "annuellement")):
        periode = "Y"
    elif any(mot in q for mot in ("trimestre", "trimestriel")):
        periode = "Q"
    if demande_ventes and periode and date_col and colonnes_montant:
        formats_date = (
            "%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d",
            "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y",
            "%d/%m/%y", "%d-%m-%y",
        )
        def lire_date(valeur):
            if pd.isna(valeur):
                return pd.NaT
            if isinstance(valeur, pd.Timestamp):
                return valeur
            texte = str(valeur).strip()
            for format_date in formats_date:
                resultat = pd.to_datetime(texte, format=format_date, errors="coerce")
                if pd.notna(resultat):
                    return resultat
            return pd.to_datetime(texte, dayfirst=True, errors="coerce")

        dates = pd.to_datetime(df[date_col].map(lire_date), errors="coerce")
        montants = df[colonnes_montant[0]].map(convertir_montant)
        donnees = pd.DataFrame({
            "periode": dates.dt.to_period(periode),
            "montant": montants,
            "categorie": df.iloc[:, 0].astype(str),
        })
        demande_groupe = any(mot in q for mot in ("par", "selon", "chaque"))
        colonne_groupe = next(
            (col for col in colonnes
             if col != date_col and col not in colonnes_montant
             and noms[col] and f" {noms[col]} " in f" {q} "),
            None,
        ) if demande_groupe else None

        if colonne_groupe:
            donnees["categorie"] = df[colonne_groupe].fillna("Valeur manquante").astype(str)
            donnees = donnees.dropna(subset=["periode"])
            periodes = pd.period_range(donnees["periode"].min(), donnees["periode"].max(), freq=periode)
            par_categorie = {}
            progressions = []
            for categorie in donnees["categorie"].drop_duplicates():
                sous = donnees[donnees["categorie"] == categorie]
                totaux_categorie = {}
                for p in periodes:
                    lignes = sous[sous["periode"] == p]
                    if lignes.empty:
                        valeur = 0.0
                    elif lignes["montant"].notna().any():
                        valeur = float(lignes["montant"].sum())
                    else:
                        valeur = None
                    totaux_categorie[str(p)] = round(valeur, 2) if valeur is not None else None

                par_categorie[str(categorie)] = totaux_categorie
                for precedent, courant in zip(list(periodes)[:-1], list(periodes)[1:]):
                    avant = totaux_categorie[str(precedent)]
                    apres = totaux_categorie[str(courant)]
                    if avant is not None and apres is not None and apres > avant:
                        hausse = round(apres - avant, 2)
                        pourcentage = round(hausse / avant * 100, 2) if avant > 0 else None
                        progressions.append({
                            "produit": str(categorie),
                            "de": str(precedent),
                            "a": str(courant),
                            "hausse_fcfa": hausse,
                            "hausse_pourcentage": pourcentage,
                        })

            progressions.sort(key=lambda x: x["hausse_fcfa"], reverse=True)
            return {
                "calcul": f"totaux de ventes par {colonne_groupe} et par période",
                "colonne_date": str(date_col),
                "colonne_montant": str(colonnes_montant[0]),
                "devise": "FCFA",
                "totaux_par_groupe_et_periode": par_categorie,
                "plus_forte_progression": progressions[0] if progressions else None,
                "progressions_positives": progressions,
                "montants_manquants_ou_ambigus": int(montants.isna().sum()),
                "note": "Les périodes sans ligne de vente valent zéro. Les montants manquants dans une période existante restent non calculés.",
            }

        groupe = donnees.dropna(subset=["periode"]).groupby("periode")["montant"]
        totaux = groupe.sum(min_count=1).dropna().sort_index()
        effectifs = groupe.count().reindex(totaux.index)
        return {
            "calcul": f"total des ventes par période ({periode})",
            "colonne_date": str(date_col),
            "colonne_montant": str(colonnes_montant[0]),
            "totaux_par_periode": {str(k): round(float(v), 2) for k, v in totaux.items()},
            "ventes_par_periode": {str(k): int(v) for k, v in effectifs.items()},
            "devise": "FCFA",
            "montants_manquants_ou_ambigus": int(montants.isna().sum()),
            "note": "Les totaux excluent les montants manquants ou ambigus.",
        }

    # Regroupement par catégorie si la question nomme une colonne.
    colonne_groupe = next(
        (col for col in colonnes if col != colonnes_montant[0] and
         noms[col] and f" {noms[col]} " in f" {q} "),
        None,
    ) if colonnes_montant else None
    if demande_ventes and colonne_groupe and any(mot in q for mot in ("par", "selon", "chaque")) and colonnes_montant:
        montants = df[colonnes_montant[0]].map(convertir_montant)
        donnees = pd.DataFrame({
            "groupe": df[colonne_groupe].fillna("Valeur manquante").astype(str),
            "montant": montants,
        })
        regroupement = donnees.groupby("groupe")["montant"]
        if demande_comptage and not demande_total and not demande_moyenne:
            resultat = regroupement.count()
            cle = "ventes_par_groupe"
        elif demande_moyenne:
            resultat = regroupement.mean()
            cle = "moyenne_par_groupe_fcfa"
        else:
            resultat = regroupement.sum(min_count=1)
            cle = "totaux_par_groupe_fcfa"
        return {
            "calcul": f"{cle} selon {colonne_groupe}",
            "colonne_groupe": str(colonne_groupe),
            cle: {str(k): round(float(v), 2) for k, v in resultat.dropna().sort_values(ascending=False).items()},
            "devise": "FCFA" if cle != "ventes_par_groupe" else None,
        }

    if demande_ventes and colonnes_montant:
        col = colonnes_montant[0]
        valeurs = df[col].map(convertir_montant)
        valides = valeurs.dropna()
        return {
            "nombre_ventes": int(len(df)),
            "montant_total_fcfa": round(float(valides.sum()), 2) if not valides.empty else None,
            "montants_comptabilises": int(valides.count()),
            "montants_manquants_ou_ambigus": int(valeurs.isna().sum()),
            "colonne_montant": str(col),
            "note": "Le total additionne les montants interprétables; les montants manquants ou ambigus ne sont pas inventés.",
        }

    colonnes_citees = [
        col for col in colonnes
        if noms[col] and f" {noms[col]} " in f" {q} "
    ]
    col_mesure = next((col for col in colonnes_citees if col in colonnes_montant), None)
    if col_mesure is None:
        col_mesure = next((col for col in colonnes_citees if any(
            mot in noms[col] for mot in ("quantite", "montant", "prix", "total", "vente")
        )), None)

    if col_mesure is None and colonnes_montant:
        col_mesure = colonnes_montant[0]
    if col_mesure is not None:
        valeurs = df[col_mesure].map(convertir_montant).dropna()
        if valeurs.empty:
            return {"message": f"Aucune valeur numérique exploitable dans {col_mesure}."}
        if any(mot in q for mot in ("moyenne", "moyen")):
            resultat, calcul = float(valeurs.mean()), "moyenne"
        elif any(mot in q for mot in ("maximum", "max", "plus eleve", "plus grand")):
            resultat, calcul = float(valeurs.max()), "maximum"
        elif any(mot in q for mot in ("minimum", "min", "plus faible", "plus petit")):
            resultat, calcul = float(valeurs.min()), "minimum"
        else:
            resultat, calcul = float(valeurs.sum()), "total"
        return {
            "calcul": calcul, "colonne": str(col_mesure),
            "resultat": round(resultat, 2),
            "unite": "FCFA" if col_mesure in colonnes_montant else None,
            "valeurs_manquantes": int(df[col_mesure].map(convertir_montant).isna().sum()),
        }

    return {
        "message": "Je n'ai pas reconnu le calcul. Précise le nom d'une colonne ou demande le nombre de ventes et leur montant total.",
        "colonnes_disponibles": [str(col) for col in colonnes],
    }

