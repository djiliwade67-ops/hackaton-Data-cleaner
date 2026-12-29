const MONEY_HINT = /amount|montant|revenue|sales|chiffre|turnover|cost|cout|profit|budget|depense|expense|income|revenu|price|prix|loyer|rent|salary|salaire|valeur|valuation|worth|fare|tarif/i;
const MEDIAN_HINT = /price|prix|loyer|rent|salary|salaire|valeur|valuation|worth|income|revenu|fare|tarif/i;
const GEO_CAT_HINT = /state|etat|état|ville|town|city|region|région|country|pays|district|quartier|neighborhood|zone|canal|channel/i;
const ID_HINT = /^(id|uuid|code|reference|ref|index|row_?id|pk)(_|$)|(?:id|uuid|code)$/i;
const ADDITIVE_HINT = /amount|montant|revenue|sales|chiffre|turnover|qty|quantit|count|nombre|nb_|volume|units|unites|cost|cout|profit|budget|depense|expense|income|revenu|total|sum|somme|population|pop/i;
const INTENSIVE_HINT = /length|longueur|width|largeur|height|hauteur|depth|profondeur|weight|poids|mass|masse|size|taille|sepal|petal|age|score|rating|note|grade|temp|temperature|rate|taux|ratio|pct|percent|pourcent|speed|vitesse|distance|duration|duree|unit_?price|prix_?unitaire|lat(itude)?|lon(g|gitude)?|lng|bmi|imc|ph|density|densite/i;
const CATEGORY_ROLES = new Set(["category", "candidate"]);
const PALETTE_EXPR = '["#5b46e8", "#7c6bf3", "#3b82f6", "#0ea5e9", "#14b8a6", "#6366f1", "#8b5cf6", "#38bdf8", "#64748b", "#94a3b8"]';

function isIdColumn(column, roles = {}) {
  return roles[column.name]?.role === "identifier" || ID_HINT.test(column.name);
}

function isAdditiveMeasure(name) {
  const s = String(name || "");
  if (INTENSIVE_HINT.test(s)) return false;
  return ADDITIVE_HINT.test(s);
}

function isMedianMeasure(name) {
  return MEDIAN_HINT.test(String(name || ""));
}

function defaultAggForMeasure(name) {
  if (!name) return "count";
  if (isMedianMeasure(name)) return "median";
  return isAdditiveMeasure(name) ? "sum" : "mean";
}

export function inferDashboardColumns(inspection) {
  const schema = Array.isArray(inspection?.schema) ? inspection.schema : [];
  const roles = inspection?.semantic_map || {};
  const profile = inspection?.profile || {};
  const numeric = schema.filter((column) => ["integer", "number"].includes(column.physical_type));
  const meaningfulNumeric = numeric.filter((column) => !isIdColumn(column, roles)
    && !["time", "sensitive"].includes(roles[column.name]?.role));
  const measures = meaningfulNumeric.filter((column) => roles[column.name]?.role === "measure");
  const time = schema.filter((column) => roles[column.name]?.role === "time" || column.physical_type === "datetime"
    || /year|annee|année|date/i.test(column.name));
  const categorical = schema.filter((column) => {
    const role = roles[column.name]?.role;
    const distinct = Number(profile[column.name]?.distinct_count ?? 0);
    return ["string", "boolean", "bool"].includes(column.physical_type)
      && (CATEGORY_ROLES.has(role) || (role === "sensitive" && distinct >= 2 && distinct <= 20))
      && distinct > 0;
  });
  const fallbackCategories = schema.filter((column) => ["string", "boolean", "bool"].includes(column.physical_type)
    && !["identifier", "time", "sensitive"].includes(roles[column.name]?.role)
    && (profile[column.name]?.distinct_count ?? 0) > 0);
  const lowCardinalityNumeric = numeric.filter((column) => {
    const role = roles[column.name]?.role;
    const distinct = Number(profile[column.name]?.distinct_count ?? 0);
    return !["identifier", "time", "sensitive"].includes(role)
      && distinct >= 2 && distinct <= 12;
  });
  const missingFraction = (column) => {
    const stats = profile[column.name] || {};
    if (Number.isFinite(Number(stats.missing_fraction))) return Math.max(0, Math.min(1, Number(stats.missing_fraction)));
    const rows = Number(stats.rows || inspection?.ref?.row_count || 0);
    return rows > 0 ? Math.max(0, Math.min(1, Number(stats.missing || 0) / rows)) : 0;
  };
  const byCompleteness = (items) => [...items].sort((a, b) => missingFraction(a) - missingFraction(b));
  const moneyMeasure = byCompleteness(meaningfulNumeric.filter((column) => MONEY_HINT.test(column.name)))
    .find((column) => missingFraction(column) <= 0.15);
  const measure = moneyMeasure || byCompleteness(measures)[0]
    || byCompleteness(meaningfulNumeric)[0] || null;
  const groups = [...new Map([...categorical, ...fallbackCategories, ...lowCardinalityNumeric, ...time]
    .filter((column) => column.name !== measure?.name)
    .map((column) => [column.name, column])).values()];
  return { schema, numeric, meaningfulNumeric, time, groups, measure, profile, roles };
}

function pickScatterPair(meaningfulNumeric, preferredY) {
  const latRe = /^lat(itude)?$/i;
  const lonRe = /^lon(g|gitude)?$|^lng$/i;
  const nonGeo = meaningfulNumeric.filter((c) => !latRe.test(c.name) && !lonRe.test(c.name));
  const petalCols = nonGeo.filter((c) => /petal/i.test(c.name));
  if (petalCols.length >= 2) {
    return { x: petalCols[0].name, y: petalCols[1].name };
  }
  const y = preferredY && nonGeo.some((c) => c.name === preferredY) ? preferredY : nonGeo[0]?.name || "";
  const x = nonGeo.find((c) => c.name !== y)?.name || "";
  return { x, y };
}

export const ALLOWED_CHARTS_BY_DATA_TYPE = {
  single_category_low: ["donut", "pie", "bar"],
  single_category_high: ["hbar"],
  single_numeric: ["histogram", "boxplot"],
  category_plus_numeric: ["bar", "hbar", "boxplot", "violin"],
  two_numerics: ["scatter"],
  multi_numerics: ["corr_matrix"],
  date_plus_numeric: ["line", "area"],
  two_categories: ["heatmap", "bar"],
  geo_coordinates: ["geo"],
  text_document: ["word_freq_barh", "line_length_hist"],
};

const TEXT_COL_HINT = /^(ligne|line|texte|text|content|contenu|message|comment|description|notes|body|paragraphe|paragraph|ocr)$/i;

function isTextDocumentColumn(column, profile = {}, rowCount = 0) {
  if (!column || column.physical_type !== "string") return false;
  if (TEXT_COL_HINT.test(column.name)) return true;
  const stats = profile[column.name] || {};
  const avgLen = Number(stats.avg_length ?? stats.mean_length ?? 0);
  if (avgLen >= 40) return true;
  const distinct = Number(stats.distinct_count ?? 0);
  if (rowCount >= 5 && distinct >= Math.floor(rowCount * 0.9)) {
    const top = Array.isArray(stats.top_values) ? stats.top_values.slice(0, 5) : [];
    if (top.length) {
      const meanSampleLen = top.reduce((acc, item) => acc + String(item?.value ?? "").length, 0) / top.length;
      if (meanSampleLen >= 35) return true;
    }
  }
  return false;
}

export function allowedChartTypesFor(category) {
  return [...(ALLOWED_CHARTS_BY_DATA_TYPE[category] || ["bar", "hbar"])];
}

