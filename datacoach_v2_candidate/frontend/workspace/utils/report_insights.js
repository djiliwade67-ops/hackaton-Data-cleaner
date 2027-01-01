const NUMERIC_TYPES = new Set(["integer", "number", "numeric", "float", "double"]);
const EXCLUDED_ROLES = new Set(["identifier", "time", "sensitive"]);
const GEO_OR_INDEX_NAME = /(^|_)(id|uuid|key|index|latitude|longitude|lat|lon|lng|sequence|serial)($|_)/i;

function finite(value) {
  const number = Number(value);
  return value !== null && value !== "" && Number.isFinite(number) ? number : null;
}

function fr(value, digits = 1) {
  return new Intl.NumberFormat("fr-FR", { maximumFractionDigits: digits }).format(value);
}

function percent(value) {
  if (value > 0 && value < 0.05) return "<0,1";
  return new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 1 }).format(value);
}

export function buildAutomaticReportInsights({ inspection, sourceRows = 0, chartRows = [] } = {}) {
  const schema = Array.isArray(inspection?.schema) ? inspection.schema : [];
  const profile = inspection?.profile && typeof inspection.profile === "object" ? inspection.profile : {};
  const roles = inspection?.semantic_map && typeof inspection.semantic_map === "object" ? inspection.semantic_map : {};
  const rows = finite(inspection?.ref?.row_count) ?? finite(sourceRows) ?? 0;
  const insights = [];
  const missing = Object.entries(profile)
    .map(([name, stats]) => ({ name, count: finite(stats?.missing) ?? finite(stats?.missing_count) ?? 0 }))
    .filter((item) => item.count > 0)
    .sort((a, b) => b.count - a.count);
  const totalMissing = missing.reduce((sum, item) => sum + item.count, 0);
  const totalCells = Math.max(0, rows * schema.length);
  const makeInsight = (type, title, fact, hypothesis, takeaway, certainty = `${fr(rows, 0)} observations profilées · descriptif`) => ({
    type, title, text: fact, fact, hypothesis, takeaway, certainty,
  });
  if (totalCells > 0) {
    if (missing.length) {
      const top = missing.slice(0, 3).map(({ name, count }) => `${name} : ${fr(count, 0)} (${percent(count / rows * 100)} %)`).join(" · ");
      insights.push(makeInsight(
        "quality", "Complétude du dataset",
        `${percent(totalMissing / totalCells * 100)} % des cellules du profil de la version active sont manquantes. Colonnes les plus concernées : ${top}.`,
        "Les valeurs absentes peuvent correspondre à une collecte incomplète ou à des champs non applicables. Le profil seul ne permet pas de départager ces explications.",
        "Examiner les colonnes les plus touchées avant de comparer des groupes ou d’interpréter leurs KPI.",
      ));
    } else {
      insights.push(makeInsight(
        "quality", "Complétude du dataset",
        "Aucune valeur manquante n’a été détectée dans le profil de la version active.",
        "L’absence de valeurs manquantes détectées ne garantit pas que toutes les valeurs soient exactes ou pertinentes.",
        "La complétude est bonne sur ce contrôle; conserver les vérifications métier et de cohérence.",
      ));
    }
  }

  const numeric = schema.filter((column) => {
    const type = String(column?.physical_type || column?.type || "").toLowerCase();
    const role = String(roles[column.name]?.role || "").toLowerCase();
    const stats = profile[column.name] || {};
    const distinct = finite(stats.distinct_count ?? stats.distinct);
    const nearUnique = rows >= 20 && distinct !== null && distinct >= rows * 0.98;
    return NUMERIC_TYPES.has(type) && !EXCLUDED_ROLES.has(role)
      && !GEO_OR_INDEX_NAME.test(String(column.name || ""))
      && !(nearUnique && (/(^|_)(id|key|num|number|code)($|_)/i.test(String(column.name || "")) || /id$/i.test(String(column.name || ""))))
      && distinct !== 1;
  }).map((column) => ({ name: column.name, stats: profile[column.name] || {}, role: String(roles[column.name]?.role || "").toLowerCase() }))
    .sort((a, b) => Number(b.role === "measure") - Number(a.role === "measure"));
  const measured = numeric.map(({ name, stats }) => ({
    name,
    min: finite(stats.min),
    max: finite(stats.max),
    mean: finite(stats.mean),
    outliers: finite(stats.outlier_count),
    numericCount: finite(stats.numeric_count),
  }));
  const mixedMeasurementUnits = schema.filter((column) => /^(unit|currency|unite|devise)$/i.test(String(column?.name || "")))
    .filter((column) => (finite(profile[column.name]?.distinct_count ?? profile[column.name]?.distinct) ?? 0) > 1)
    .map((column) => column.name);
  const ranges = measured.filter((item) => item.min !== null && item.max !== null && item.min !== item.max).slice(0, 3);
  if (ranges.length) {
    const details = ranges.map((item) => {
      const spread = item.max - item.min;
      const pooledPrice = mixedMeasurementUnits.length > 0 && /price|prix|cost|amount/i.test(item.name);
      const mean = item.mean === null ? "" : pooledPrice
        ? `, moyenne non interprétée (modalités de ${mixedMeasurementUnits.join(" et ")} mélangées)`
        : `, moyenne ${fr(item.mean)}`;
      return `${item.name} : min. ${fr(item.min)}, max. ${fr(item.max)}, étendue ${fr(spread)}${mean}`;
    }).join(" · ");
    insights.push(makeInsight(
      "distribution", "Étendue des mesures observées", `${details}. Ces statistiques décrivent la version entière du dataset; elles ne décrivent pas forcément la vue filtrée du rapport.`,
      "Une étendue large peut venir de groupes hétérogènes ou de valeurs extrêmes. Les statistiques globales ne permettent pas d’en établir la cause.",
      mixedMeasurementUnits.length
        ? `Comparer d’abord les mesures par ${mixedMeasurementUnits.join(" et ")}; une moyenne globale de prix mélangerait des unités différentes.`
        : "Examiner médiane et quantiles, puis comparer les groupes pertinents avant de retenir une moyenne ou un seuil.",
    ));
  }

  const outlierColumns = measured.filter((item) => item.outliers > 0 && item.numericCount > 0)
    .sort((a, b) => b.outliers - a.outliers).slice(0, 3);
  if (outlierColumns.length) {
    const detail = outlierColumns.map((item) => `${item.name} : ${fr(item.outliers, 0)} (${percent(item.outliers / item.numericCount * 100)} % des valeurs numériques)`).join(" · ");
    insights.push(makeInsight(
      "attention", "Valeurs hors bornes IQR", `${detail}. Les bornes sont calculées avec la règle IQR sur un échantillon du dataset puis appliquées aux valeurs numériques observées.`,
      "Un dépassement de borne peut être une valeur rare valide ou une erreur de saisie; le signal statistique ne permet pas de trancher.",
      "Vérifier les valeurs concernées et leur unité avant de les exclure ou de modifier une moyenne.",
    ));
  }

  const categories = schema.filter((column) => {
    const role = String(roles[column.name]?.role || "").toLowerCase();
    const distinct = finite(profile[column.name]?.distinct_count ?? profile[column.name]?.distinct);
    const counts = profile[column.name]?.value_counts;
    return ["category", "candidate", ""].includes(role) && distinct !== null && distinct >= 2 && distinct <= 12
      && Array.isArray(counts) && counts.length === distinct
      && !NUMERIC_TYPES.has(String(column?.physical_type || column?.type || "").toLowerCase());
  }).map((column) => {
    const name = String(column.name || "");
    const values = profile[name].value_counts.map((entry) => ({ value: String(entry.value), count: finite(entry.count) ?? 0 }));
    const total = values.reduce((sum, entry) => sum + entry.count, 0);
    const shown = values.slice(0, 3).map((entry) => `${entry.value} : ${fr(entry.count, 0)} (${percent(entry.count / total * 100)} %)`).join(" · ");
    const remaining = values.slice(3).reduce((sum, entry) => sum + entry.count, 0);
    const caseVariantGroups = new Map();
    for (const entry of values) {
      const normalized = entry.value.trim().toLocaleLowerCase("fr");
      if (!caseVariantGroups.has(normalized)) caseVariantGroups.set(normalized, []);
      caseVariantGroups.get(normalized).push(entry.value);
    }
    const caseVariants = [...caseVariantGroups.values()].filter((group) => group.length > 1);
    const consistency = caseVariants.length
      ? ` Variantes de casse détectées : ${caseVariants.map((group) => group.map((label) => `« ${label} »`).join(" / ")).join("; ")}`
      : "";
    return { name, count: values.length, detail: `${name} — ${shown}${remaining ? ` · autres modalités : ${fr(remaining, 0)} (${percent(remaining / total * 100)} %)` : ""}${consistency}`, caseVariants: caseVariants.length > 0 };
  }).sort((a, b) => {
    const priority = (name) => /surviv|target|outcome|status|sexe|gender|region|depart|commune|category|categorie|promotion/i.test(name) ? 0 : 1;
    return priority(a.name) - priority(b.name) || a.count - b.count;
  }).slice(0, 2);
  if (categories.length) {
    for (const item of categories) insights.push(makeInsight(
      "segments", `Répartition observée · ${item.name}`,
      `${item.detail}. Fréquences exactes du profil sur la version entière du dataset.`,
      item.caseVariants ? "Des libellés qui ne diffèrent que par la casse peuvent désigner la même catégorie; les données sources doivent confirmer si c’est une incohérence." : "Cette répartition est descriptive; elle n’explique pas les différences entre groupes.",
      item.caseVariants ? "Vérifier puis harmoniser les libellés avant de comparer les catégories." : "Utiliser ces effectifs comme contexte et comparer les indicateurs sur des groupes définis explicitement.",
    ));
  }

  const chart = (Array.isArray(chartRows) ? chartRows : []).find((row) =>
    ["bar", "hbar", "line"].includes(row?.spec?.chart_type)
      && Array.isArray(row.spec.points) && row.spec.points.length >= 2);
  if (chart) {
    const points = chart.spec.points.map((point) => ({
      label: String(point?.x ?? point?.label ?? "Catégorie"),
      value: finite(point?.y),
    })).filter((point) => point.value !== null);
    if (points.length >= 2) {
      const highest = points.reduce((best, point) => point.value > best.value ? point : best);
      const lowest = points.reduce((best, point) => point.value < best.value ? point : best);
      insights.push(makeInsight(
        "comparison", chart.spec.title || "Écarts visibles entre groupes",
        `Dans le graphique, « ${highest.label} » a la valeur affichée la plus élevée (${fr(highest.value)}) et « ${lowest.label} » la plus basse (${fr(lowest.value)}). Ce constat descriptif n’explique pas la cause de l’écart.`,
        "L’écart peut dépendre de la composition ou de la taille des groupes, ou d’autres variables. Ces explications restent à tester.",
        "Vérifier les effectifs, puis comparer les groupes à variables comparables avant d’interpréter l’écart.",
        `${points.length} groupes affichés · descriptif; test statistique non réalisé`,
      ));
    }
  }

  return insights;
}
