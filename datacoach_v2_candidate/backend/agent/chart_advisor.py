"""Moteur statistique agnostique au domaine pour planifier des graphiques pertinents.

Analyse les vraies valeurs du dataset (distribution, asymétrie, plafonnement/winsorisation,
valeurs aberrantes IQR, concentration catégorielle, variance expliquée eta² entre
catégories et mesures numériques, corrélations de Pearson) sans aucune règle figée sur
un seul domaine métier.

Utilisé par l'outil agent `plan_charts` pour que l'agent choisisse systématiquement le
type de diagramme, la bonne agrégation (médiane vs moyenne vs somme), les colonnes les
plus informatives et les alertes qualité à signaler.
"""

from __future__ import annotations

import csv
import io
import math
import re
from collections import Counter, defaultdict
from typing import Any

from ..data.contracts import DatasetRef
from ..data.inspector import NULLS, inferred_type, parse_number, quantile, semantic_role
from ..data.quality import is_date_column
from .chart_catalog import ALLOWED_BY_DATA_TYPE, _is_additive, _is_identifier, _is_text_document_column

MAX_ANALYZE_ROWS = 40_000
MAX_COLS = 60
MAX_CAT_VALUES_FOR_ETA = 30

_FORMAT_HELPER_SNIPPET = """def dc_fmt(v, pos=None):
    if pd.isna(v):
        return ""
    val = float(v)
    if not np.isfinite(val):
        return ""
    av = abs(val)
    if av >= 1_000_000_000:
        return f"{val / 1_000_000_000:.2f} Md".replace(".00 ", " ")
    if av >= 1_000_000:
        return f"{val / 1_000_000:.1f} M".replace(".0 ", " ")
    if av >= 10_000:
        return f"{val / 1_000:.0f} k"
    if av >= 100:
        return f"{val:,.0f}".replace(",", " ")
    return f"{val:,.2f}".replace(".00", "")"""


def _skewness(values: list[float], mean_val: float, std_val: float) -> float | None:
    n = len(values)
    if n < 10 or std_val <= 1e-12:
        return None
    m3 = sum(((x - mean_val) / std_val) ** 3 for x in values) / n
    return round(m3, 3) if math.isfinite(m3) else None