export function buildChartCatalog(inspection) {
  const columns = inferDashboardColumns(inspection);
  const rowCount = Number(inspection?.ref?.row_count ?? inspection?.row_count ?? 0);
  const excludedIdentifiers = columns.schema
    .filter((column) => isIdColumn(column, columns.roles))
    .map((column) => column.name);
  const textColumns = columns.schema.filter((column) =>
    !isIdColumn(column, columns.roles) && isTextDocumentColumn(column, columns.profile, rowCount)
  );
  const nonTimeCats = columns.groups.filter((column) =>
    !columns.time.includes(column) && !textColumns.some((t) => t.name === column.name)
  );
  const catLow = nonTimeCats.filter((c) => Number(columns.profile[c.name]?.distinct_count ?? 0) <= 6);
  const catHigh = nonTimeCats.filter((c) => Number(columns.profile[c.name]?.distinct_count ?? 0) > 6);
  const sourceName = String(inspection?.ref?.filename || inspection?.ref?.name || inspection?.name || "").toLowerCase();
  const isDocExt = /\.(txt|pdf|png|jpe?g|webp)$/i.test(sourceName);
  const datasetKind = (textColumns.length && (!columns.meaningfulNumeric.length && (!nonTimeCats.length || isDocExt)))
    ? "text_document"
    : (textColumns.length && (columns.meaningfulNumeric.length || nonTimeCats.length) ? "mixed" : "tabular");

  return {
    dataset_kind: datasetKind,
    excluded_identifiers: excludedIdentifiers,
    text_columns: textColumns.map((c) => c.name),
    categorical_low: catLow.map((c) => c.name),
    categorical_high: catHigh.map((c) => c.name),
    numeric_columns: columns.meaningfulNumeric.map((c) => c.name),
    time_columns: columns.time.map((c) => c.name),
    allowed_by_data_type: ALLOWED_CHARTS_BY_DATA_TYPE,
  };
}

export function createDashboardConfig(inspection) {
  const columns = inferDashboardColumns(inspection);
  const catalog = buildChartCatalog(inspection);

  if (catalog.dataset_kind === "text_document" && catalog.text_columns.length) {
    return {
      metricKey: "count:__rows__",
      metricColumn: "",
      groupColumn: catalog.text_columns[0],
      chartType: "word_freq_barh",
      filters: [],
      extraCharts: [
        {
          groupColumn: catalog.text_columns[0],
          chartType: "line_length_hist",
          title: `Longueur des lignes · ${catalog.text_columns[0]}`,
        },
      ],
    };
  }

  const survivalOutcome = /surviv|survie|d[eé]c[eè]s|deces/i.test(columns.measure?.name || "");
  const byCompletenessAndCardinality = (items) => [...items].sort((a, b) => {
    const missA = Number(columns.profile[a.name]?.missing_fraction ?? 0);
    const missB = Number(columns.profile[b.name]?.missing_fraction ?? 0);
    const distinctA = Number(columns.profile[a.name]?.distinct_count ?? 0);
    const distinctB = Number(columns.profile[b.name]?.distinct_count ?? 0);
    const cardinalityA = distinctA >= 2 && distinctA <= 12 ? 0 : 1;
    const cardinalityB = distinctB >= 2 && distinctB <= 12 ? 0 : 1;
    return cardinalityA - cardinalityB || missA - missB || distinctA - distinctB;
  });
  const eligibleGroups = columns.groups.filter((column) => !columns.time.includes(column));
  const preferred = (survivalOutcome
      ? eligibleGroups.find((column) => /sex|gender|genre/i.test(column.name))
      : null)
    || eligibleGroups.find((column) => /canal|channel/i.test(column.name))
    || eligibleGroups.find((column) => GEO_CAT_HINT.test(column.name))
    || byCompletenessAndCardinality(eligibleGroups)[0]
    || columns.time[0] || null;
  const group = preferred;
  const distinct = group ? Number(columns.profile[group.name]?.distinct_count ?? 0) : 0;
  const isTime = Boolean(group && columns.time.includes(group));
  const measureName = columns.measure?.name || "";
  const defaultAgg = defaultAggForMeasure(measureName);
  const additive = defaultAgg === "sum";
  const isSurvivalRate = Boolean(columns.measure
    && /surviv|survie/i.test(columns.measure.name)
    && Number(columns.profile[columns.measure.name]?.distinct_count ?? 0) <= 2);

  if (isTime) {
    return {
      metricKey: columns.measure ? `${defaultAgg}:${measureName}` : "count:__rows__",
      metricColumn: measureName,
      groupColumn: group?.name || "",
      chartType: "line",
      filters: [],
      extraCharts: [],
    };
  }

  // Mesures intensives / physiques (ex. Iris) : nuage de points coloré par catégorie
  if (!additive && !isMedianMeasure(measureName) && !isSurvivalRate && columns.meaningfulNumeric.length >= 2 && group && distinct >= 2 && distinct <= 6) {
    const pair = pickScatterPair(columns.meaningfulNumeric, columns.measure?.name);
    if (pair.x && pair.y) {
      return {
        metricKey: `mean:${pair.y}`,
        metricColumn: pair.y,
        xColumn: pair.x,
        hueColumn: group.name,
        groupColumn: group.name,
        chartType: "scatter",
        filters: [],
        extraCharts: [],
      };
    }
  }

  const chartType = (additive && distinct >= 2 && distinct <= 5) ? "donut"
    : (distinct >= 6 ? "hbar" : "bar");
  return {
    metricKey: columns.measure ? `${defaultAgg}:${measureName}` : "count:__rows__",
    metricColumn: measureName,
    groupColumn: group?.name || "",
    chartType,
    filters: [],
    extraCharts: [],
  };
}

function py(value) { return JSON.stringify(String(value)); }
function metricLabel(column, aggregation = "sum") {
  if (!column) return "Effectif";
  if (aggregation === "count") return "Effectif";
  if (aggregation === "distinct") return `Valeurs distinctes · ${column.name}`;
  if (aggregation === "median") return `Médiane · ${column.name}`;
  if (aggregation === "mean" && /surviv|survie/i.test(column.name)) return "Taux de survie";
  if (aggregation === "mean" && /d[eé]c[eè]s|deces/i.test(column.name)) return "Taux de décès";
  if (aggregation === "mean") return `Moyenne · ${column.name}`;
  return MONEY_HINT.test(column.name) ? "Chiffre d’affaires" : `Total · ${column.name}`;
}
function unitFor() { return ""; }

function pyFmtHelper(index) {
  return [
    `def dc_fmt_${index}(v, pos=None):`,
    `    if pd.isna(v):`,
    `        return ""`,
    `    val = float(v)`,
    `    if not np.isfinite(val):`,
    `        return ""`,
    `    av = abs(val)`,
    `    if av >= 1_000_000_000:`,
    `        return f"{val / 1_000_000_000:.2f} Md".replace(".00 ", " ")`,
    `    if av >= 1_000_000:`,
    `        return f"{val / 1_000_000:.1f} M".replace(".0 ", " ")`,
    `    if av >= 10_000:`,
    `        return f"{val / 1_000:.0f} k"`,
    `    if av >= 100:`,
    `        return f"{val:,.0f}".replace(",", " ")`,
    `    return f"{val:,.2f}".replace(".00", "")`,
  ].join("\n");
}

