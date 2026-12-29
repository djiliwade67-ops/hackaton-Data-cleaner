"""Catalogue hybride déterministe des graphiques valides selon les données réelles.

Ce module analyse le schéma, le profil statistique et la carte sémantique d'un jeu de
données (tabulaire, texte/PDF/OCR ou mixte), exclut les identifiants techniques, signale
les colonnes sales/ambiguës, et produit :
- une matrice stricte des types de graphiques autorisés par catégorie de données ;
- une liste classée de graphiques recommandés (types valides, colonnes compatibles,
  agrégation appropriée et justification métier concise).

L'agent LLM doit ensuite choisir uniquement parmi les options valides de ce catalogue.
"""

from __future__ import annotations

import re
from typing import Any


_ID_NAME_RE = re.compile(
    r"^(id|uuid|guid|code|reference|ref|index|row_?id|pk|sku)(_|$)|(_id|_uuid|_guid|_pk)$",
    re.IGNORECASE,
)
_MONEY_HINT_RE = re.compile(
    r"amount|montant|revenue|sales|chiffre|turnover|cost|cout|profit|budget|depense|expense|income|revenu|"
    r"price|prix|loyer|rent|salary|salaire|valeur|valuation|worth|fare|tarif",
    re.IGNORECASE,
)
_MEDIAN_HINT_RE = re.compile(
    r"price|prix|loyer|rent|salary|salaire|valeur|valuation|worth|income|revenu|fare|tarif",
    re.IGNORECASE,
)
_ADDITIVE_HINT_RE = re.compile(
    r"amount|montant|revenue|sales|chiffre|turnover|qty|quantit|count|nombre|nb_|volume|units|unites|"
    r"cost|cout|profit|budget|depense|expense|income|revenu|total|sum|somme|population|pop",
    re.IGNORECASE,
)
_INTENSIVE_HINT_RE = re.compile(
    r"length|longueur|width|largeur|height|hauteur|depth|profondeur|weight|poids|mass|masse|"
    r"size|taille|sepal|petal|age|score|rating|note|grade|temp|temperature|rate|taux|ratio|"
    r"pct|percent|pourcent|speed|vitesse|distance|duration|duree|unit_?price|prix_?unitaire|"
    r"lat(itude)?|lon(g|gitude)?|lng|bmi|imc|ph|density|densite",
    re.IGNORECASE,
)
_GEO_CAT_HINT_RE = re.compile(
    r"state|etat|état|ville|town|city|region|région|country|pays|district|quartier|neighborhood|zone|canal|channel",
    re.IGNORECASE,
)
_DATE_HINT_RE = re.compile(r"date|year|annee|année|month|mois|day|jour|timestamp|created_at|updated_at", re.IGNORECASE)
_TEXT_COL_HINT_RE = re.compile(r"^(ligne|line|texte|text|content|contenu|message|comment|description|notes|body|paragraphe|paragraph|ocr)$", re.IGNORECASE)
_GEO_LAT_RE = re.compile(r"^lat(itude)?$", re.IGNORECASE)
_GEO_LON_RE = re.compile(r"^lon(g|gitude)?$|^lng$", re.IGNORECASE)