def _pearson(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 8 or n != len(ys):
        return None
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if dx <= 1e-12 or dy <= 1e-12:
        return None
    r = num / (dx * dy)
    return round(r, 4) if math.isfinite(r) else None


def _eta_squared(cat_values: list[str], num_values: list[float | None]) -> tuple[float | None, int]:
    """Mesure la part de variance de la variable numérique expliquée par la catégorie (0..1)."""
    groups: dict[str, list[float]] = defaultdict(list)
    all_vals: list[float] = []
    for c, v in zip(cat_values, num_values):
        if not c or v is None or not math.isfinite(v):
            continue
        groups[c].append(v)
        all_vals.append(v)
    if len(all_vals) < 15:
        return None, 0
    # Garde uniquement les groupes ayant au moins 3 observations (limite le bruit des modalités rares)
    valid_groups = [vals for vals in groups.values() if len(vals) >= 3]
    if len(valid_groups) < 2 or len(valid_groups) > MAX_CAT_VALUES_FOR_ETA:
        # Pour forte cardinalité, on évalue sur le top 12 des modalités fréquentes
        ranked = sorted(valid_groups, key=len, reverse=True)[:12]
        if len(ranked) < 2:
            return None, len(groups)
        valid_groups = ranked
    kept = [v for vals in valid_groups for v in vals]
    if len(kept) < 15:
        return None, len(groups)
    grand_mean = sum(kept) / len(kept)
    ss_total = sum((v - grand_mean) ** 2 for v in kept)
    if ss_total <= 1e-12:
        return 0.0, len(groups)
    ss_between = sum(len(vals) * ((sum(vals) / len(vals)) - grand_mean) ** 2 for vals in valid_groups)
    eta2 = max(0.0, min(1.0, ss_between / ss_total))
    return round(eta2, 4), len(groups)


def _decode_csv_bytes(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def advise_charts_for_dataset(
    store: Any,
    ref: DatasetRef,
    *,
    target_column: str | None = None,
    question: str | None = None,
    max_charts: int = 5,
) -> dict[str, Any]:
    """Calcule un diagnostic statistique réel et un plan de graphiques classé pour n'importe quel dataset."""
    stored = store.get_dataset(ref)
    text = _decode_csv_bytes(bytes(stored["content"]))
    reader = csv.DictReader(io.StringIO(text, newline=""))
    headers = [h for h in (reader.fieldnames or []) if h][:MAX_COLS]

    rows: list[dict[str, str]] = []
    total_rows = 0
    sampled = False
    for row in reader:
        total_rows += 1
        if len(rows) < MAX_ANALYZE_ROWS:
            rows.append(row)
        else:
            sampled = True

    if not headers or not rows:
        return {
            "dataset_name": stored.get("name") or "",
            "row_count": total_rows,
            "sampled": sampled,
            "dataset_kind": "tabular",
            "alerts": [],
            "numeric_diagnostics": [],
            "categorical_diagnostics": [],
            "strongest_relationships": [],
            "recommended_charts": [],
            "allowed_by_data_type": ALLOWED_BY_DATA_TYPE,
            "python_format_helper": _FORMAT_HELPER_SNIPPET,
        }

    numeric_vectors: dict[str, list[float | None]] = {}
    numeric_diagnostics: list[dict[str, Any]] = []
    categorical_vectors: dict[str, list[str]] = {}
    categorical_diagnostics: list[dict[str, Any]] = []
    time_cols: list[str] = []
    text_cols: list[str] = []
    excluded_ids: list[str] = []
    alerts: list[dict[str, str]] = []

    for col in headers:
        values = [(r.get(col) or "").strip() for r in rows]
        present = [v for v in values if v.casefold() not in NULLS]
        missing_count = len(values) - len(present)
        missing_pct = round(missing_count / max(len(values), 1) * 100.0, 1)
        distinct_count = len(set(present))
        phys_type = inferred_type(values[:600])
        role = semantic_role(col, phys_type)

        if missing_pct >= 25.0:
            alerts.append({
                "kind": "missing_high",
                "column": col,
                "message": f"{col} contient {missing_pct:.1f}% de valeurs manquantes.",
            })

        if _is_identifier(col, role, distinct_count, len(rows)):
            excluded_ids.append(col)
            continue

        if role == "time" or phys_type == "datetime" or (is_date_column(col) and phys_type in {"datetime", "string"}):
            time_cols.append(col)
            continue

        if phys_type in {"integer", "number"}:
            parsed: list[float] = []
            vec: list[float | None] = []
            for v in values:
                if v.casefold() in NULLS:
                    vec.append(None)
                    continue
                try:
                    num = parse_number(v)
                    if math.isfinite(num):
                        parsed.append(num)
                        vec.append(num)
                    else:
                        vec.append(None)
                except ValueError:
                    vec.append(None)
            if len(parsed) < 5:
                continue
            s_nums = sorted(parsed)
            n = len(s_nums)
            mean_val = sum(s_nums) / n
            var_val = sum((x - mean_val) ** 2 for x in s_nums) / n if n > 1 else 0.0
            std_val = math.sqrt(var_val)
            q1 = quantile(s_nums, 0.25)
            med = quantile(s_nums, 0.5)
            q3 = quantile(s_nums, 0.75)
            iqr = q3 - q1
            low = q1 - 1.5 * iqr
            high = q3 + 1.5 * iqr
            outlier_count = sum(1 for x in s_nums if x < low or x > high)
            outlier_pct = round(outlier_count / n * 100.0, 2)
            skew = _skewness(s_nums, mean_val, std_val)
            max_val = s_nums[-1]
            min_val = s_nums[0]
            max_freq_pct = round(sum(1 for x in s_nums if x == max_val) / n * 100.0, 2)
            min_freq_pct = round(sum(1 for x in s_nums if x == min_val) / n * 100.0, 2)

            mean_med_gap = (
                abs(mean_val - med) / max(abs(med), 1e-9)
                if abs(med) > 1e-9
                else (1.0 if abs(mean_val) > 1e-9 else 0.0)
            )
            is_skewed = bool((skew is not None and abs(skew) >= 1.0) or mean_med_gap >= 0.20 or outlier_pct >= 3.0)
            is_clipped_max = bool(n >= 50 and distinct_count >= 15 and max_freq_pct >= 1.5)
            is_clipped_min = bool(n >= 50 and distinct_count >= 15 and min_freq_pct >= 2.0 and min_val != 0.0)

            if is_clipped_max:
                alerts.append({
                    "kind": "possible_clipping_max",
                    "column": col,
                    "message": (
                        f"{col} présente un pic suspect de {max_freq_pct:.1f}% de valeurs exactement "
                        f"égales au maximum ({max_val:,.2f}) — possible plafonnement/winsorisation."
                    ),
                })
            if is_clipped_min:
                alerts.append({
                    "kind": "possible_clipping_min",
                    "column": col,
                    "message": (
                        f"{col} présente un pic suspect de {min_freq_pct:.1f}% de valeurs exactement "
                        f"égales au minimum ({min_val:,.2f}) — possible plancher artificiel."
                    ),
                })
            if is_skewed and skew is not None:
                alerts.append({
                    "kind": "high_skew",
                    "column": col,
                    "message": (
                        f"{col} est asymétrique (skew={skew:.2f}, moyenne={mean_val:,.2f} vs "
                        f"médiane={med:,.2f}) : privilégier la médiane et les boxplots/violinplots."
                    ),
                })

            if is_skewed or is_clipped_max:
                rec_agg = "median"
            elif _is_additive(col):
                rec_agg = "sum"
            else:
                rec_agg = "mean"

            numeric_vectors[col] = vec
            numeric_diagnostics.append({
                "column": col,
                "n": n,
                "missing_pct": missing_pct,
                "distinct_count": distinct_count,
                "min": round(min_val, 4),
                "max": round(max_val, 4),
                "mean": round(mean_val, 4),
                "median": round(med, 4),
                "std": round(std_val, 4),
                "skewness": skew,
                "outlier_pct": outlier_pct,
                "max_freq_pct": max_freq_pct,
                "is_skewed": is_skewed,
                "is_clipped_max": is_clipped_max,
                "recommended_agg": rec_agg,
                "needs_compact_formatter": bool(max(abs(max_val), abs(min_val)) >= 10_000),
            })
            continue

        avg_len = sum(len(v) for v in present[:200]) / max(min(len(present), 200), 1)
        stats_proxy = {"distinct_count": distinct_count, "avg_length": avg_len}
        if _is_text_document_column(col, phys_type, stats_proxy, len(rows)):
            text_cols.append(col)
            continue

        if distinct_count >= 2:
            counter = Counter(present)
            top_val, top_cnt = counter.most_common(1)[0]
            top_pct = round(top_cnt / max(len(present), 1) * 100.0, 1)
            if top_pct >= 80.0:
                alerts.append({
                    "kind": "high_concentration",
                    "column": col,
                    "message": f"{col} est fortement dominée par « {top_val[:40]} » ({top_pct:.1f}%).",
                })
            categorical_vectors[col] = [v if v.casefold() not in NULLS else "" for v in values]
            categorical_diagnostics.append({
                "column": col,
                "missing_pct": missing_pct,
                "distinct_count": distinct_count,
                "top_value": top_val[:60],
                "top_share_pct": top_pct,
                "cardinality": "low" if distinct_count <= 6 else ("medium" if distinct_count <= 20 else "high"),
            })

    # Choix agnostique de la cible principale (cible explicite ou mesure avec le plus de variance / signal)
    num_by_name = {d["column"]: d for d in numeric_diagnostics}
    primary_target: str | None = None
    if target_column and target_column in num_by_name:
        primary_target = target_column
    elif question:
        q_low = question.lower()
        for d in numeric_diagnostics:
            if d["column"].lower() in q_low:
                primary_target = d["column"]
                break
    if not primary_target and numeric_diagnostics:
        # Priorité aux variables continues (forte cardinalité, échelle large ou asymétrie marquée)
        ranked_targets = sorted(
            numeric_diagnostics,
            key=lambda d: (
                1 if d["distinct_count"] >= 15 else 0,
                1 if d["needs_compact_formatter"] else 0,
                1 if d["is_skewed"] else 0,
                d["distinct_count"],
            ),
            reverse=True,
        )
        primary_target = ranked_targets[0]["column"]

    # Relations statistiques réelles : eta² (catégorie -> cible numérique) & Pearson (num -> num)
    cat_impacts: list[dict[str, Any]] = []
    if primary_target and primary_target in numeric_vectors:
        target_vec = numeric_vectors[primary_target]
        for cat_info in categorical_diagnostics:
            c_name = cat_info["column"]
            eta2, n_groups = _eta_squared(categorical_vectors[c_name], target_vec)
            if eta2 is not None:
                cat_impacts.append({
                    "kind": "category_numeric_eta2",
                    "category": c_name,
                    "numeric": primary_target,
                    "eta_squared": eta2,
                    "distinct_groups": n_groups,
                    "cardinality": cat_info["cardinality"],
                })
        cat_impacts.sort(key=lambda item: item["eta_squared"], reverse=True)

    num_corrs: list[dict[str, Any]] = []
    num_names = list(numeric_vectors.keys())[:15]
    for i in range(len(num_names)):
        for j in range(i + 1, len(num_names)):
            a, b = num_names[i], num_names[j]
            xs: list[float] = []
            ys: list[float] = []
            for va, vb in zip(numeric_vectors[a], numeric_vectors[b]):
                if va is not None and vb is not None:
                    xs.append(va)
                    ys.append(vb)
            r = _pearson(xs, ys)
            if r is not None and abs(r) >= 0.15:
                num_corrs.append({
                    "kind": "pearson_correlation",
                    "col_a": a,
                    "col_b": b,
                    "pearson_r": r,
                })
    num_corrs.sort(key=lambda item: abs(item["pearson_r"]), reverse=True)

    # Construction du plan de graphiques classé par valeur informative réelle
    dataset_kind = (
        "text_document" if (text_cols and not numeric_diagnostics and not categorical_diagnostics)
        else ("mixed" if (text_cols and (numeric_diagnostics or categorical_diagnostics)) else "tabular")
    )
    recs: list[dict[str, Any]] = []

    def add_rec(
        score: float,
        chart_type: str,
        columns: list[str],
        aggregation: str,
        reason: str,
        rules: list[str],
    ) -> None:
        recs.append({
            "rank": len(recs) + 1,
            "score": round(score, 3),
            "chart_type": chart_type,
            "columns": columns,
            "aggregation": aggregation,
            "reason": reason,
            "format_rules": rules,
        })

    if dataset_kind in {"text_document", "mixed"} and text_cols:
        tcol = text_cols[0]
        add_rec(
            0.98, "word_freq_barh", [tcol], "count",
            f"Texte libre détecté dans « {tcol} » : les fréquences de mots résument le contenu.",
            ["top_12", "exclude_stopwords", "direct_value_labels"],
        )
        add_rec(
            0.80, "line_length_hist", [tcol], "count",
            f"Longueur des entrées de « {tcol} » pour détecter les blocs anormaux ou tronqués.",
            ["legend_outside"],
        )

    if time_cols and primary_target:
        td = num_by_name[primary_target]
        add_rec(
            0.96, "line", [time_cols[0], primary_target], td["recommended_agg"],
            f"Série temporelle détectée sur « {time_cols[0]} » ; agrégation « {td['recommended_agg']} » choisie selon la distribution.",
            ["parse_dates_mixed_dayfirst", "compact_k_M_Md" if td["needs_compact_formatter"] else "clean_ticks", "legend_outside"],
        )

    if primary_target and cat_impacts:
        td = num_by_name[primary_target]
        fmt_rules = [
            "global_ref_line_on_raw_df",
            "compact_k_M_Md" if td["needs_compact_formatter"] else "clean_ticks",
            "sort_by_metric_desc",
            "legend_outside",
        ]
        for idx, impact in enumerate(cat_impacts[:2]):
            cat = impact["category"]
            eta2_pct = impact["eta_squared"] * 100.0
            agg = td["recommended_agg"]
            if idx == 0 and (td["is_skewed"] or td["is_clipped_max"]) and impact["cardinality"] in {"low", "medium"}:
                add_rec(
                    0.95 - idx * 0.05, "boxplot", [cat, primary_target], "median",
                    (
                        f"« {cat} » explique {eta2_pct:.1f}% de la variance de « {primary_target} » "
                        f"et la distribution est asymétrique (skew={td['skewness']}) : boxplot trié par médiane."
                    ),
                    ["sort_by_median_desc", "compact_k_M_Md" if td["needs_compact_formatter"] else "clean_ticks"],
                )
            else:
                add_rec(
                    0.92 - idx * 0.06, "hbar", [cat, primary_target], agg,
                    (
                        f"« {cat} » explique {eta2_pct:.1f}% de la variance de « {primary_target} » "
                        f"({impact['distinct_groups']} modalités) : Top 10 en « {agg} »."
                    ),
                    fmt_rules,
                )

    if primary_target:
        td = num_by_name[primary_target]
        clip_txt = f" — pic suspect de {td['max_freq_pct']:.1f}% au max" if td["is_clipped_max"] else ""
        add_rec(
            0.88 if (td["is_clipped_max"] or td["is_skewed"]) else 0.74,
            "histogram",
            [primary_target],
            "none",
            (
                f"Distribution de « {primary_target} » (médiane={td['median']:,.2f}, "
                f"moyenne={td['mean']:,.2f}, skew={td['skewness']}{clip_txt})."
            ),
            ["legend_outside_top", "show_mean_and_median", "compact_k_M_Md" if td["needs_compact_formatter"] else "clean_ticks"],
        )

    if len(num_names) >= 3:
        top_corr_txt = (
            f" ; plus forte corrélation : {num_corrs[0]['col_a']} × {num_corrs[0]['col_b']} (r={num_corrs[0]['pearson_r']:.2f})"
            if num_corrs else ""
        )
        add_rec(
            0.82 if num_corrs else 0.65,
            "corr_heatmap",
            num_names[:8],
            "corr",
            f"Matrice de corrélation triangulaire hors identifiants{top_corr_txt}.",
            ["lower_triangle_mask", "exclude_identifiers", "annot_2_decimals"],
        )
    elif num_corrs:
        c = num_corrs[0]
        add_rec(
            0.81,
            "regplot",
            [c["col_a"], c["col_b"]],
            "none",
            f"Relation linéaire notable entre « {c['col_a']} » et « {c['col_b']} » (r={c['pearson_r']:.2f}).",
            ["clean_ticks"],
        )

    recs.sort(key=lambda item: item["score"], reverse=True)
    for i, item in enumerate(recs):
        item["rank"] = i + 1

    return {
        "dataset_name": stored.get("name") or "",
        "row_count": total_rows,
        "sampled": sampled,
        "dataset_kind": dataset_kind,
        "primary_target": primary_target,
        "excluded_identifiers": excluded_ids,
        "alerts": alerts[:12],
        "numeric_diagnostics": numeric_diagnostics[:15],
        "categorical_diagnostics": categorical_diagnostics[:15],
        "strongest_relationships": (cat_impacts[:5] + num_corrs[:5]),
        "recommended_charts": recs[:max(1, min(int(max_charts), 8))],
        "python_format_helper": _FORMAT_HELPER_SNIPPET,
    }