function chartBlock(config, metricColumn, index, metricKey) {
  const group = config.groupColumn;
  const type = config.chartType || "bar";
  const aggregation = String(metricKey || "").split(":", 1)[0] || defaultAggForMeasure(metricColumn);
  const yLabel = type === "scatter" ? (metricColumn || "Y") : (metricColumn ? metricLabel({ name: metricColumn }, aggregation) : "Effectif");
  const xLabel = type === "scatter" ? (config.xColumn || metricColumn || "X") : (group || metricColumn || "Catégorie");
  const title = config.title || (type === "histogram" ? `Distribution · ${metricColumn || "lignes"}` :
    type === "scatter" ? `${config.xColumn || "X"} vs ${metricColumn}${config.hueColumn ? ` par ${config.hueColumn}` : ""}` :
    type === "boxplot" ? `Dispersion de ${metricColumn} par ${group}` :
    type === "violin" ? `Densité de ${metricColumn} par ${group}` :
    type === "heatmap" ? `Croisement · ${group} × ${config.secondaryGroup}` :
    `${yLabel} par ${group || "groupe"}`);

  // 0. Documents texte / PDF / OCR : mots fréquents et longueurs de lignes
  if (type === "word_freq_barh" && group) {
    return [
      `# Graphique ${index + 1} : Mots les plus fréquents (document texte / PDF / OCR)`,
      `stop_words_${index} = {"le","la","les","un","une","des","de","du","d","et","ou","en","au","aux","a","à","est","sont","pour","par","sur","dans","avec","plus","pas","ne","ce","cet","cette","ces","qui","que","quoi","se","son","sa","ses","the","and","of","to","in","is","it","for","on","with","as","at","be","by","an","or"}`,
      `tokens_${index} = df[${py(group)}].dropna().astype(str).str.lower().str.replace(r"[^a-zàâäéèêëïîôöùûüç0-9\\s-]", " ", regex=True).str.split()`,
      `counts_${index} = {}`,
      `for row_words_${index} in tokens_${index}.tolist():`,
      `    for w_${index} in row_words_${index}:`,
      `        if len(w_${index}) >= 3 and w_${index} not in stop_words_${index} and not w_${index}.isdigit():`,
      `            counts_${index}[w_${index}] = counts_${index}.get(w_${index}, 0) + 1`,
      `top_words_${index} = sorted(counts_${index}.items(), key=lambda item: item[1], reverse=True)[:12]`,
      `fig_${index}, ax_${index} = plt.subplots(figsize=(7.6, 4.2))`,
      `if top_words_${index}:`,
      `    labels_${index} = [item[0] for item in reversed(top_words_${index})]`,
      `    vals_${index} = [item[1] for item in reversed(top_words_${index})]`,
      `    ax_${index}.barh(labels_${index}, vals_${index}, color="#5b46e8", alpha=0.88)`,
      `    for pos_${index}, v_${index} in enumerate(vals_${index}):`,
      `        ax_${index}.text(v_${index}, pos_${index}, f" {v_${index}}", va="center", fontsize=8.5, color="#334155")`,
      `    ax_${index}.set_xlabel("Occurrences", fontsize=10)`,
      `    ax_${index}.set_ylabel("Mot", fontsize=10)`,
      `    ax_${index}.set_title(${py(config.title || `Mots fréquents · ${group}`)}, fontweight="bold", fontsize=11.5, pad=12)`,
      `else:`,
      `    ax_${index}.text(0.5, 0.5, "Aucun mot exploitable", ha="center", va="center")`,
      `    ax_${index}.set_title(${py(config.title || `Mots fréquents · ${group}`)}, fontweight="bold", pad=10)`,
      `sns.despine(ax=ax_${index})`,
      `plt.tight_layout()`,
    ].join("\n");
  }

  if (type === "line_length_hist" && group) {
    return [
      `# Graphique ${index + 1} : Distribution des longueurs de lignes / phrases`,
      `lengths_${index} = df[${py(group)}].dropna().astype(str).str.len()`,
      `fig_${index}, ax_${index} = plt.subplots(figsize=(7.6, 4.1))`,
      `if len(lengths_${index}):`,
      `    mean_l_${index} = float(lengths_${index}.mean())`,
      `    med_l_${index} = float(lengths_${index}.median())`,
      `    sns.histplot(lengths_${index}, bins=min(20, max(5, int(lengths_${index}.nunique()))), kde=bool(lengths_${index}.nunique() > 2), color="#0ea5e9", alpha=0.45, edgecolor="white", ax=ax_${index})`,
      `    ax_${index}.axvline(mean_l_${index}, color="#dc2626", linestyle="--", linewidth=1.8, label=f"Moyenne : {mean_l_${index}:,.0f} car.")`,
      `    ax_${index}.axvline(med_l_${index}, color="#5b46e8", linestyle="-", linewidth=1.8, label=f"Médiane : {med_l_${index}:,.0f} car.")`,
      `    ax_${index}.legend(frameon=False, fontsize=9)`,
      `    ax_${index}.set_xlabel("Nombre de caractères", fontsize=10)`,
      `    ax_${index}.set_ylabel("Fréquence", fontsize=10)`,
      `    ax_${index}.set_title(${py(config.title || `Longueur des lignes · ${group}`)}, fontweight="bold", fontsize=11.5, pad=12)`,
      `else:`,
      `    ax_${index}.text(0.5, 0.5, "Aucune ligne exploitable", ha="center", va="center")`,
      `    ax_${index}.set_title(${py(config.title || `Longueur des lignes · ${group}`)}, fontweight="bold", pad=10)`,
      `sns.despine(ax=ax_${index})`,
      `plt.tight_layout()`,
    ].join("\n");
  }

  // 1. Distribution enrichie : Histogramme + KDE + Moyenne + Médiane + détection de plafonnement
  if (type === "histogram" && metricColumn) {
    return [
      `# Graphique ${index + 1} : Distribution statistique (Seaborn / Matplotlib)`,
      pyFmtHelper(index),
      `values_${index} = pd.to_numeric(df[${py(metricColumn)}], errors="coerce").dropna()`,
      `fig_${index}, ax_${index} = plt.subplots(figsize=(7.6, 4.3))`,
      `if len(values_${index}):`,
      `    mean_v_${index} = float(values_${index}.mean())`,
      `    med_v_${index} = float(values_${index}.median())`,
      `    max_v_${index} = float(values_${index}.max())`,
      `    clip_pct_${index} = float((values_${index} == max_v_${index}).mean() * 100.0)`,
      `    clip_note_${index} = f" · ⚠ {clip_pct_${index}:.1f}% plafonnées au max" if (len(values_${index}) >= 50 and clip_pct_${index} >= 1.5) else ""`,
      `    sns.histplot(values_${index}, bins=min(22, max(6, int(values_${index}.nunique()))), kde=bool(values_${index}.nunique() > 2), color="#5b46e8", alpha=0.45, edgecolor="white", ax=ax_${index})`,
      `    ax_${index}.axvline(mean_v_${index}, color="#dc2626", linestyle="--", linewidth=1.9, label=f"Moyenne : {dc_fmt_${index}(mean_v_${index})}")`,
      `    ax_${index}.axvline(med_v_${index}, color="#0ea5e9", linestyle="-", linewidth=1.9, label=f"Médiane : {dc_fmt_${index}(med_v_${index})}")`,
      `    ax_${index}.xaxis.set_major_formatter(dc_fmt_${index})`,
      `    ax_${index}.legend(frameon=False, fontsize=9, loc="lower center", bbox_to_anchor=(0.5, 1.01), ncol=2)`,
      `    ax_${index}.set_xlabel(${py(metricColumn)}, fontsize=10)`,
      `    ax_${index}.set_ylabel("Fréquence", fontsize=10)`,
      `    ax_${index}.set_title(${py(title)} + f"  (n={len(values_${index}):,}{clip_note_${index}})", fontweight="bold", fontsize=11, pad=26)`,
      `else:`,
      `    ax_${index}.text(0.5, 0.5, "Aucune valeur numérique exploitable", ha="center", va="center")`,
      `    ax_${index}.set_title(${py(title)}, fontweight="bold", pad=10)`,
      `sns.despine(ax=ax_${index})`,
      `plt.tight_layout()`,
    ].join("\n");
  }

  // 2. Nuage de points (coloré par catégorie si hueColumn, sinon régression linéaire)
  if (type === "scatter" && metricColumn && config.xColumn) {
    const hueCol = config.hueColumn || "";
    if (hueCol) {
      return [
        `# Graphique ${index + 1} : Nuage de points coloré par catégorie (Seaborn / Matplotlib)`,
        `scatter_${index} = df[[${py(config.xColumn)}, ${py(metricColumn)}, ${py(hueCol)}]].copy()`,
        `scatter_${index}[${py(config.xColumn)}] = pd.to_numeric(scatter_${index}[${py(config.xColumn)}], errors="coerce")`,
        `scatter_${index}[${py(metricColumn)}] = pd.to_numeric(scatter_${index}[${py(metricColumn)}], errors="coerce")`,
        `scatter_${index} = scatter_${index}.dropna().head(500)`,
        `fig_${index}, ax_${index} = plt.subplots(figsize=(7.6, 4.3))`,
        `if len(scatter_${index}) >= 3:`,
        `    corr_v_${index} = float(scatter_${index}[${py(config.xColumn)}].corr(scatter_${index}[${py(metricColumn)}]))`,
        `    sns.scatterplot(data=scatter_${index}, x=${py(config.xColumn)}, y=${py(metricColumn)}, hue=${py(hueCol)}, palette=${PALETTE_EXPR}, s=58, alpha=0.85, edgecolor="white", linewidth=0.5, ax=ax_${index})`,
        `    ax_${index}.legend(title=${py(hueCol)}, frameon=False, fontsize=9, title_fontsize=9)`,
        `    ax_${index}.set_xlabel(${py(config.xColumn)}, fontsize=10)`,
        `    ax_${index}.set_ylabel(${py(metricColumn)}, fontsize=10)`,
        `    ax_${index}.set_title(${py(title)} + f"  (r = {corr_v_${index}:.2f}, n = {len(scatter_${index})})", fontweight="bold", fontsize=11.5, pad=12)`,
        `else:`,
        `    ax_${index}.text(0.5, 0.5, "Données insuffisantes", ha="center", va="center")`,
        `    ax_${index}.set_title(${py(title)}, fontweight="bold", pad=10)`,
        `sns.despine(ax=ax_${index})`,
        `plt.tight_layout()`,
      ].join("\n");
    }
    return [
      `# Graphique ${index + 1} : Corrélation & régression (Seaborn / Matplotlib)`,
      `scatter_${index} = df[[${py(config.xColumn)}, ${py(metricColumn)}]].apply(pd.to_numeric, errors="coerce").dropna().head(350)`,
      `fig_${index}, ax_${index} = plt.subplots(figsize=(7.6, 4.1))`,
      `if len(scatter_${index}) >= 3:`,
      `    corr_v_${index} = float(scatter_${index}[${py(config.xColumn)}].corr(scatter_${index}[${py(metricColumn)}]))`,
      `    sns.regplot(data=scatter_${index}, x=${py(config.xColumn)}, y=${py(metricColumn)}, scatter_kws={"alpha": 0.55, "s": 36, "color": "#5b46e8"}, line_kws={"color": "#0ea5e9", "linewidth": 2.2}, ax=ax_${index})`,
      `    ax_${index}.set_xlabel(${py(config.xColumn)}, fontsize=10)`,
      `    ax_${index}.set_ylabel(${py(yLabel)}, fontsize=10)`,
      `    ax_${index}.set_title(${py(title)} + f"  (r = {corr_v_${index}:.2f}, n = {len(scatter_${index})})", fontweight="bold", fontsize=11.5, pad=12)`,
      `elif len(scatter_${index}):`,
      `    sns.scatterplot(data=scatter_${index}, x=${py(config.xColumn)}, y=${py(metricColumn)}, color="#5b46e8", s=55, ax=ax_${index})`,
      `    ax_${index}.set_title(${py(title)}, fontweight="bold", pad=12)`,
      `else:`,
      `    ax_${index}.text(0.5, 0.5, "Données insuffisantes", ha="center", va="center")`,
      `    ax_${index}.set_title(${py(title)}, fontweight="bold", pad=10)`,
      `sns.despine(ax=ax_${index})`,
      `plt.tight_layout()`,
    ].join("\n");
  }

  // 3. Boxplot comparatif de dispersion (médiane, quartiles, valeurs extrêmes)
  if (type === "boxplot" && metricColumn && group) {
    return [
      `# Graphique ${index + 1} : Dispersion par catégorie (Boxplot Seaborn)`,
      pyFmtHelper(index),
      `box_df_${index} = df[[${py(group)}, ${py(metricColumn)}]].copy()`,
      `box_df_${index}[${py(metricColumn)}] = pd.to_numeric(box_df_${index}[${py(metricColumn)}], errors="coerce")`,
      `box_df_${index} = box_df_${index}.dropna()`,
      `top_cats_${index} = box_df_${index}[${py(group)}].astype(str).value_counts().head(8).index.tolist()`,
      `box_df_${index} = box_df_${index}[box_df_${index}[${py(group)}].astype(str).isin(top_cats_${index})]`,
      `order_${index} = box_df_${index}.groupby(${py(group)})[${py(metricColumn)}].median().sort_values(ascending=False).index.tolist()`,
      `fig_${index}, ax_${index} = plt.subplots(figsize=(7.6, 4.2))`,
      `if len(box_df_${index}):`,
      `    sns.boxplot(data=box_df_${index}, x=${py(group)}, y=${py(metricColumn)}, order=order_${index}, palette=${PALETTE_EXPR}, showfliers=True, ax=ax_${index})`,
      `    ax_${index}.yaxis.set_major_formatter(dc_fmt_${index})`,
      `    ax_${index}.tick_params(axis="x", rotation=22)`,
      `    ax_${index}.set_xlabel(${py(group)}, fontsize=10)`,
      `    ax_${index}.set_ylabel(${py(metricColumn)}, fontsize=10)`,
      `    ax_${index}.set_title(${py(title)} + f"  (top {len(top_cats_${index})} catégories)", fontweight="bold", fontsize=11.5, pad=12)`,
      `else:`,
      `    ax_${index}.text(0.5, 0.5, "Données insuffisantes", ha="center", va="center")`,
      `    ax_${index}.set_title(${py(title)}, fontweight="bold", pad=10)`,
      `sns.despine(ax=ax_${index})`,
      `plt.tight_layout()`,
    ].join("\n");
  }

  // 4. Heatmap croisée (2 dimensions catégorielles)
  if (type === "heatmap" && group && config.secondaryGroup) {
    return [
      `# Graphique ${index + 1} : Matrice croisée (Heatmap Seaborn)`,
      `hm_top_a_${index} = df[${py(group)}].fillna("(vide)").astype(str).value_counts().head(8).index.tolist()`,
      `hm_top_b_${index} = df[${py(config.secondaryGroup)}].fillna("(vide)").astype(str).value_counts().head(6).index.tolist()`,
      `hm_sub_${index} = df[df[${py(group)}].fillna("(vide)").astype(str).isin(hm_top_a_${index})]`,
      `hm_sub_${index} = hm_sub_${index}[hm_sub_${index}[${py(config.secondaryGroup)}].fillna("(vide)").astype(str).isin(hm_top_b_${index})]`,
      `hm_tbl_${index} = pd.crosstab(hm_sub_${index}[${py(group)}].fillna("(vide)").astype(str), hm_sub_${index}[${py(config.secondaryGroup)}].fillna("(vide)").astype(str))`,
      `fig_${index}, ax_${index} = plt.subplots(figsize=(7.6, 4.4))`,
      `if len(hm_tbl_${index}):`,
      `    sns.heatmap(hm_tbl_${index}, annot=True, fmt="d", cmap="Purples", linewidths=0.6, linecolor="white", ax=ax_${index})`,
      `    ax_${index}.set_xlabel(${py(config.secondaryGroup)}, fontsize=10)`,
      `    ax_${index}.set_ylabel(${py(group)}, fontsize=10)`,
      `    ax_${index}.set_title(${py(title)}, fontweight="bold", fontsize=11.5, pad=12)`,
      `else:`,
      `    ax_${index}.text(0.5, 0.5, "Aucune combinaison disponible", ha="center", va="center")`,
      `    ax_${index}.set_title(${py(title)}, fontweight="bold", pad=10)`,
      `plt.tight_layout()`,
    ].join("\n");
  }

  // 5. Violinplot (densité + quartiles par catégorie)
  if (type === "violin" && metricColumn && group) {
    return [
      `# Graphique ${index + 1} : Densité par catégorie (Violinplot Seaborn)`,
      pyFmtHelper(index),
      `vio_df_${index} = df[[${py(group)}, ${py(metricColumn)}]].copy()`,
      `vio_df_${index}[${py(metricColumn)}] = pd.to_numeric(vio_df_${index}[${py(metricColumn)}], errors="coerce")`,
      `vio_df_${index} = vio_df_${index}.dropna()`,
      `top_v_${index} = vio_df_${index}[${py(group)}].astype(str).value_counts().head(6).index.tolist()`,
      `vio_df_${index} = vio_df_${index}[vio_df_${index}[${py(group)}].astype(str).isin(top_v_${index})]`,
      `order_v_${index} = vio_df_${index}.groupby(${py(group)})[${py(metricColumn)}].median().sort_values(ascending=False).index.tolist()`,
      `fig_${index}, ax_${index} = plt.subplots(figsize=(7.6, 4.2))`,
      `if len(vio_df_${index}) >= 6 and vio_df_${index}[${py(group)}].nunique() >= 2:`,
      `    sns.violinplot(data=vio_df_${index}, x=${py(group)}, y=${py(metricColumn)}, order=order_v_${index}, palette=${PALETTE_EXPR}, inner="quartile", cut=0, ax=ax_${index})`,
      `    ax_${index}.yaxis.set_major_formatter(dc_fmt_${index})`,
      `    ax_${index}.tick_params(axis="x", rotation=18)`,
      `    ax_${index}.set_xlabel(${py(group)}, fontsize=10)`,
      `    ax_${index}.set_ylabel(${py(metricColumn)}, fontsize=10)`,
      `    ax_${index}.set_title(${py(title)} + "  (densité & quartiles)", fontweight="bold", fontsize=11.5, pad=12)`,
      `else:`,
      `    ax_${index}.text(0.5, 0.5, "Données insuffisantes", ha="center", va="center")`,
      `    ax_${index}.set_title(${py(title)}, fontweight="bold", pad=10)`,
      `sns.despine(ax=ax_${index})`,
      `plt.tight_layout()`,
    ].join("\n");
  }

  // 6. Carte de dispersion géographique (longitude / latitude)
  if (type === "geo" && config.lonColumn && config.latColumn) {
    return [
      `# Graphique ${index + 1} : Répartition géographique (${config.lonColumn} × ${config.latColumn})`,
      `geo_df_${index} = df[[${py(config.lonColumn)}, ${py(config.latColumn)}${metricColumn ? `, ${py(metricColumn)}` : ""}]].apply(pd.to_numeric, errors="coerce").dropna().head(1200)`,
      `fig_${index}, ax_${index} = plt.subplots(figsize=(7.6, 4.4))`,
      `if len(geo_df_${index}):`,
      metricColumn
        ? `    sc_${index} = ax_${index}.scatter(geo_df_${index}[${py(config.lonColumn)}], geo_df_${index}[${py(config.latColumn)}], c=geo_df_${index}[${py(metricColumn)}], cmap="viridis", alpha=0.62, s=22, edgecolors="none")\n    plt.colorbar(sc_${index}, ax=ax_${index}, label=${py(metricColumn)})`
        : `    ax_${index}.scatter(geo_df_${index}[${py(config.lonColumn)}], geo_df_${index}[${py(config.latColumn)}], color="#5b46e8", alpha=0.55, s=20, edgecolors="none")`,
      `    ax_${index}.set_xlabel(${py(config.lonColumn)}, fontsize=10)`,
      `    ax_${index}.set_ylabel(${py(config.latColumn)}, fontsize=10)`,
      `    ax_${index}.set_title(${py(title)} + f"  (n={len(geo_df_${index}):,})", fontweight="bold", fontsize=11.5, pad=12)`,
      `else:`,
      `    ax_${index}.text(0.5, 0.5, "Coordonnées insuffisantes", ha="center", va="center")`,
      `    ax_${index}.set_title(${py(title)}, fontweight="bold", pad=10)`,
      `sns.despine(ax=ax_${index})`,
      `plt.tight_layout()`,
    ].join("\n");
  }

  // 7. Matrice de corrélation (triangle inférieur, 3+ variables numériques)
  if (type === "corr_matrix" && Array.isArray(config.numericColumns) && config.numericColumns.length >= 3) {
    const colsPy = JSON.stringify(config.numericColumns.slice(0, 8));
    return [
      `# Graphique ${index + 1} : Matrice de corrélation (Pearson)`,
      `corr_src_${index} = df[${colsPy}].apply(pd.to_numeric, errors="coerce").dropna(how="all")`,
      `corr_mat_${index} = corr_src_${index}.corr()`,
      `mask_${index} = np.triu(np.ones_like(corr_mat_${index}, dtype=bool))`,
      `fig_${index}, ax_${index} = plt.subplots(figsize=(7.6, 4.4))`,
      `if len(corr_mat_${index}) >= 2:`,
      `    sns.heatmap(corr_mat_${index}, mask=mask_${index}, annot=True, fmt=".2f", cmap="RdBu_r", vmin=-1, vmax=1, linewidths=0.6, linecolor="white", ax=ax_${index})`,
      `    ax_${index}.set_title(${py(title)}, fontweight="bold", fontsize=11.5, pad=12)`,
      `else:`,
      `    ax_${index}.text(0.5, 0.5, "Données numériques insuffisantes", ha="center", va="center")`,
      `    ax_${index}.set_title(${py(title)}, fontweight="bold", pad=10)`,
      `plt.tight_layout()`,
    ].join("\n");
  }

  if (!group) {
    return [
      `# Graphique ${index + 1} : Synthèse (Matplotlib)`,
      `fig_${index}, ax_${index} = plt.subplots(figsize=(7.0, 3.6))`,
      `sns.barplot(x=["Total"], y=[int(len(df))], color="#5b46e8", ax=ax_${index})`,
      `ax_${index}.set_ylabel("Lignes")`,
      `ax_${index}.set_title(${py(title)}, fontweight="bold", pad=10)`,
      `sns.despine(ax=ax_${index})`,
      `plt.tight_layout()`,
    ].join("\n");
  }

  const grouping = `df.groupby(${py(group)}, dropna=False)`;
  let grouped;
  if (aggregation === "count" || !metricColumn) grouped = `${grouping}.size().reset_index(name="value")`;
  else if (aggregation === "distinct") grouped = `${grouping}[${py(metricColumn)}].nunique().reset_index(name="value")`;
  else if (aggregation === "median") grouped = `${grouping}[${py(metricColumn)}].median().reset_index(name="value")`;
  else if (aggregation === "mean") grouped = `${grouping}[${py(metricColumn)}].mean().reset_index(name="value")`;
  else grouped = `${grouping}[${py(metricColumn)}].sum().reset_index(name="value")`;

  const sort = (type === "line" || type === "area")
    ? `grouped_${index} = grouped_${index}.sort_values(${py(group)}).tail(28)`
    : `grouped_${index} = grouped_${index}.sort_values("value", ascending=False).head(10)`;

  const refLabel = aggregation === "median" ? "Médiane globale" : (aggregation === "mean" ? "Moyenne globale" : "Moyenne");
  const refCalcLine = (metricColumn && (aggregation === "median" || aggregation === "mean"))
    ? `ref_src_${index} = pd.to_numeric(df[${py(metricColumn)}], errors="coerce").dropna()\nref_val_${index} = float(ref_src_${index}.${aggregation === "median" ? "median" : "mean"}()) if len(ref_src_${index}) else 0.0`
    : `ref_val_${index} = float(grouped_${index}["value"].mean()) if len(grouped_${index}) else 0.0`;

  const base = [
    `# Graphique ${index + 1} : ${type} enrichi (Seaborn / Matplotlib)`,
    pyFmtHelper(index),
    `grouped_${index} = ${grouped}`,
    `grouped_${index}[${py(group)}] = grouped_${index}[${py(group)}].fillna("(vide)").astype(str)`,
    `grouped_${index}["value"] = pd.to_numeric(grouped_${index}["value"], errors="coerce").fillna(0.0)`,
    sort,
    `total_v_${index} = float(grouped_${index}["value"].sum()) or 1.0`,
    refCalcLine,
    `fig_${index}, ax_${index} = plt.subplots(figsize=(7.6, 4.2))`,
  ];

  if (type === "line" || type === "area") {
    base.push(
      `if len(grouped_${index}):`,
      `    seq_x_${index} = list(range(len(grouped_${index})))`,
      `    seq_y_${index} = grouped_${index}["value"].tolist()`,
      `    seq_lbl_${index} = grouped_${index}[${py(group)}].tolist()`,
      `    ax_${index}.fill_between(seq_x_${index}, seq_y_${index}, alpha=0.18, color="#5b46e8")`,
      `    ax_${index}.plot(seq_x_${index}, seq_y_${index}, marker="o", markersize=4.5, linewidth=2.3, color="#5b46e8", label=${py(yLabel)})`,
      `    if len(seq_y_${index}) >= 5:`,
      `        ma_${index} = [sum(seq_y_${index}[max(0, k - 2):k + 1]) / len(seq_y_${index}[max(0, k - 2):k + 1]) for k in range(len(seq_y_${index}))]`,
      `        ax_${index}.plot(seq_x_${index}, ma_${index}, linestyle="--", linewidth=1.8, color="#0ea5e9", label="Tendance (MM3)")`,
      `    peak_i_${index} = max(range(len(seq_y_${index})), key=lambda k: seq_y_${index}[k])`,
      `    ax_${index}.scatter([peak_i_${index}], [seq_y_${index}[peak_i_${index}]], color="#dc2626", s=60, zorder=5)`,
      `    ax_${index}.text(peak_i_${index}, seq_y_${index}[peak_i_${index}], f"  Pic : {dc_fmt_${index}(seq_y_${index}[peak_i_${index}])}", fontsize=8.5, fontweight="bold", color="#dc2626", va="bottom")`,
      `    ax_${index}.yaxis.set_major_formatter(dc_fmt_${index})`,
      `    step_${index} = max(1, len(seq_x_${index}) // 8)`,
      `    ax_${index}.set_xticks(seq_x_${index}[::step_${index}])`,
      `    ax_${index}.set_xticklabels([seq_lbl_${index}[k] for k in seq_x_${index}[::step_${index}]], rotation=28, ha="right", fontsize=9)`,
      `    ax_${index}.legend(frameon=False, fontsize=9)`,
      `    ax_${index}.set_xlabel(${py(xLabel)}, fontsize=10)`,
      `    ax_${index}.set_ylabel(${py(yLabel)}, fontsize=10)`,
      `else:`,
      `    ax_${index}.text(0.5, 0.5, "Aucune donnée", ha="center", va="center")`,
    );
  } else if (type === "pie" || type === "donut") {
    const wedge = type === "donut" ? `, wedgeprops={"width": 0.44, "edgecolor": "white"}` : `, wedgeprops={"edgecolor": "white"}`;
    base.push(
      `pie_data_${index} = grouped_${index}[grouped_${index}["value"] > 0].head(8)`,
      `if len(pie_data_${index}):`,
      `    pie_vals_${index} = pie_data_${index}["value"].tolist()`,
      `    pie_total_${index} = sum(pie_vals_${index}) or 1.0`,
      `    pie_names_${index} = pie_data_${index}[${py(group)}].tolist()`,
      `    pie_legend_${index} = [f"{lbl} ({100.0 * val / pie_total_${index}:.1f}%)" for lbl, val in zip(pie_names_${index}, pie_vals_${index})]`,
      `    wedges_${index}, texts_${index}, auto_${index} = ax_${index}.pie(pie_vals_${index}, autopct=lambda p: f"{p:.1f}%" if p >= 4 else "", pctdistance=0.78 if ${type === "donut" ? "True" : "False"} else 0.62, startangle=90, colors=${PALETTE_EXPR}[:len(pie_data_${index})]${wedge})`,
      `    ax_${index}.legend(wedges_${index}, pie_legend_${index}, loc="center left", bbox_to_anchor=(1.02, 0.5), frameon=False, fontsize=9)`,
      `else:`,
      `    ax_${index}.text(0.5, 0.5, "Aucune valeur positive", ha="center", va="center")`,
    );
  } else if (type === "hbar") {
    const isCentral = aggregation === "mean" || aggregation === "median";
    const labelExpr = isCentral
      ? `f" {dc_fmt_${index}(val_${index})}"`
      : `f" {dc_fmt_${index}(val_${index})} ({pct_${index}:.1f}%)"`;
    base.push(
      `if len(grouped_${index}):`,
      `    sns.barplot(data=grouped_${index}, y=${py(group)}, x="value", palette=${PALETTE_EXPR}, ax=ax_${index})`,
      `    ax_${index}.axvline(ref_val_${index}, color="#dc2626", linestyle="--", linewidth=1.5, label=f"${refLabel} : {dc_fmt_${index}(ref_val_${index})}")`,
      `    ax_${index}.xaxis.set_major_formatter(dc_fmt_${index})`,
      `    for pos_${index}, val_${index} in enumerate(grouped_${index}["value"].tolist()):`,
      `        pct_${index} = 100.0 * val_${index} / total_v_${index}`,
      `        ax_${index}.text(val_${index}, pos_${index}, ${labelExpr}, va="center", fontsize=8.5, color="#334155")`,
      `    ax_${index}.legend(frameon=False, fontsize=8.5, loc="lower right")`,
      `    ax_${index}.set_xlabel(${py(yLabel)}, fontsize=10)`,
      `    ax_${index}.set_ylabel(${py(xLabel)}, fontsize=10)`,
      `else:`,
      `    ax_${index}.text(0.5, 0.5, "Aucune donnée", ha="center", va="center")`,
    );
  } else {
    const isCentral = aggregation === "mean" || aggregation === "median";
    const hLabelExpr = isCentral
      ? `f" {dc_fmt_${index}(val_${index})}"`
      : `f" {dc_fmt_${index}(val_${index})} ({pct_${index}:.1f}%)"`;
    const vLabelExpr = isCentral
      ? `f"{dc_fmt_${index}(val_${index})}"`
      : `f"{dc_fmt_${index}(val_${index})} ({pct_${index}:.1f}%)"`;
    base.push(
      `if len(grouped_${index}):`,
      `    use_h_${index} = len(grouped_${index}) > 5`,
      `    if use_h_${index}:`,
      `        sns.barplot(data=grouped_${index}, y=${py(group)}, x="value", palette=${PALETTE_EXPR}, ax=ax_${index})`,
      `        ax_${index}.axvline(ref_val_${index}, color="#dc2626", linestyle="--", linewidth=1.5, label=f"${refLabel} : {dc_fmt_${index}(ref_val_${index})}")`,
      `        ax_${index}.xaxis.set_major_formatter(dc_fmt_${index})`,
      `        for pos_${index}, val_${index} in enumerate(grouped_${index}["value"].tolist()):`,
      `            pct_${index} = 100.0 * val_${index} / total_v_${index}`,
      `            ax_${index}.text(val_${index}, pos_${index}, ${hLabelExpr}, va="center", fontsize=8.5, color="#334155")`,
      `        ax_${index}.set_xlabel(${py(yLabel)}, fontsize=10)`,
      `        ax_${index}.set_ylabel(${py(xLabel)}, fontsize=10)`,
      `    else:`,
      `        sns.barplot(data=grouped_${index}, x=${py(group)}, y="value", palette=${PALETTE_EXPR}, ax=ax_${index})`,
      `        ax_${index}.axhline(ref_val_${index}, color="#dc2626", linestyle="--", linewidth=1.5, label=f"${refLabel} : {dc_fmt_${index}(ref_val_${index})}")`,
      `        ax_${index}.yaxis.set_major_formatter(dc_fmt_${index})`,
      `        for pos_${index}, val_${index} in enumerate(grouped_${index}["value"].tolist()):`,
      `            pct_${index} = 100.0 * val_${index} / total_v_${index}`,
      `            ax_${index}.text(pos_${index}, val_${index}, ${vLabelExpr}, ha="center", va="bottom", fontsize=9, fontweight="bold")`,
      `        ax_${index}.set_xlabel(${py(xLabel)}, fontsize=10)`,
      `        ax_${index}.set_ylabel(${py(yLabel)}, fontsize=10)`,
      `    ax_${index}.legend(frameon=False, fontsize=8.5)`,
      `else:`,
      `    ax_${index}.text(0.5, 0.5, "Aucune donnée", ha="center", va="center")`,
    );
  }

  base.push(
    `ax_${index}.set_title(${py(title)}, fontweight="bold", fontsize=11.5, pad=12)`,
    type === "pie" || type === "donut" ? `# Pas de despine pour un diagramme circulaire` : `sns.despine(ax=ax_${index})`,
    `plt.tight_layout()`,
  );
  return base.join("\n");
}

