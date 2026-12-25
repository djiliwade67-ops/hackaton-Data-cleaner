const MONEY_HINT = /amount|montant|revenue|sales|chiffre|price|prix|cost|cout|profit|total|valeur/i;
const CATEGORY_ROLES = new Set(["category", "candidate"]);

export function inferDashboardColumns(inspection) {
  const schema = Array.isArray(inspection?.schema) ? inspection.schema : [];
  const roles = inspection?.semantic_map || {};
  const profile = inspection?.profile || {};
  const numeric = schema.filter((column) => ["integer", "number"].includes(column.physical_type));
  const measures = numeric.filter((column) => roles[column.name]?.role === "measure");
  const time = schema.filter((column) => roles[column.name]?.role === "time" || column.physical_type === "datetime");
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
  return { schema, numeric, time, groups, measure };
}

export function createDashboardConfig(inspection) {
  const columns = inferDashboardColumns(inspection);
  const preferred = columns.groups.find((column) => /canal|channel/i.test(column.name))
    || columns.groups.find((column) => /region|région|country|pays/i.test(column.name))
    || columns.groups.find((column) => !columns.time.includes(column))
    || columns.time[0] || null;
  const group = preferred;
  const chartType = group && columns.time.includes(group) ? "line" : "bar";
  return { metricKey: columns.measure ? `sum:${columns.measure.name}` : "count:__rows__",
    metricColumn: columns.measure?.name || "", groupColumn: group?.name || "",
    chartType, filters: [], extraCharts: [] };
}

function py(value) { return JSON.stringify(String(value)); }
function metricLabel(column) {
  if (!column) return "Lignes";
  return MONEY_HINT.test(column.name) ? "Chiffre d’affaires" : `Total · ${column.name}`;
}
function unitFor(column) { return column && /amount|montant|revenue|sales|chiffre|price|prix/i.test(column.name) ? "" : ""; }