ALLOWED_BY_DATA_TYPE: dict[str, list[dict[str, str]]] = {
    "single_category_low": [
        {"chart_type": "donut", "label": "Anneau (donut)"},
        {"chart_type": "pie", "label": "Camembert (pie)"},
        {"chart_type": "bar", "label": "Barres verticales"},
    ],
    "single_category_high": [
        {"chart_type": "hbar", "label": "Barres horizontales triées (Top 10)"},
    ],
    "single_numeric": [
        {"chart_type": "histogram", "label": "Histogramme + KDE (moyenne/médiane)"},
        {"chart_type": "boxplot", "label": "Boîte à moustaches (outliers)"},
    ],
    "category_plus_numeric": [
        {"chart_type": "bar", "label": "Barres verticales"},
        {"chart_type": "hbar", "label": "Barres horizontales triées"},
        {"chart_type": "boxplot", "label": "Boxplot par catégorie"},
        {"chart_type": "violin", "label": "Violinplot par catégorie"},
    ],
    "two_numerics": [
        {"chart_type": "scatter", "label": "Nuage de points"},
        {"chart_type": "regplot", "label": "Nuage de points avec régression"},
    ],
    "multi_numerics": [
        {"chart_type": "corr_heatmap", "label": "Matrice de corrélation (heatmap triangulaire)"},
    ],
    "date_plus_numeric": [
        {"chart_type": "line", "label": "Courbe temporelle"},
        {"chart_type": "area", "label": "Aire temporelle"},
    ],
    "two_categories": [
        {"chart_type": "grouped_bar", "label": "Barres groupées"},
        {"chart_type": "heatmap", "label": "Tableau croisé (heatmap)"},
    ],
    "geo_coordinates": [
        {"chart_type": "scatter", "label": "Carte de dispersion géographique (lat/lon)"},
    ],
    "text_document": [
        {"chart_type": "word_freq_barh", "label": "Barres horizontales des mots fréquents"},
        {"chart_type": "line_length_hist", "label": "Histogramme des longueurs de lignes / phrases"},
    ],
}


def _is_identifier(name: str, role: str | None, distinct_count: int, row_count: int) -> bool:
    if role == "identifier":
        return True
    normalized_name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name)
    if _ID_NAME_RE.search(normalized_name) or re.search(
        r"(^|_)(dis_no|disaster_no|event_id|serial|sequence|seq)($|_)", normalized_name, re.IGNORECASE
    ):
        return True
    # Heuristique prudente : unicité presque totale sur des chaînes/entiers techniques
    if row_count >= 20 and distinct_count >= int(row_count * 0.98) and re.search(r"num|key|cle|hash|token|mail|email|tel|phone", name, re.IGNORECASE):
        return True
    return False


def _is_additive(name: str) -> bool:
    if _INTENSIVE_HINT_RE.search(name):
        return False
    return bool(_ADDITIVE_HINT_RE.search(name))