function selectAdaptiveExtraCharts(columns, group, metric, primaryType = "bar") {
  const extras = [];
  const usedKeys = new Set([`${group || ""}:${metric || ""}`]);
  const meaningfulNums = columns.meaningfulNumeric || columns.numeric;

  // 1. Carte géographique si latitude & longitude sont présentes
  const latCol = meaningfulNums.find((c) => /^lat(itude)?$/i.test(c.name));
  const lonCol = meaningfulNums.find((c) => /^lon(g|gitude)?$|^lng$/i.test(c.name));
  if (latCol && lonCol) {
    extras.push({
      groupColumn: "",
      latColumn: latCol.name,
      lonColumn: lonCol.name,
      chartType: "geo",
      title: `Répartition géographique${metric ? ` · ${metric}` : ""}`,
    });
  }

  // 2. Évolution temporelle si colonne date/année distincte
  const timeColumn = columns.time.find((c) => c.name !== group);
  if (timeColumn && extras.length < 3) {
    extras.push({
      groupColumn: timeColumn.name,
      chartType: "line",
      title: metric ? `Évolution de ${metric} par ${timeColumn.name}` : `Volume par ${timeColumn.name}`,
    });
  }

  // 3. Dimension géographique / métier complémentaire (ex. state, town, city, title) pour les mesures de prix
  const altGeoCat = metric && isMedianMeasure(metric)
    ? columns.groups.find((c) => !columns.time.includes(c)
      && c.name !== group
      && !GEO_CAT_HINT.test(group || "")
      && GEO_CAT_HINT.test(c.name))
      || columns.groups.find((c) => !columns.time.includes(c)
        && c.name !== group
        && (columns.profile[c.name]?.distinct_count ?? 0) >= 2
        && (columns.profile[c.name]?.distinct_count ?? 0) <= 12)
    : null;
  if (extras.length < 3 && metric && altGeoCat) {
    extras.push({
      groupColumn: altGeoCat.name,
      chartType: "hbar",
      title: `Top ${Math.min(10, Number(columns.profile[altGeoCat.name]?.distinct_count ?? 10))} · Médiane ${metric} par ${altGeoCat.name}`,
    });
    usedKeys.add(`${altGeoCat.name}:${metric}`);
  }

  // 4. Densité par catégorie (violinplot) ou distribution (histogram + KDE)
  const lowCardCat = columns.groups.find((c) => !columns.time.includes(c)
    && c.name !== group
    && !usedKeys.has(`${c.name}:${metric}`)
    && (columns.profile[c.name]?.distinct_count ?? 99) >= 2
    && (columns.profile[c.name]?.distinct_count ?? 99) <= 6)
    || (primaryType === "scatter" && group
      && columns.groups.some((c) => c.name === group && !columns.time.includes(c))
      && (columns.profile[group]?.distinct_count ?? 99) >= 2
      && (columns.profile[group]?.distinct_count ?? 99) <= 6
      ? columns.groups.find((c) => c.name === group)
      : null);
  if (extras.length < 3 && metric && lowCardCat) {
    extras.push({
      groupColumn: lowCardCat.name,
      chartType: "violin",
      title: `Densité de ${metric} par ${lowCardCat.name}`,
    });
    usedKeys.add(`${lowCardCat.name}:${metric}`);
  } else if (extras.length < 3 && metric) {
    extras.push({
      groupColumn: "",
      chartType: "histogram",
      title: `Distribution statistique · ${metric}`,
    });
  }

  // 4. Corrélation (matrice sans ID si 3+ numériques, régression si 2), sinon heatmap croisée, sinon hbar
  const nonGeoNums = meaningfulNums.filter((c) => c.name !== latCol?.name && c.name !== lonCol?.name);
  if (extras.length < 3 && nonGeoNums.length >= 3) {
    extras.push({
      groupColumn: "",
      chartType: "corr_matrix",
      numericColumns: nonGeoNums.slice(0, 8).map((c) => c.name),
      title: "Corrélations entre variables numériques",
    });
  } else if (extras.length < 3 && nonGeoNums.length === 2 && primaryType !== "scatter") {
    extras.push({
      groupColumn: nonGeoNums[0].name,
      xColumn: nonGeoNums[0].name,
      metricColumn: nonGeoNums[1].name,
      chartType: "scatter",
      title: `Relation · ${nonGeoNums[0].name} vs ${nonGeoNums[1].name}`,
    });
  } else if (extras.length < 3) {
    const heatCats = columns.groups.filter((c) => !columns.time.includes(c)
      && c.name !== group
      && (columns.profile[c.name]?.distinct_count ?? 99) >= 2
      && (columns.profile[c.name]?.distinct_count ?? 99) <= 25);
    if (heatCats.length >= 2) {
      extras.push({
        groupColumn: heatCats[0].name,
        secondaryGroup: heatCats[1].name,
        chartType: "heatmap",
        title: `Matrice croisée · ${heatCats[0].name} × ${heatCats[1].name}`,
      });
    } else if (heatCats.length === 1 && !usedKeys.has(`${heatCats[0].name}:${metric}`)) {
      extras.push({
        groupColumn: heatCats[0].name,
        chartType: "hbar",
        title: metric ? `${metric} par ${heatCats[0].name}` : `Répartition par ${heatCats[0].name}`,
      });
    }
  }

  // 5. Complément boxplot sur une autre mesure numérique si on est sur un dataset de type Iris
  if (extras.length < 3 && lowCardCat && nonGeoNums.length >= 2) {
    const altMetric = nonGeoNums.find((c) => c.name !== metric);
    if (altMetric) {
      extras.push({
        groupColumn: lowCardCat.name,
        metricColumn: altMetric.name,
        chartType: "boxplot",
        title: `Dispersion de ${altMetric.name} par ${lowCardCat.name}`,
      });
    }
  }

  return extras.slice(0, 3);
}

