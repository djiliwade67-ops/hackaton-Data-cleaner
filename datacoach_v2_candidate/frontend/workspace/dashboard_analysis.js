const MONEY_HINT = /amount|montant|revenue|sales|chiffre|price|prix|cost|cout|profit|total|valeur/i;
const CATEGORY_ROLES = new Set(["category", "candidate"]);
const PALETTE_EXPR = '["#5b46e8", "#7c6bf3", "#3b82f6", "#0ea5e9", "#14b8a6", "#6366f1", "#8b5cf6", "#38bdf8", "#64748b", "#94a3b8"]';

export function inferDashboardColumns(inspection) {
  const schema = Array.isArray(inspection?.schema) ? inspection.schema : [];
  const roles = inspection?.semantic_map || {};
  const profile = inspection?.profile || {};
  const numeric = schema.filter((column) => ["integer", "number"].includes(column.physical_type));
  const measures = numeric.filter((column) => roles[column.name]?.role === "measure");
  const time = schema.filter((column) => roles[column.name]?.role === "time" || column.physical_type === "datetime"
    || /year|annee|année|date/i.test(column.name));
  const categorical = schema.filter((column) => {
    const role = roles[column.name]?.role;
    return column.physical_type === "string" && CATEGORY_ROLES.has(role)
      && (profile[column.name]?.distinct_count ?? 0) > 0;
  });
  const fallbackCategories = schema.filter((column) => column.physical_type === "string"
    && !["identifier", "time"].includes(roles[column.name]?.role)
    && (profile[column.name]?.distinct_count ?? 0) > 0);
  const moneyMeasure = numeric.find((column) => MONEY_HINT.test(column.name));
  const meaningfulNumeric = numeric.filter((column) => !["identifier", "time"].includes(roles[column.name]?.role)
    && !/^(id|uuid|code|reference|ref)(_|$)/i.test(column.name));
  const measure = moneyMeasure || measures[0] || meaningfulNumeric[0] || null;
  const groups = [...new Map([...categorical, ...fallbackCategories, ...time]
    .filter((column) => column.name !== measure?.name)
    .map((column) => [column.name, column])).values()];
  return { schema, numeric, time, groups, measure, profile };
}

export function createDashboardConfig(inspection) {
  const columns = inferDashboardColumns(inspection);
  const preferred = columns.groups.find((column) => /canal|channel/i.test(column.name))
    || columns.groups.find((column) => /region|région|country|pays/i.test(column.name))
    || columns.groups.find((column) => !columns.time.includes(column))
    || columns.time[0] || null;
  const group = preferred;
  const chartType = group && columns.time.includes(group) ? "line" : "bar";
  return {
    metricKey: columns.measure ? `sum:${columns.measure.name}` : "count:__rows__",
    metricColumn: columns.measure?.name || "",
    groupColumn: group?.name || "",
    chartType,
    filters: [],
    extraCharts: [],
  };
}

function py(value) { return JSON.stringify(String(value)); }
function metricLabel(column) {
  if (!column) return "Volume";
  return MONEY_HINT.test(column.name) ? "Chiffre d’affaires" : `Total · ${column.name}`;
}
function unitFor() { return ""; }