function chartBlock(config, metricColumn, index, metricKey) {
  const group = config.groupColumn;
  const type = config.chartType;
  const title = config.title || (type === "histogram" ? `Distribution · ${metricColumn || "lignes"}` :
    `${metricColumn ? metricLabel({ name: metricColumn }) : "Nombre de lignes"} par ${group || "groupe"}`);
  const prelude = `chart_${index} = {"chart_type": ${py(type)}, "title": ${py(title)}, "x_label": ${py(config.xColumn || group || metricColumn)}, "y_label": ${py(metricColumn ? metricLabel({ name: metricColumn }) : "Nombre de lignes")}, "unit": ""}`;
  if (type === "histogram" && metricColumn) {
    return `${prelude}\nvalues_${index} = pd.to_numeric(df[${py(metricColumn)}], errors="coerce").dropna()\nif len(values_${index}) and values_${index}.nunique() > 1:\n    bins_${index} = pd.cut(values_${index}, bins=8).value_counts(sort=False)\n    chart_${index}["points"] = [{"x": str(label), "y": float(value)} for label, value in zip(bins_${index}.index.astype(str).tolist(), bins_${index}.tolist())]\nelif len(values_${index}):\n    chart_${index}["points"] = [{"x": str(values_${index}.iloc[0]), "y": int(len(values_${index}))}]\nelse:\n    chart_${index}["points"] = []\ncharts.append(chart_${index})`;
  }
  if (type === "scatter" && metricColumn && config.xColumn) {
    return `${prelude}\nscatter_rows_${index} = df[[${py(config.xColumn)}, ${py(metricColumn)}]].dropna().head(180).to_dict("records")\nchart_${index}["x_label"] = ${py(config.xColumn)}\nchart_${index}["points"] = [{"x": float(row[${py(config.xColumn)}]), "y": float(row[${py(metricColumn)}])} for row in scatter_rows_${index}]\ncharts.append(chart_${index})`;
  }
  if (!group && type !== "histogram") {
    return `${prelude}\nchart_${index}["points"] = [{"x": "Toutes les lignes", "y": int(len(df))}]\ncharts.append(chart_${index})`;
  }
  const grouping = group ? `df.groupby(${py(group)}, dropna=False)` : null;
  let grouped;
  const aggregation = String(metricKey || "").split(":", 1)[0];
  if (aggregation === "count" || !metricColumn) grouped = `${grouping}.size().reset_index(name="value")`;
  else if (aggregation === "distinct") grouped = `${grouping}[${py(metricColumn)}].nunique().reset_index(name="value")`;
  else if (aggregation === "mean") grouped = `${grouping}[${py(metricColumn)}].mean().reset_index(name="value")`;
  else grouped = `${grouping}[${py(metricColumn)}].sum().reset_index(name="value")`;
  const sort = type === "line" ? `grouped_${index} = grouped_${index}.sort_values(${py(group)}).tail(24)`
    : `grouped_${index} = grouped_${index}.sort_values("value", ascending=False).head(12)`;
  return `${prelude}\ngrouped_${index} = ${grouped}\n${sort}\nchart_${index}["points"] = [{"x": str(row[${py(group)}]), "y": float(row["value"])} for row in grouped_${index}.to_dict("records")]\ncharts.append(chart_${index})`;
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
    "# Calculs exécutés dans Pyodide sur le dataset actif; df contient déjà les filtres sélectionnés.",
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
    sections.push(`kpis.append({"id": ${py(`sum:${numericMetric}`)}, "label": ${py(metricLabel({ name: numericMetric }))}, "value": float(metric_values.sum()), "unit": ${py(unitFor({ name: numericMetric }))}, "detail": "Somme calculée sur les lignes filtrées", "question": ${py(`Somme de ${numericMetric}`)}, "aggregation": "sum", "metric_column": ${py(numericMetric)}})`);
    sections.push(`kpis.append({"id": ${py(`mean:${numericMetric}`)}, "label": ${py(MONEY_HINT.test(numericMetric) ? "Panier moyen" : `Moyenne · ${numericMetric}`)}, "value": float(metric_values.mean()) if len(metric_values) else 0.0, "unit": ${py(unitFor({ name: numericMetric }))}, "detail": "Moyenne calculée sur les valeurs numériques présentes", "question": ${py(`Moyenne de ${numericMetric}`)}, "aggregation": "mean", "metric_column": ${py(numericMetric)}})`);
  }
  const usefulDistinct = columns.groups.find((column) => /region|région|country|pays|zone|geograph/i.test(column.name))
    || columns.groups.find((column) => /product|produit|sku|article|item/i.test(column.name));
  if (usefulDistinct) {
    const distinctLabel = /region|région|country|pays|zone|geograph/i.test(usefulDistinct.name)
      ? "Régions actives" : "Produits distincts";
    sections.push(`kpis.append({"id": ${py(`distinct:${usefulDistinct.name}`)}, "label": ${py(distinctLabel)}, "value": int(df[${py(usefulDistinct.name)}].nunique()), "unit": "", "detail": ${py(`Nombre de valeurs distinctes dans ${usefulDistinct.name}`)}, "question": ${py(`Nombre de valeurs distinctes de ${usefulDistinct.name}`)}, "aggregation": "distinct", "metric_column": ${py(usefulDistinct.name)}})`);
  }
  const chartConfigs = [{ groupColumn: group,
    chartType: config.chartType || (metric ? "histogram" : "bar"),
    metricColumn: metric, metricKey: config.metricKey }];
  const requestedCharts = (config.extraCharts || []).slice(0, 3);
  if (requestedCharts.length) chartConfigs.push(...requestedCharts);
  else {
    const timeColumn = columns.time.find((column) => column.name !== group);
    if (timeColumn && metric) chartConfigs.push({ groupColumn: timeColumn.name, chartType: "line",
      title: `${metricLabel({ name: metric })} dans le temps` });
    if (metric) chartConfigs.push({ groupColumn: "", chartType: "histogram", title: `Distribution · ${metric}` });
    const alternateGroup = columns.groups.find((column) => column.name !== group
      && /region|région|country|pays|product|produit|sku|article/i.test(column.name))
      || columns.groups.find((column) => column.name !== group && !columns.time.includes(column));
    if (alternateGroup) chartConfigs.push({ groupColumn: alternateGroup.name, chartType: "bar",
      title: `${metricLabel({ name: metric })} par ${alternateGroup.name}` });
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
  sections.push('result = {"lignes": row_count, "apercu": df.iloc[:20, :12].fillna("").astype(str).to_dict("records"), "indicateurs": kpis, "graphiques": len(charts), "lignes_suspectes_exclues": excluded_suspects}');
  return sections.join("\n\n");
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