export function buildDashboardCode(inspection, config) {
  const columns = inferDashboardColumns(inspection);
  const requestedChartType = config.chartType || "bar";
  const selectedAggregation = String(config.metricKey || "").split(":", 1)[0];
  const configuredColumn = columns.schema.some((column) => column.name === config.metricColumn);
  const metric = selectedAggregation === "count" ? ""
    : selectedAggregation === "distinct" && configuredColumn ? config.metricColumn
    : columns.numeric.some((column) => column.name === config.metricColumn)
      ? config.metricColumn : columns.measure?.name || "";
  const groupAllowed = requestedChartType === "scatter" && !config.hueColumn
    ? columns.meaningfulNumeric.some((column) => column.name === config.groupColumn)
    : columns.groups.some((column) => column.name === config.groupColumn);
  const group = groupAllowed
    ? config.groupColumn : columns.groups[0]?.name || "";
  const sections = [
    "# Calculs exécutés dans Pyodide (Pandas / Seaborn / Matplotlib).",
    `# Filtres structurés : ${JSON.stringify(config.filters || [])}`,
    "excluded_suspects = 0",
  ];
  if (config.excludeSuspects && Array.isArray(inspection?.suspect_rules) && inspection.suspect_rules.length) {
    sections.push("suspect_mask = pd.Series(False, index=df.index)");
    for (const rule of inspection.suspect_rules) {
      if (rule.kind === "missing_any") {
        sections.push("suspect_mask = suspect_mask | df.isna().any(axis=1)");
      } else if (rule.kind === "invalid_date" && columns.schema.some((column) => column.name === rule.column)) {
        sections.push(`suspect_values = pd.to_datetime(df[${py(rule.column)}], errors="coerce", dayfirst=True)`);
        sections.push(`suspect_mask = suspect_mask | (df[${py(rule.column)}].notna() & suspect_values.isna())`);
      } else if (rule.kind === "invalid_numeric" && columns.schema.some((column) => column.name === rule.column)) {
        sections.push(`suspect_values = pd.to_numeric(df[${py(rule.column)}].astype("string").str.replace(",", ".", regex=False), errors="coerce")`);
        sections.push(`suspect_mask = suspect_mask | (df[${py(rule.column)}].notna() & suspect_values.isna())`);
      } else if (rule.kind === "numeric_outlier" && columns.schema.some((column) => column.name === rule.column)
          && Number.isFinite(rule.lower) && Number.isFinite(rule.upper)) {
        sections.push(`suspect_values = pd.to_numeric(df[${py(rule.column)}].astype("string").str.replace(",", ".", regex=False), errors="coerce")`);
        sections.push(`suspect_mask = suspect_mask | (suspect_values.notna() & ((suspect_values < ${Number(rule.lower)}) | (suspect_values > ${Number(rule.upper)})))`);
      }
    }
    sections.push("excluded_suspects = int(suspect_mask.sum())");
    sections.push("df = df.loc[~suspect_mask].copy()");
  }
  sections.push(
    "row_count = int(len(df))",
    `kpis.append({"id": "count:__rows__", "label": ${py(/order|commande/i.test(columns.schema.map((column) => column.name).join(" ")) ? "Commandes" : "Lignes analysées")}, "value": row_count, "unit": "", "detail": "Nombre de lignes après filtre", "question": "Nombre de lignes du dataset après filtre", "aggregation": "count", "metric_column": ""})`,
  );
  const numericMetric = columns.measure?.name || "";
  if (numericMetric) {
    const additive = isAdditiveMeasure(numericMetric);
    sections.push(`metric_values = pd.to_numeric(df[${py(numericMetric)}], errors="coerce").dropna()`);
    if (additive) {
      sections.push(`kpis.append({"id": ${py(`sum:${numericMetric}`)}, "label": ${py(metricLabel({ name: numericMetric }, "sum"))}, "value": float(metric_values.sum()), "unit": ${py(unitFor())}, "detail": "Somme calculée sur les lignes filtrées", "question": ${py(`Somme de ${numericMetric}`)}, "aggregation": "sum", "metric_column": ${py(numericMetric)}})`);
    }
    sections.push(`kpis.append({"id": ${py(`mean:${numericMetric}`)}, "label": ${py(MONEY_HINT.test(numericMetric) ? "Panier moyen" : `Moyenne · ${numericMetric}`)}, "value": float(metric_values.mean()) if len(metric_values) else 0.0, "unit": ${py(unitFor())}, "detail": "Moyenne calculée sur les valeurs numériques présentes", "question": ${py(`Moyenne de ${numericMetric}`)}, "aggregation": "mean", "metric_column": ${py(numericMetric)}})`);
    if (!additive) {
      sections.push(`kpis.append({"id": ${py(`median:${numericMetric}`)}, "label": ${py(`Médiane · ${numericMetric}`)}, "value": float(metric_values.median()) if len(metric_values) else 0.0, "unit": ${py(unitFor())}, "detail": "Médiane calculée sur les valeurs numériques présentes", "question": ${py(`Médiane de ${numericMetric}`)}, "aggregation": "median", "metric_column": ${py(numericMetric)}})`);
    }
  }
  const usefulDistinct = columns.groups.find((column) => /region|région|country|pays|zone|geograph/i.test(column.name))
    || columns.groups.find((column) => /product|produit|sku|article|item|species|espece|espèce|class|classe/i.test(column.name));
  if (usefulDistinct) {
    const distinctLabel = /region|région|country|pays|zone|geograph/i.test(usefulDistinct.name)
      ? "Régions actives"
      : /species|espece|espèce|class|classe/i.test(usefulDistinct.name)
        ? "Catégories distinctes"
        : "Produits distincts";
    sections.push(`kpis.append({"id": ${py(`distinct:${usefulDistinct.name}`)}, "label": ${py(distinctLabel)}, "value": int(df[${py(usefulDistinct.name)}].nunique()), "unit": "", "detail": ${py(`Nombre de valeurs distinctes dans ${usefulDistinct.name}`)}, "question": ${py(`Nombre de valeurs distinctes de ${usefulDistinct.name}`)}, "aggregation": "distinct", "metric_column": ${py(usefulDistinct.name)}})`);
  }

  // Suite de 4 visualisations complémentaires & analytiques
  const primaryType = config.chartType || (metric ? "bar" : "hbar");
  const chartConfigs = [{
    groupColumn: group,
    chartType: primaryType,
    metricColumn: metric,
    metricKey: config.metricKey,
    ...(primaryType === "scatter" ? { xColumn: config.xColumn, hueColumn: config.hueColumn } : {}),
  }];

  const requestedCharts = (config.extraCharts || []).slice(0, 3);
  if (requestedCharts.length) {
    chartConfigs.push(...requestedCharts);
  } else {
    chartConfigs.push(...selectAdaptiveExtraCharts(columns, group, metric, primaryType));
  }

  chartConfigs.slice(0, 4).forEach((chart, index) => {
    const chartMetric = chart.metricColumn === "" ? "" : columns.numeric.find((column) => column.name === chart.metricColumn)?.name || metric;
    const chartMetricKey = chart.metricKey || config.metricKey;
    if (chart.chartType === "scatter") {
      const scatterX = chart.xColumn || (columns.meaningfulNumeric.some((column) => column.name === chart.groupColumn)
        ? chart.groupColumn : columns.meaningfulNumeric.find((column) => column.name !== chartMetric)?.name);
      const usable = !scatterX
        ? { ...chart, chartType: group ? "bar" : "histogram" }
        : { ...chart, xColumn: scatterX };
      sections.push(chartBlock(usable, chartMetric, index, chartMetricKey));
    } else {
      sections.push(chartBlock(chart, chartMetric, index, chartMetricKey));
    }
  });
  sections.push('result = {"lignes": row_count, "apercu": df.iloc[:20, :12].fillna("").astype(str).to_dict("records"), "indicateurs": kpis, "graphiques": len(plt.get_fignums()), "lignes_suspectes_exclues": excluded_suspects}');
  return sections.join("\n\n");
}

