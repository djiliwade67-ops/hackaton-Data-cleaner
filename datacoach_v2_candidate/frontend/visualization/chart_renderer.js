const SVG_NS = "http://www.w3.org/2000/svg";
const TYPES = new Set(["bar", "line", "scatter", "histogram", "area", "pie", "donut"]);
const CHART_TYPE_ALIASES = { bar_chart: "bar", column: "bar", column_chart: "bar", vertical_bar: "bar", horizontal_bar: "bar",
  line_chart: "line", area_chart: "area", pie_chart: "pie", doughnut: "donut", histogram_chart: "histogram",
  scatter_plot: "scatter", scatter_chart: "scatter" };

export function normalizeChartSpec(raw) {
  if (!raw || typeof raw !== "object") return null;
  const requested = String(raw.chart_type || raw.type || raw.kind || "").trim().toLowerCase().replace(/[ -]+/g, "_");
  const chartType = CHART_TYPE_ALIASES[requested] || requested;
  const source = Array.isArray(raw.points) ? raw.points : Array.isArray(raw.data) ? raw.data
    : Array.isArray(raw.labels) && Array.isArray(raw.values)
      ? raw.labels.map((x, index) => ({ x, y: raw.values[index] }))
      : raw.values && typeof raw.values === "object" ? Object.entries(raw.values).map(([x, y]) => ({ x, y })) : [];
  const points = source.slice(0, 200).map((point, index) => {
    if (Array.isArray(point)) return { x: point[0] ?? index, y: point[1] };
    if (!point || typeof point !== "object") return null;
    const entries = Object.entries(point);
    const x = point.x ?? point.label ?? point.name ?? point.category ?? point.group ?? entries[0]?.[1] ?? index;
    const y = point.y ?? point.value ?? point.count ?? point.total ?? point.amount ?? entries.find(([key, value]) =>
      key !== "x" && key !== "label" && key !== "name" && key !== "category" && Number.isFinite(Number(value)))?.[1];
    return y == null ? null : { x, y };
  }).filter(Boolean);
  return { ...raw, chart_type: chartType, points,
    title: String(raw.title || "Graphique de l’analyse"),
    x_label: String(raw.x_label || raw.xlabel || ""),
    y_label: String(raw.y_label || raw.ylabel || "") };
}

function svgElement(name, attrs = {}) {
  const node = document.createElementNS(SVG_NS, name);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
  return node;
}

function addText(parent, text, x, y, className, anchor = "middle") {
  const node = svgElement("text", { x, y, class: className, "text-anchor": anchor });
  node.textContent = String(text ?? "").slice(0, 120);
  parent.append(node);
  return node;
}