function chartBlock(config, metricColumn, index, metricKey) {
  const group = config.groupColumn;
  const type = config.chartType || "bar";
  const yLabel = metricColumn ? metricLabel({ name: metricColumn }) : "Nombre de lignes";
  const xLabel = config.xColumn || group || metricColumn || "Catégorie";
  const title = config.title || (type === "histogram" ? `Distribution · ${metricColumn || "lignes"}` :
    type === "boxplot" ? `Dispersion de ${metricColumn} par ${group}` :
    type === "heatmap" ? `Croisement · ${group} × ${config.secondaryGroup}` :
    `${yLabel} par ${group || "groupe"}`);

  // 1. Distribution enrichie : Histogramme + KDE + Moyenne + Médiane + stats
  if (type === "histogram" && metricColumn) {
    return [
      `# Graphique ${index + 1} : Distribution statistique (Seaborn / Matplotlib)`,
      `values_${index} = pd.to_numeric(df[${py(metricColumn)}], errors="coerce").dropna()`,
      `fig_${index}, ax_${index} = plt.subplots(figsize=(7.6, 4.1))`,
      `if len(values_${index}):`,
      `    mean_v_${index} = float(values_${index}.mean())`,
      `    med_v_${index} = float(values_${index}.median())`,
      `    std_v_${index} = float(values_${index}.std()) if len(values_${index}) > 1 else 0.0`,
      `    sns.histplot(values_${index}, bins=min(22, max(6, int(values_${index}.nunique()))), kde=bool(values_${index}.nunique() > 2), color="#5b46e8", alpha=0.45, edgecolor="white", ax=ax_${index})`,
      `    ax_${index}.axvline(mean_v_${index}, color="#dc2626", linestyle="--", linewidth=1.9, label=f"Moyenne : {mean_v_${index}:,.1f}")`,
      `    ax_${index}.axvline(med_v_${index}, color="#0ea5e9", linestyle="-", linewidth=1.9, label=f"Médiane : {med_v_${index}:,.1f}")`,
      `    ax_${index}.legend(frameon=False, fontsize=9)`,
      `    ax_${index}.set_xlabel(${py(metricColumn)}, fontsize=10)`,
      `    ax_${index}.set_ylabel("Fréquence", fontsize=10)`,
      `    ax_${index}.set_title(${py(title)} + f"  (n={len(values_${index}):,}, σ={std_v_${index}:,.1f})", fontweight="bold", fontsize=11.5, pad=12)`,
      `else:`,
      `    ax_${index}.text(0.5, 0.5, "Aucune valeur numérique exploitable", ha="center", va="center")`,
      `    ax_${index}.set_title(${py(title)}, fontweight="bold", pad=10)`,
      `sns.despine(ax=ax_${index})`,
      `plt.tight_layout()`,
    ].join("\n");
  }

  // 2. Nuage de points avec régression linéaire + corrélation Pearson r
  if (type === "scatter" && metricColumn && config.xColumn) {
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
      `box_df_${index} = df[[${py(group)}, ${py(metricColumn)}]].copy()`,
      `box_df_${index}[${py(metricColumn)}] = pd.to_numeric(box_df_${index}[${py(metricColumn)}], errors="coerce")`,
      `box_df_${index} = box_df_${index}.dropna()`,
      `top_cats_${index} = box_df_${index}[${py(group)}].astype(str).value_counts().head(8).index.tolist()`,
      `box_df_${index} = box_df_${index}[box_df_${index}[${py(group)}].astype(str).isin(top_cats_${index})]`,
      `fig_${index}, ax_${index} = plt.subplots(figsize=(7.6, 4.2))`,
      `if len(box_df_${index}):`,
      `    sns.boxplot(data=box_df_${index}, x=${py(group)}, y=${py(metricColumn)}, palette=${PALETTE_EXPR}, showfliers=True, ax=ax_${index})`,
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
  const aggregation = String(metricKey || "").split(":", 1)[0];
  let grouped;
  if (aggregation === "count" || !metricColumn) grouped = `${grouping}.size().reset_index(name="value")`;
  else if (aggregation === "distinct") grouped = `${grouping}[${py(metricColumn)}].nunique().reset_index(name="value")`;
  else if (aggregation === "mean") grouped = `${grouping}[${py(metricColumn)}].mean().reset_index(name="value")`;
  else grouped = `${grouping}[${py(metricColumn)}].sum().reset_index(name="value")`;

  const sort = (type === "line" || type === "area")
    ? `grouped_${index} = grouped_${index}.sort_values(${py(group)}).tail(28)`
    : `grouped_${index} = grouped_${index}.sort_values("value", ascending=False).head(10)`;

  const base = [
    `# Graphique ${index + 1} : ${type} enrichi (Seaborn / Matplotlib)`,
    `grouped_${index} = ${grouped}`,
    `grouped_${index}[${py(group)}] = grouped_${index}[${py(group)}].fillna("(vide)").astype(str)`,
    `grouped_${index}["value"] = pd.to_numeric(grouped_${index}["value"], errors="coerce").fillna(0.0)`,
    sort,
    `total_v_${index} = float(grouped_${index}["value"].sum()) or 1.0`,
    `mean_grp_${index} = float(grouped_${index}["value"].mean()) if len(grouped_${index}) else 0.0`,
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
      `    ax_${index}.text(peak_i_${index}, seq_y_${index}[peak_i_${index}], f"  Pic : {seq_y_${index}[peak_i_${index}]:,.0f}", fontsize=8.5, fontweight="bold", color="#dc2626", va="bottom")`,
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
      `    ax_${index}.pie(pie_data_${index}["value"], labels=pie_data_${index}[${py(group)}].tolist(), autopct="%1.1f%%", startangle=90, colors=${PALETTE_EXPR}[:len(pie_data_${index})]${wedge})`,
      `else:`,
      `    ax_${index}.text(0.5, 0.5, "Aucune valeur positive", ha="center", va="center")`,
    );
  } else if (type === "hbar") {
    base.push(
      `if len(grouped_${index}):`,
      `    sns.barplot(data=grouped_${index}, y=${py(group)}, x="value", palette=${PALETTE_EXPR}, ax=ax_${index})`,
      `    ax_${index}.axvline(mean_grp_${index}, color="#dc2626", linestyle="--", linewidth=1.4, label=f"Moyenne : {mean_grp_${index}:,.0f}")`,
      `    for pos_${index}, val_${index} in enumerate(grouped_${index}["value"].tolist()):`,
      `        pct_${index} = 100.0 * val_${index} / total_v_${index}`,
      `        ax_${index}.text(val_${index}, pos_${index}, f" {val_${index}:,.0f} ({pct_${index}:.1f}%)", va="center", fontsize=8.5, color="#334155")`,
      `    ax_${index}.legend(frameon=False, fontsize=8.5)`,
      `    ax_${index}.set_xlabel(${py(yLabel)}, fontsize=10)`,
      `    ax_${index}.set_ylabel(${py(xLabel)}, fontsize=10)`,
      `else:`,
      `    ax_${index}.text(0.5, 0.5, "Aucune donnée", ha="center", va="center")`,
    );
  } else {
    base.push(
      `if len(grouped_${index}):`,
      `    use_h_${index} = len(grouped_${index}) > 5`,
      `    if use_h_${index}:`,
      `        sns.barplot(data=grouped_${index}, y=${py(group)}, x="value", palette=${PALETTE_EXPR}, ax=ax_${index})`,
      `        ax_${index}.axvline(mean_grp_${index}, color="#dc2626", linestyle="--", linewidth=1.4, label=f"Moyenne : {mean_grp_${index}:,.0f}")`,
      `        for pos_${index}, val_${index} in enumerate(grouped_${index}["value"].tolist()):`,
      `            pct_${index} = 100.0 * val_${index} / total_v_${index}`,
      `            ax_${index}.text(val_${index}, pos_${index}, f" {val_${index}:,.0f} ({pct_${index}:.1f}%)", va="center", fontsize=8.5, color="#334155")`,
      `        ax_${index}.set_xlabel(${py(yLabel)}, fontsize=10)`,
      `        ax_${index}.set_ylabel(${py(xLabel)}, fontsize=10)`,
      `    else:`,
      `        sns.barplot(data=grouped_${index}, x=${py(group)}, y="value", palette=${PALETTE_EXPR}, ax=ax_${index})`,
      `        ax_${index}.axhline(mean_grp_${index}, color="#dc2626", linestyle="--", linewidth=1.4, label=f"Moyenne : {mean_grp_${index}:,.0f}")`,
      `        for pos_${index}, val_${index} in enumerate(grouped_${index}["value"].tolist()):`,
      `            pct_${index} = 100.0 * val_${index} / total_v_${index}`,
      `            ax_${index}.text(pos_${index}, val_${index}, f"{val_${index}:,.0f} ({pct_${index}:.1f}%)", ha="center", va="bottom", fontsize=9, fontweight="bold")`,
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

export function buildDashboardCode(inspection, config) {
  const columns = inferDashboardColumns(inspection);
  const requestedChartType = config.chartType || "bar";
  const selectedAggregation = String(config.metricKey || "").split(":", 1)[0];
  const configuredColumn = columns.schema.some((column) => column.name === config.metricColumn);
  const metric = selectedAggregation === "count" ? ""
    : selectedAggregation === "distinct" && configuredColumn ? config.metricColumn
    : columns.numeric.some((column) => column.name === config.metricColumn)
      ? config.metricColumn : columns.measure?.name || "";
  const groupAllowed = requestedChartType === "scatter"
    ? columns.numeric.some((column) => column.name === config.groupColumn)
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
    sections.push(`metric_values = pd.to_numeric(df[${py(numericMetric)}], errors="coerce").dropna()`);
    sections.push(`kpis.append({"id": ${py(`sum:${numericMetric}`)}, "label": ${py(metricLabel({ name: numericMetric }))}, "value": float(metric_values.sum()), "unit": ${py(unitFor())}, "detail": "Somme calculée sur les lignes filtrées", "question": ${py(`Somme de ${numericMetric}`)}, "aggregation": "sum", "metric_column": ${py(numericMetric)}})`);
    sections.push(`kpis.append({"id": ${py(`mean:${numericMetric}`)}, "label": ${py(MONEY_HINT.test(numericMetric) ? "Panier moyen" : `Moyenne · ${numericMetric}`)}, "value": float(metric_values.mean()) if len(metric_values) else 0.0, "unit": ${py(unitFor())}, "detail": "Moyenne calculée sur les valeurs numériques présentes", "question": ${py(`Moyenne de ${numericMetric}`)}, "aggregation": "mean", "metric_column": ${py(numericMetric)}})`);
  }
  const usefulDistinct = columns.groups.find((column) => /region|région|country|pays|zone|geograph/i.test(column.name))
    || columns.groups.find((column) => /product|produit|sku|article|item/i.test(column.name));
  if (usefulDistinct) {
    const distinctLabel = /region|région|country|pays|zone|geograph/i.test(usefulDistinct.name)
      ? "Régions actives" : "Produits distincts";
    sections.push(`kpis.append({"id": ${py(`distinct:${usefulDistinct.name}`)}, "label": ${py(distinctLabel)}, "value": int(df[${py(usefulDistinct.name)}].nunique()), "unit": "", "detail": ${py(`Nombre de valeurs distinctes dans ${usefulDistinct.name}`)}, "question": ${py(`Nombre de valeurs distinctes de ${usefulDistinct.name}`)}, "aggregation": "distinct", "metric_column": ${py(usefulDistinct.name)}})`);
  }

  // Suite de 4 visualisations complémentaires & analytiques
  const chartConfigs = [{
    groupColumn: group,
    chartType: config.chartType || (metric ? "bar" : "hbar"),
    metricColumn: metric,
    metricKey: config.metricKey,
  }];
  const requestedCharts = (config.extraCharts || []).slice(0, 3);
  if (requestedCharts.length) {
    chartConfigs.push(...requestedCharts);
  } else {
    // 2. Tendance temporelle enrichie (aire + MM3 + pic)
    const timeColumn = columns.time.find((column) => column.name !== group);
    if (timeColumn && metric) {
      chartConfigs.push({
        groupColumn: timeColumn.name,
        chartType: "line",
        title: `Évolution de ${metric} par ${timeColumn.name}`,
      });
    }
    // 3. Distribution statistique (KDE + moyenne + médiane)
    if (metric) {
      chartConfigs.push({
        groupColumn: "",
        chartType: "histogram",
        title: `Distribution statistique · ${metric}`,
      });
    }
    // 4. Croisement analytique : Heatmap (2 catégories) ou Boxplot (dispersion)
    const lowCardCats = columns.groups.filter((c) => !columns.time.includes(c)
      && c.name !== group
      && (columns.profile[c.name]?.distinct_count ?? 99) >= 2
      && (columns.profile[c.name]?.distinct_count ?? 99) <= 25);
    const secondCat = lowCardCats[0];
    const thirdCat = lowCardCats.find((c) => c.name !== secondCat?.name);
    if (secondCat && thirdCat) {
      chartConfigs.push({
        groupColumn: secondCat.name,
        secondaryGroup: thirdCat.name,
        chartType: "heatmap",
        title: `Matrice croisée · ${secondCat.name} × ${thirdCat.name}`,
      });
    } else if (secondCat && metric) {
      chartConfigs.push({
        groupColumn: secondCat.name,
        chartType: "boxplot",
        title: `Dispersion de ${metric} par ${secondCat.name}`,
      });
    }
  }

  chartConfigs.slice(0, 4).forEach((chart, index) => {
    const chartMetric = chart.metricColumn === "" ? "" : columns.numeric.find((column) => column.name === chart.metricColumn)?.name || metric;
    const chartMetricKey = chart.metricKey || config.metricKey;
    const scatterX = chart.xColumn || (chart.chartType === "scatter" && columns.numeric.some((column) => column.name === chart.groupColumn)
      ? chart.groupColumn : columns.numeric.find((column) => column.name !== chartMetric)?.name);
    const usable = chart.chartType === "scatter" && !scatterX
      ? { ...chart, chartType: group ? "bar" : "histogram" }
      : { ...chart, xColumn: scatterX };
    sections.push(chartBlock(usable, chartMetric, index, chartMetricKey));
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
  const groupAllowed = requestedChartType === "scatter"
    ? columns.numeric.some((column) => column.name === config.groupColumn)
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

  const chartConfigs = [{
    groupColumn: group,
    chartType: config.chartType || (metric ? "bar" : "hbar"),
    metricColumn: metric,
    metricKey: config.metricKey,
  }];
  const requestedCharts = (config.extraCharts || []).slice(0, 3);
  if (requestedCharts.length) {
    chartConfigs.push(...requestedCharts);
  } else {
    const timeColumn = columns.time.find((column) => column.name !== group);
    if (timeColumn && metric) {
      chartConfigs.push({
        groupColumn: timeColumn.name,
        chartType: "line",
        title: `Évolution de ${metric} par ${timeColumn.name}`,
      });
    }
    if (metric) {
      chartConfigs.push({
        groupColumn: "",
        chartType: "histogram",
        title: `Distribution statistique · ${metric}`,
      });
    }
    const lowCardCats = columns.groups.filter((c) => !columns.time.includes(c)
      && c.name !== group
      && (columns.profile[c.name]?.distinct_count ?? 99) >= 2
      && (columns.profile[c.name]?.distinct_count ?? 99) <= 25);
    const secondCat = lowCardCats[0];
    const thirdCat = lowCardCats.find((c) => c.name !== secondCat?.name);
    if (secondCat && thirdCat) {
      chartConfigs.push({
        groupColumn: secondCat.name,
        secondaryGroup: thirdCat.name,
        chartType: "heatmap",
        title: `Matrice croisée · ${secondCat.name} × ${thirdCat.name}`,
      });
    } else if (secondCat && metric) {
      chartConfigs.push({
        groupColumn: secondCat.name,
        chartType: "boxplot",
        title: `Dispersion de ${metric} par ${secondCat.name}`,
      });
    }
  }

  return chartConfigs.slice(0, 4).map((chart, index) => {
    const chartMetric = chart.metricColumn === "" ? "" : columns.numeric.find((column) => column.name === chart.metricColumn)?.name || metric;
    const chartMetricKey = chart.metricKey || config.metricKey;
    const scatterX = chart.xColumn || (chart.chartType === "scatter" && columns.numeric.some((column) => column.name === chart.groupColumn)
      ? chart.groupColumn : columns.numeric.find((column) => column.name !== chartMetric)?.name);
    const usable = chart.chartType === "scatter" && !scatterX
      ? { ...chart, chartType: group ? "bar" : "histogram" }
      : { ...chart, xColumn: scatterX };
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