export function buildDashboardChartCodes(inspection, config) {
  const columns = inferDashboardColumns(inspection);
  const requestedChartType = config.chartType || "bar";
  const selectedAggregation = String(config.metricKey || "").split(":", 1)[0];
  const configuredColumn = columns.schema.some((column) => column.name === config.metricColumn);
  const metric = selectedAggregation === "count" ? ""
    : selectedAggregation === "distinct" && configuredColumn ? config.metricColumn
    : columns.numeric.some((column) => column.name === config.metricColumn)
      ? config.metricColumn : columns.measure?.name || "";
  const groupAllowed = requestedChartType === "scatter" && !config.hueColumn
    ? columns.meaningfulNumeric.some((column) => column.name === config.groupColumn)
    : columns.groups.some((column) => column.name === config.groupColumn);
  const group = groupAllowed ? config.groupColumn : columns.groups[0]?.name || "";

  const headerLines = [
    "# Script autonome pour ce graphique (Pandas / Seaborn / Matplotlib).",
    `# Filtres structurés : ${JSON.stringify(config.filters || [])}`,
  ];
  if (config.excludeSuspects && Array.isArray(inspection?.suspect_rules) && inspection.suspect_rules.length) {
    headerLines.push("suspect_mask = pd.Series(False, index=df.index)");
    for (const rule of inspection.suspect_rules) {
      if (rule.kind === "missing_any") {
        headerLines.push("suspect_mask = suspect_mask | df.isna().any(axis=1)");
      } else if (rule.kind === "invalid_date" && columns.schema.some((column) => column.name === rule.column)) {
        headerLines.push(`suspect_values = pd.to_datetime(df[${py(rule.column)}], errors="coerce", dayfirst=True)`);
        headerLines.push(`suspect_mask = suspect_mask | (df[${py(rule.column)}].notna() & suspect_values.isna())`);
      } else if (rule.kind === "invalid_numeric" && columns.schema.some((column) => column.name === rule.column)) {
        headerLines.push(`suspect_values = pd.to_numeric(df[${py(rule.column)}].astype("string").str.replace(",", ".", regex=False), errors="coerce")`);
        headerLines.push(`suspect_mask = suspect_mask | (df[${py(rule.column)}].notna() & suspect_values.isna())`);
      } else if (rule.kind === "numeric_outlier" && columns.schema.some((column) => column.name === rule.column)
          && Number.isFinite(rule.lower) && Number.isFinite(rule.upper)) {
        headerLines.push(`suspect_values = pd.to_numeric(df[${py(rule.column)}].astype("string").str.replace(",", ".", regex=False), errors="coerce")`);
        headerLines.push(`suspect_mask = suspect_mask | (suspect_values.notna() & ((suspect_values < ${Number(rule.lower)}) | (suspect_values > ${Number(rule.upper)})))`);
      }
    }
    headerLines.push("df = df.loc[~suspect_mask].copy()");
  }

  const primaryType = config.chartType || (metric ? "bar" : "hbar");
  const chartConfigs = [{
    groupColumn: group,
    chartType: primaryType,
    metricColumn: metric,
    metricKey: config.metricKey,
    ...(primaryType === "scatter" ? { xColumn: config.xColumn, hueColumn: config.hueColumn } : {}),
  }];
  const requestedCharts = (config.extraCharts || []).slice(0, 3);
  if (requestedCharts.length) {
    chartConfigs.push(...requestedCharts);
  } else {
    chartConfigs.push(...selectAdaptiveExtraCharts(columns, group, metric, primaryType));
  }

  return chartConfigs.slice(0, 4).map((chart) => {
    const chartMetric = chart.metricColumn === "" ? "" : columns.numeric.find((column) => column.name === chart.metricColumn)?.name || metric;
    const chartMetricKey = chart.metricKey || config.metricKey;
    let usable = chart;
    if (chart.chartType === "scatter") {
      const scatterX = chart.xColumn || (columns.meaningfulNumeric.some((column) => column.name === chart.groupColumn)
        ? chart.groupColumn : columns.meaningfulNumeric.find((column) => column.name !== chartMetric)?.name);
      usable = !scatterX
        ? { ...chart, chartType: group ? "bar" : "histogram" }
        : { ...chart, xColumn: scatterX };
    }
    return [
      ...headerLines,
      "",
      chartBlock(usable, chartMetric, 0, chartMetricKey),
      "",
      'result = {"lignes": int(len(df)), "graphiques": len(plt.get_fignums())}',
    ].join("\n");
  });
}

export function initialChartConfigs(inspection, config) {
  const columns = inferDashboardColumns(inspection);
  const group = columns.schema.find((column) => column.name === config.groupColumn)?.name || columns.groups[0]?.name || "";
  const type = config.chartType || (columns.time.some((column) => column.name === group) ? "line" : "bar");
  const configs = [{ groupColumn: group, chartType: type }];
  for (const column of columns.groups.filter((item) => item.name !== group).slice(0, 3)) {
    configs.push({ groupColumn: column.name, chartType: columns.time.includes(column) ? "line" : "bar" });
  }
  if (configs.length === 1 && columns.measure) configs.push({ groupColumn: group, chartType: "histogram", title: `Distribution · ${columns.measure.name}` });
  return configs;
}