/** Render a validated chart spec as local SVG. No HTML from the model is parsed. */
export function renderChart(container, spec) {
  if (!(container instanceof Element)) throw new TypeError("Conteneur SVG invalide.");
  if (!spec || !TYPES.has(spec.chart_type) || !Array.isArray(spec.points)
      || spec.points.length < 1 || spec.points.length > 200) {
    throw new TypeError("Spécification de graphique invalide.");
  }
  const points = spec.points.map((point) => {
    const y = Number(point?.y);
    if (!Number.isFinite(y)) throw new TypeError("Valeur de graphique invalide.");
    return { x: String(point.x ?? "").slice(0, 120), y };
  });
  const width = 760, height = 420;
  const left = 72, right = 24, top = 48, bottom = 84;
  const plotWidth = width - left - right;
  const plotHeight = height - top - bottom;
  const min = Math.min(0, ...points.map((p) => p.y));
  const max = Math.max(0, ...points.map((p) => p.y));
  const span = max - min || 1;
  const yAt = (value) => top + (max - value) / span * plotHeight;
  const numericX = points.map((point) => Number(point.x));
  const quantitativeScatter = spec.chart_type === "scatter" && numericX.every(Number.isFinite);
  const xMin = quantitativeScatter ? Math.min(...numericX) : 0;
  const xSpan = quantitativeScatter ? Math.max(1e-12, Math.max(...numericX) - xMin) : 1;
  const xAt = (index) => quantitativeScatter
    ? left + (numericX[index] - xMin) / xSpan * plotWidth
    : left + (index + 0.5) * plotWidth / points.length;
  const baseline = yAt(0);

  const svg = svgElement("svg", { viewBox: `0 0 ${width} ${height}`, role: "img",
    "aria-label": String(spec.title || "Graphique").slice(0, 120), class: "dc-chart" });
  const title = svgElement("title");
  title.textContent = String(spec.title || "Graphique").slice(0, 120);
  svg.append(title);
  addText(svg, spec.title || "Graphique", width / 2, 26, "dc-chart__title");
  const circular = spec.chart_type === "pie" || spec.chart_type === "donut";
  if (!circular) {
    for (let tick = 0; tick <= 4; tick += 1) {
      const value = min + span * (4 - tick) / 4;
      const y = yAt(value);
      svg.append(svgElement("line", { x1: left, y1: y, x2: width - right, y2: y,
        class: tick === 4 ? "dc-chart__axis" : "dc-chart__grid" }));
      addText(svg, new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 1 }).format(value),
        left - 10, y + 4, "dc-chart__tick", "end");
    }
    svg.append(svgElement("line", { x1: left, y1: top, x2: left, y2: height - bottom,
                                      class: "dc-chart__axis" }));
  }

  if (spec.chart_type === "bar" || spec.chart_type === "histogram") {
    const band = plotWidth / points.length;
    const barWidth = Math.max(1, Math.min(48, band * 0.72));
    points.forEach((point, index) => {
      const y = yAt(point.y);
      const rect = svgElement("rect", { x: xAt(index) - barWidth / 2, y: Math.min(y, baseline),
        width: barWidth, height: Math.max(1, Math.abs(baseline - y)), class: "dc-chart__bar" });
      const tooltip = svgElement("title");
      tooltip.textContent = `${point.x}: ${point.y}${spec.unit ? ` ${spec.unit}` : ""}`;
      rect.append(tooltip);
      svg.append(rect);
    });
  } else if (spec.chart_type === "line") {
    const d = points.map((point, index) => `${index ? "L" : "M"} ${xAt(index)} ${yAt(point.y)}`).join(" ");
    svg.append(svgElement("path", { d, class: "dc-chart__line", fill: "none" }));
  } else if (spec.chart_type === "area") {
    const line = points.map((point, index) => `${index ? "L" : "M"} ${xAt(index)} ${yAt(point.y)}`).join(" ");
    const d = `${line} L ${xAt(points.length - 1)} ${baseline} L ${xAt(0)} ${baseline} Z`;
    svg.append(svgElement("path", { d, class: "dc-chart__area" }));
  } else if (circular) {
    if (points.some((point) => point.y < 0)) throw new TypeError("Un graphique en parts exige des valeurs positives.");
    const total = points.reduce((sum, point) => sum + Math.max(0, point.y), 0);
    if (!(total > 0)) throw new TypeError("Les parts du graphique doivent avoir une somme positive.");
    const cx = width / 2, cy = 205, radius = 132;
    let angle = -Math.PI / 2;
    points.forEach((point, index) => {
      if (point.y <= 0) return;
      const next = angle + point.y / total * Math.PI * 2;
      const x1 = cx + radius * Math.cos(angle), y1 = cy + radius * Math.sin(angle);
      const x2 = cx + radius * Math.cos(next), y2 = cy + radius * Math.sin(next);
      const large = next - angle > Math.PI ? 1 : 0;
      let d;
      if (point.y / total > .999999) {
        d = `M ${cx} ${cy - radius} A ${radius} ${radius} 0 1 1 ${cx - .01} ${cy - radius} A ${radius} ${radius} 0 1 1 ${cx} ${cy - radius} Z`;
      } else {
        d = `M ${cx} ${cy} L ${x1} ${y1} A ${radius} ${radius} 0 ${large} 1 ${x2} ${y2} Z`;
      }
      const slice = svgElement("path", { d, class: `dc-chart__slice dc-chart__slice-${index % 6}` });
      const tooltip = svgElement("title"); tooltip.textContent = `${point.x}: ${point.y}`;
      slice.append(tooltip); svg.append(slice); angle = next;
    });
    if (spec.chart_type === "donut") {
      svg.append(svgElement("circle", { cx, cy, r: 70, class: "dc-chart__donut-hole" }));
      addText(svg, String(total), cx, cy + 5, "dc-chart__donut-total");
    }
    points.slice(0, 6).forEach((point, index) => {
      const legendY = 385 + Math.floor(index / 3) * 18;
      const legendX = 100 + (index % 3) * 220;
      svg.append(svgElement("rect", { x: legendX, y: legendY - 9, width: 9, height: 9,
        rx: 2, class: `dc-chart__slice dc-chart__slice-${index % 6}` }));
      addText(svg, `${point.x}: ${point.y}`, legendX + 15, legendY, "dc-chart__legend", "start");
    });
  }
  if (spec.chart_type === "scatter" || spec.chart_type === "line") {
    points.forEach((point, index) => {
      const dot = svgElement("circle", { cx: xAt(index), cy: yAt(point.y), r: 4,
                                          class: "dc-chart__point" });
      const tooltip = svgElement("title");
      tooltip.textContent = `${point.x}: ${point.y}${spec.unit ? ` ${spec.unit}` : ""}`;
      dot.append(tooltip);
      svg.append(dot);
    });
  }

  if (!circular) {
    const labelStep = Math.max(1, Math.ceil(points.length / 8));
    points.forEach((point, index) => {
      if (index % labelStep === 0 || index === points.length - 1) {
        addText(svg, point.x, xAt(index), height - bottom + 20, "dc-chart__label");
      }
    });
    if (spec.x_label) addText(svg, spec.x_label, width / 2, height - 14, "dc-chart__axis-label");
  }
  const yLabel = [spec.y_label, spec.unit].filter(Boolean).join(" · ");
  if (yLabel && !circular) {
    const text = addText(svg, yLabel, 18, height / 2, "dc-chart__axis-label");
    text.setAttribute("transform", `rotate(-90 18 ${height / 2})`);
  }
  container.replaceChildren(svg);
  return svg;
}
