const SVG_NS = "http://www.w3.org/2000/svg";
const TYPES = new Set(["bar", "line", "scatter", "histogram"]);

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
  const xAt = (index) => left + (index + 0.5) * plotWidth / points.length;
  const baseline = yAt(0);

  const svg = svgElement("svg", { viewBox: `0 0 ${width} ${height}`, role: "img",
    "aria-label": String(spec.title || "Graphique").slice(0, 120), class: "dc-chart" });
  const title = svgElement("title");
  title.textContent = String(spec.title || "Graphique").slice(0, 120);
  svg.append(title);
  addText(svg, spec.title || "Graphique", width / 2, 26, "dc-chart__title");
  svg.append(svgElement("line", { x1: left, y1: baseline, x2: width - right, y2: baseline,
                                    class: "dc-chart__axis" }));
  svg.append(svgElement("line", { x1: left, y1: top, x2: left, y2: height - bottom,
                                    class: "dc-chart__axis" }));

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

  const labelStep = Math.max(1, Math.ceil(points.length / 8));
  points.forEach((point, index) => {
    if (index % labelStep === 0 || index === points.length - 1) {
      addText(svg, point.x, xAt(index), height - bottom + 20, "dc-chart__label");
    }
  });
  if (spec.x_label) addText(svg, spec.x_label, width / 2, height - 14, "dc-chart__axis-label");
  const yLabel = [spec.y_label, spec.unit].filter(Boolean).join(" · ");
  if (yLabel) {
    const text = addText(svg, yLabel, 18, height / 2, "dc-chart__axis-label");
    text.setAttribute("transform", `rotate(-90 18 ${height / 2})`);
  }
  container.replaceChildren(svg);
  return svg;
}