def _is_text_document_column(name: str, physical_type: str, stats: dict[str, Any], row_count: int) -> bool:
    if physical_type != "string":
        return False
    if _TEXT_COL_HINT_RE.search(name):
        return True
    # Heuristique sur les valeurs textuelles longues / quasi uniques
    distinct = int(stats.get("distinct_count") or 0)
    avg_len = float(stats.get("avg_length") or stats.get("mean_length") or 0.0)
    if avg_len >= 40:
        return True
    if row_count >= 5 and distinct >= int(row_count * 0.9):
        top_values = stats.get("top_values") or []
        if top_values:
            sample_vals = [str(v.get("value", "")) for v in top_values[:5] if isinstance(v, dict)]
            if sample_vals and sum(len(s) for s in sample_vals) / len(sample_vals) >= 35:
                return True
    return False


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def build_chart_catalog(inspection: dict[str, Any] | None) -> dict[str, Any]:
    """Construit le catalogue déterministe de graphiques valides pour un dataset inspecté."""
    if not isinstance(inspection, dict):
        return {
            "dataset_kind": "tabular",
            "excluded_identifiers": [],
            "quality_warnings": [],
            "detected_columns": {
                "numeric": [],
                "categorical_low": [],
                "categorical_high": [],
                "time": [],
                "text": [],
                "geo": [],
            },
            "recommended_charts": [],
            "allowed_by_data_type": ALLOWED_BY_DATA_TYPE,
        }

    schema = inspection.get("schema") if isinstance(inspection.get("schema"), list) else []
    profile = inspection.get("profile") if isinstance(inspection.get("profile"), dict) else {}
    semantic_map = inspection.get("semantic_map") if isinstance(inspection.get("semantic_map"), dict) else {}
    ref = inspection.get("ref") if isinstance(inspection.get("ref"), dict) else {}
    row_count = int(ref.get("row_count") or inspection.get("row_count") or 0)
    source_name = str(ref.get("filename") or ref.get("name") or inspection.get("name") or "").lower()

    excluded_identifiers: list[str] = []
    excluded_sensitive: list[str] = []
    quality_warnings: list[dict[str, str]] = []
    numeric_cols: list[str] = []
    cat_low_cols: list[str] = []
    cat_high_cols: list[str] = []
    time_cols: list[str] = []
    text_cols: list[str] = []
    geo_lat: str | None = None
    geo_lon: str | None = None

    for col in schema:
        if not isinstance(col, dict):
            continue
        name = str(col.get("name") or "").strip()
        if not name:
            continue
        physical = str(col.get("physical_type") or "string").lower()
        meta = semantic_map.get(name) if isinstance(semantic_map.get(name), dict) else {}
        role = str(meta.get("role") or "").lower() or None
        stats = profile.get(name) if isinstance(profile.get(name), dict) else {}
        distinct = int(stats.get("distinct_count") or 0)
        missing_count = int(stats.get("missing_count") or stats.get("null_count") or 0)
        missing_pct = _safe_float(
            stats.get("missing_pct"),
            (missing_count / row_count * 100.0) if row_count > 0 else 0.0,
        )
        invalid_count = int(stats.get("invalid_count") or stats.get("coerced_nulls") or 0)

        if role == "sensitive":
            excluded_sensitive.append(name)
            continue

        # Alertes qualité déterministes (sans inventer de chiffres)
        if missing_pct >= 25.0:
            quality_warnings.append({
                "column": name,
                "kind": "missing_high",
                "message": f"{name} contient {missing_pct:.1f}% de valeurs manquantes.",
            })
        if invalid_count > 0:
            quality_warnings.append({
                "column": name,
                "kind": "invalid_values",
                "message": f"{name} présente {invalid_count} valeur(s) invalide(s) ou de type mixte.",
            })
        if physical == "string" and _MONEY_HINT_RE.search(name):
            quality_warnings.append({
                "column": name,
                "kind": "mixed_numeric_text",
                "message": f"{name} semble numérique/monétaire mais est stockée en texte (nettoyage/conversion recommandé).",
            })
        if physical == "string" and re.search(r"prix|price|quantit|qty|montant|amount", name, re.IGNORECASE) and not _MONEY_HINT_RE.search(name):
            quality_warnings.append({
                "column": name,
                "kind": "mixed_numeric_text",
                "message": f"{name} semble numérique mais est stockée en texte (vérifier les unités ou valeurs non numériques).",
            })

        if _is_identifier(name, role, distinct, row_count):
            excluded_identifiers.append(name)
            continue

        if _GEO_LAT_RE.match(name):
            geo_lat = name
        elif _GEO_LON_RE.match(name):
            geo_lon = name

        is_time = role == "time" or physical == "datetime" or bool(_DATE_HINT_RE.search(name) and physical in {"datetime", "string"})
        if is_time and role != "measure":
            time_cols.append(name)
            continue

        if physical in {"integer", "number", "float", "double", "decimal"} and role != "time":
            numeric_cols.append(name)
            continue

        if _is_text_document_column(name, physical, stats, row_count):
            text_cols.append(name)
            continue

        if physical in {"string", "boolean", "bool"} and distinct > 0:
            if distinct <= 6:
                cat_low_cols.append(name)
            else:
                cat_high_cols.append(name)

    geo_pair = [geo_lat, geo_lon] if geo_lat and geo_lon else []
    is_doc_ext = source_name.endswith((".txt", ".pdf", ".png", ".jpg", ".jpeg", ".webp"))
    has_only_text = bool(text_cols) and not numeric_cols and not cat_low_cols and not cat_high_cols
    if has_only_text or (is_doc_ext and bool(text_cols) and not numeric_cols):
        dataset_kind = "text_document"
    elif text_cols and (numeric_cols or cat_low_cols or cat_high_cols):
        dataset_kind = "mixed"
    else:
        dataset_kind = "tabular"

    recommended: list[dict[str, Any]] = []
    chart_idx = 1

    def add_rec(
        chart_type: str,
        category: str,
        columns: list[str],
        aggregation: str,
        reason: str,
    ) -> None:
        nonlocal chart_idx
        recommended.append({
            "id": f"rec_{chart_idx}",
            "chart_type": chart_type,
            "category": category,
            "columns": columns,
            "aggregation": aggregation,
            "reason": reason,
        })
        chart_idx += 1

    def missing_fraction(name: str) -> float:
        stats = profile.get(name) if isinstance(profile.get(name), dict) else {}
        if stats.get("missing_fraction") is not None:
            return max(0.0, min(1.0, _safe_float(stats.get("missing_fraction"))))
        if row_count > 0:
            missing = stats.get("missing_count", stats.get("missing", 0))
            return max(0.0, min(1.0, _safe_float(missing) / row_count))
        return 0.0

    # Priorité 1 : Document texte / PDF / OCR
    if dataset_kind in {"text_document", "mixed"} and text_cols:
        txt_col = text_cols[0]
        add_rec(
            "word_freq_barh",
            "text_document",
            [txt_col],
            "count",
            f"Fréquence des mots principaux dans la colonne textuelle « {txt_col} » (hors mots vides).",
        )
        add_rec(
            "line_length_hist",
            "text_document",
            [txt_col],
            "count",
            f"Distribution de la longueur des lignes/entrées de « {txt_col} ».",
        )

    # Priorité 2 : Sélection de la mesure principale (hors ID)
    non_geo_numeric = [c for c in numeric_cols if c not in geo_pair]
    semantic_measures = [c for c in non_geo_numeric
                         if str((semantic_map.get(c) or {}).get("role") or "").lower() == "measure"]
    semantic_measures.sort(key=missing_fraction)
    reliable_money = [c for c in non_geo_numeric
                      if _MONEY_HINT_RE.search(c) and missing_fraction(c) <= 0.15]
    primary_measure = (semantic_measures[0] if semantic_measures else
                       reliable_money[0] if reliable_money else
                       min(non_geo_numeric, key=missing_fraction) if non_geo_numeric else None)
    if not primary_measure:
        primary_agg = "count"
    elif _MEDIAN_HINT_RE.search(primary_measure):
        primary_agg = "median"
    elif _is_additive(primary_measure):
        primary_agg = "sum"
    else:
        primary_agg = "mean"

    # Priorité 3 : Série temporelle
    if time_cols and primary_measure:
        add_rec(
            "line",
            "date_plus_numeric",
            [time_cols[0], primary_measure],
            primary_agg,
            f"Évolution de « {primary_measure} » ({primary_agg}) selon « {time_cols[0]} ».",
        )

    # Priorité 4 : Catégorie + numérique (priorise localisation/métier si présente)
    all_cats = cat_low_cols + cat_high_cols
    prioritized_cats = sorted(
        all_cats,
        key=lambda name: (0 if _GEO_CAT_HINT_RE.search(name) else 1, 0 if name in cat_low_cols else 1),
    )
    if prioritized_cats and primary_measure:
        cat_col = prioritized_cats[0]
        cat_distinct = int((profile.get(cat_col) or {}).get("distinct_count") or 0)
        if cat_distinct <= 6:
            chosen = "donut" if primary_agg == "sum" and cat_distinct >= 2 else "bar"
            add_rec(
                chosen,
                "category_plus_numeric",
                [cat_col, primary_measure],
                primary_agg,
                f"Répartition de « {primary_measure} » ({primary_agg}) par « {cat_col} » ({cat_distinct} catégories).",
            )
            add_rec(
                "boxplot",
                "category_plus_numeric",
                [cat_col, primary_measure],
                "none",
                f"Comparaison des distributions et outliers de « {primary_measure} » par « {cat_col} ».",
            )
        else:
            add_rec(
                "hbar",
                "category_plus_numeric",
                [cat_col, primary_measure],
                primary_agg,
                f"Top 10 « {cat_col} » par « {primary_measure} » ({primary_agg}) pour éviter la surcharge visuelle.",
            )
        if len(prioritized_cats) >= 2:
            cat_col2 = prioritized_cats[1]
            cat_distinct2 = int((profile.get(cat_col2) or {}).get("distinct_count") or 0)
            add_rec(
                "hbar" if cat_distinct2 > 6 else "boxplot",
                "category_plus_numeric",
                [cat_col2, primary_measure],
                primary_agg if cat_distinct2 > 6 else "none",
                f"Vue complémentaire de « {primary_measure} » par « {cat_col2} » ({primary_agg if cat_distinct2 > 6 else 'distribution'}).",
            )

    # Priorité 5 : Catégorie seule (faible ou forte cardinalité)
    if cat_low_cols:
        c = cat_low_cols[0]
        add_rec(
            "donut",
            "single_category_low",
            [c],
            "count",
            f"Part relative des catégories de « {c} » (faible cardinalité).",
        )
    if cat_high_cols:
        c = cat_high_cols[0]
        add_rec(
            "hbar",
            "single_category_high",
            [c],
            "count",
            f"Top 10 des modalités les plus fréquentes de « {c} ».",
        )

    # Priorité 6 : Coordonnées géographiques
    if geo_pair:
        cols = geo_pair + ([primary_measure] if primary_measure else [])
        add_rec(
            "scatter",
            "geo_coordinates",
            cols,
            "none",
            "Carte de dispersion géographique basée sur latitude/longitude.",
        )

    # Priorité 7 : 1 numérique -> histogramme
    if non_geo_numeric:
        m = primary_measure or non_geo_numeric[0]
        add_rec(
            "histogram",
            "single_numeric",
            [m],
            "none",
            f"Distribution de « {m} » avec courbe de densité (KDE), moyenne et médiane.",
        )

    # Priorité 8 : 2 numériques -> scatter / regplot
    if len(non_geo_numeric) >= 2:
        add_rec(
            "regplot",
            "two_numerics",
            [non_geo_numeric[0], non_geo_numeric[1]],
            "none",
            f"Relation entre « {non_geo_numeric[0]} » et « {non_geo_numeric[1]} » avec droite de régression.",
        )

    # Priorité 9 : >= 3 numériques -> heatmap de corrélation (sans IDs)
    if len(non_geo_numeric) >= 3:
        add_rec(
            "corr_heatmap",
            "multi_numerics",
            non_geo_numeric[:10],
            "corr",
            "Matrice de corrélation de Pearson entre les variables numériques (identifiants exclus).",
        )

    # Priorité 10 : 2 catégories -> tableau croisé / heatmap
    if len(all_cats) >= 2:
        add_rec(
            "heatmap",
            "two_categories",
            [all_cats[0], all_cats[1]],
            "count",
            f"Tableau croisé des effectifs entre « {all_cats[0]} » et « {all_cats[1]} ».",
        )

    return {
        "dataset_kind": dataset_kind,
        "excluded_identifiers": excluded_identifiers,
        "excluded_sensitive_columns": excluded_sensitive,
        "quality_warnings": quality_warnings,
        "detected_columns": {
            "numeric": non_geo_numeric,
            "categorical_low": cat_low_cols,
            "categorical_high": cat_high_cols,
            "time": time_cols,
            "text": text_cols,
            "geo": geo_pair,
        },
        "recommended_charts": recommended[:10],
        "allowed_by_data_type": ALLOWED_BY_DATA_TYPE,
    }
