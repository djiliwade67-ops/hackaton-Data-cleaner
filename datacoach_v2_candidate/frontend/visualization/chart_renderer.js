const SVG_NS = "http://www.w3.org/2000/svg";
const TYPES = new Set(["bar", "hbar", "line", "scatter", "histogram", "area", "pie", "donut", "matplotlib"]);
const CHART_TYPE_ALIASES = {
  bar_chart: "bar", column: "bar", column_chart: "bar", vertical_bar: "bar",
  horizontal_bar: "hbar", h_bar: "hbar", hbar_chart: "hbar",
  line_chart: "line", area_chart: "area", pie_chart: "pie", doughnut: "donut",
  histogram_chart: "histogram", scatter_plot: "scatter", scatter_chart: "scatter",
  seaborn: "matplotlib", sns: "matplotlib", plt: "matplotlib", svg_figure: "matplotlib",
};

const fmt = (value) => new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 2 }).format(Number(value));
const fmtShort = (value) => {
  const n = Number(value);
  if (!Number.isFinite(n)) return String(value);
  if (Math.abs(n) >= 1_000_000) return `${(n / 1_000_000).toLocaleString("fr-FR", { maximumFractionDigits: 1 })} M`;
  if (Math.abs(n) >= 10_000) return `${(n / 1_000).toLocaleString("fr-FR", { maximumFractionDigits: 1 })} k`;
  return new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 1 }).format(n);
};
const clip = (text, max) => {
  const s = String(text ?? "");
  return s.length > max ? `${s.slice(0, max - 1)}…` : s;
};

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
  return {
    ...raw,
    chart_type: chartType,
    points,
    title: String(raw.title || "Graphique de l’analyse"),
    x_label: String(raw.x_label || raw.xlabel || ""),
    y_label: String(raw.y_label || raw.ylabel || ""),
    unit: String(raw.unit || ""),
    figure_svg: typeof raw.figure_svg === "string" ? raw.figure_svg.slice(0, 1_200_000) : "",
  };
}

const SAFE_SVG_TAGS = new Set(["svg", "g", "defs", "clipPath", "path", "rect", "circle", "ellipse", "line",
  "polyline", "polygon", "text", "tspan", "title", "desc", "use", "style", "linearGradient", "radialGradient", "stop"]);
const SAFE_SVG_ATTRS = new Set(["xmlns", "width", "height", "viewBox", "preserveAspectRatio", "id", "class",
  "transform", "d", "x", "y", "x1", "y1", "x2", "y2", "cx", "cy", "r", "rx", "ry", "points", "offset",
  "fill", "fill-opacity", "fill-rule", "clip-rule", "stroke", "stroke-width", "stroke-linecap",
  "stroke-linejoin", "stroke-dasharray", "stroke-opacity", "stroke-miterlimit", "opacity", "clip-path",
  "font-family", "font-size", "font-weight", "font-style", "text-anchor", "dominant-baseline",
  "shape-rendering", "stop-color", "stop-opacity", "style", "href", "type"]);

function sanitizeSvgStyleText(cssText) {
  const raw = String(cssText || "");
  if (/url\s*\(|@import|@font-face|expression\s*\(|javascript\s*:|[<>]/i.test(raw)) return "";
  return raw.slice(0, 8_000);
}

export function safeMatplotlibSvg(source) {
  if (typeof source !== "string" || !source || source.length > 1_200_000 || !globalThis.DOMParser) {
    throw new TypeError("Figure Matplotlib invalide ou trop volumineuse.");
  }
  const parsed = new DOMParser().parseFromString(source, "image/svg+xml");
  const root = parsed.documentElement;
  if (root.localName !== "svg" || root.namespaceURI !== SVG_NS || parsed.querySelector("parsererror")) {
    throw new TypeError("Figure SVG invalide.");
  }
  const clean = (node) => {
    if (node.nodeType === Node.TEXT_NODE) return document.createTextNode(node.textContent || "");
    if (node.nodeType !== Node.ELEMENT_NODE || node.namespaceURI !== SVG_NS || !SAFE_SVG_TAGS.has(node.localName)) return null;
    if (node.localName === "style") {
      const safeCss = sanitizeSvgStyleText(node.textContent);
      if (!safeCss) return null;
      const styleEl = document.createElementNS(SVG_NS, "style");
      styleEl.setAttribute("type", "text/css");
      styleEl.textContent = safeCss;
      return styleEl;
    }
    const copy = document.createElementNS(SVG_NS, node.localName);
    for (const attribute of node.attributes) {
      const name = attribute.localName;
      const value = attribute.value;
      if (!SAFE_SVG_ATTRS.has(name) || /[<>]|javascript\s*:/i.test(value)) continue;
      if (name === "href" && !/^#[\w.-]+$/.test(value)) continue;
      if (name === "clip-path" && !/^url\(#[\w.-]+\)$/.test(value)) continue;
      if (name === "fill" && /^url\(/i.test(value) && !/^url\(#[\w.-]+\)$/.test(value)) continue;
      if (name === "style" && /url\s*\(|@import|expression\s*\(/i.test(value)) continue;
      copy.setAttribute(name, value);
    }
    for (const child of node.childNodes) {
      const safeChild = clean(child);
      if (safeChild) copy.append(safeChild);
    }
    return copy;
  };
  const svg = clean(root);
  if (!svg) throw new TypeError("Figure SVG invalide.");
  svg.setAttribute("width", "100%");
  svg.setAttribute("height", "auto");
  svg.setAttribute("preserveAspectRatio", "xMidYMid meet");
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", "Graphique Matplotlib ou Seaborn");
  svg.classList.add("dc-chart", "dc-chart--matplotlib");
  return svg;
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

function attachTooltip(target, wrap, tooltip, label, valueText, extra = "", spec = null, rawValue = null) {
  const show = (event) => {
    tooltip.replaceChildren();
    const titleNode = document.createElement("span");
    titleNode.textContent = label;
    const valueNode = document.createElement("strong");
    valueNode.textContent = valueText;
    tooltip.append(titleNode, valueNode);
    const subParts = [];
    if (extra) subParts.push(extra);
    if (spec) subParts.push("Cliquer pour explorer →");
    if (subParts.length) {
      const subNode = document.createElement("small");
      subNode.textContent = subParts.join(" · ");
      tooltip.append(subNode);
    }
    const rect = wrap.getBoundingClientRect();
    let px = rect.width / 2;
    let py = 32;
    if (event && Number.isFinite(event.clientX) && Number.isFinite(event.clientY)) {
      px = Math.max(70, Math.min(rect.width - 70, event.clientX - rect.left));
      py = Math.max(40, event.clientY - rect.top);
    } else {
      const tRect = target.getBoundingClientRect();
      px = Math.max(70, Math.min(rect.width - 70, tRect.left - rect.left + tRect.width / 2));
      py = Math.max(40, tRect.top - rect.top);
    }
    tooltip.style.left = `${px}px`;
    tooltip.style.top = `${py}px`;
    tooltip.hidden = false;
  };
  const hide = () => { tooltip.hidden = true; };
  const fireDrilldown = () => {
    if (!spec) return;
    target.dispatchEvent(new CustomEvent("dc:chart-drilldown", {
      bubbles: true,
      detail: { label: String(label), value: rawValue, spec },
    }));
  };
  target.addEventListener("pointerenter", show);
  target.addEventListener("pointermove", show);
  target.addEventListener("pointerleave", hide);
  target.addEventListener("focus", show);
  target.addEventListener("blur", hide);
  target.addEventListener("click", fireDrilldown);
  target.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      fireDrilldown();
    }
  });
}

/** Render a validated chart spec as interactive local SVG with hover tooltips. No HTML from the model is parsed. */
export function renderChart(container, spec) {
  if (!(container instanceof Element)) throw new TypeError("Conteneur SVG invalide.");
  if (spec?.chart_type === "matplotlib" && spec.figure_svg) {
    const wrap = document.createElement("div");
    wrap.className = "dc-chart-wrap dc-chart-wrap--matplotlib";
    wrap.append(safeMatplotlibSvg(spec.figure_svg));
    container.replaceChildren(wrap);
    return wrap.firstElementChild;
  }
  if (!spec || !TYPES.has(spec.chart_type) || !Array.isArray(spec.points)
      || spec.points.length < 1 || spec.points.length > 200) {
    throw new TypeError("Spécification de graphique invalide.");
  }
  let points = spec.points.map((point) => {
    const y = Number(point?.y);
    if (!Number.isFinite(y)) throw new TypeError("Valeur de graphique invalide.");
    return { x: String(point.x ?? "").slice(0, 120), y };
  });
  if ((spec.chart_type === "pie" || spec.chart_type === "donut") && points.length > 6) {
    const visible = points.slice(0, 5);
    const remainder = points.slice(5);
    visible.push({ x: "Autres", y: remainder.reduce((sum, point) => sum + point.y, 0) });
    points = visible;
  }

  const maxLabelLen = Math.max(...points.map((p) => p.x.length), 0);
  const autoHorizontal = !spec.forceType && spec.chart_type === "bar"
    && (maxLabelLen > 14 || points.length > 7);
  const effectiveType = autoHorizontal ? "hbar" : spec.chart_type;
  const totalAbs = points.reduce((sum, p) => sum + Math.max(0, p.y), 0);
  const unitSuffix = spec.unit ? ` ${spec.unit}` : "";

  const wrap = document.createElement("div");
  wrap.className = "dc-chart-wrap";
  const tooltip = document.createElement("div");
  tooltip.className = "dc-chart-tooltip";
  tooltip.hidden = true;

  if (effectiveType === "hbar") {
    const display = points.slice(0, 12);
    const width = 760;
    const rowH = Math.max(30, Math.min(44, Math.floor(380 / Math.max(display.length, 1))));
    const top = 50;
    const bottom = 46;
    const labelCol = Math.min(250, Math.max(120, maxLabelLen * 6.8));
    const left = labelCol + 16;
    const right = 88;
    const plotWidth = width - left - right;
    const height = top + display.length * rowH + bottom;
    const maxVal = Math.max(1e-12, ...display.map((p) => Math.max(0, p.y)));

    const svg = svgElement("svg", {
      viewBox: `0 0 ${width} ${height}`, role: "img",
      "aria-label": String(spec.title || "Graphique").slice(0, 120), class: "dc-chart",
    });
    const titleEl = svgElement("title");
    titleEl.textContent = String(spec.title || "Graphique").slice(0, 120);
    svg.append(titleEl);
    addText(svg, spec.title || "Graphique", width / 2, 26, "dc-chart__title");

    for (let tick = 0; tick <= 4; tick += 1) {
      const value = maxVal * tick / 4;
      const x = left + plotWidth * tick / 4;
      svg.append(svgElement("line", {
        x1: x, y1: top, x2: x, y2: height - bottom,
        class: tick === 0 ? "dc-chart__axis" : "dc-chart__grid",
      }));
      addText(svg, fmtShort(value), x, height - bottom + 18, "dc-chart__tick", "middle");
    }

    display.forEach((point, index) => {
      const y = top + index * rowH;
      const barH = Math.max(14, rowH - 12);
      const barY = y + (rowH - barH) / 2;
      const barW = Math.max(2, (Math.max(0, point.y) / maxVal) * plotWidth);
      const share = totalAbs > 0 ? `${fmt((Math.max(0, point.y) / totalAbs) * 100)} % du total` : "";

      addText(svg, clip(point.x, 26), left - 10, barY + barH / 2 + 4, "dc-chart__label", "end");
      const rect = svgElement("rect", {
        x: left, y: barY, width: barW, height: barH, tabindex: "0",
        class: `dc-chart__bar${index === 0 ? " dc-chart__bar--lead" : ""}`,
      });
      const nativeTitle = svgElement("title");
      nativeTitle.textContent = `${point.x}: ${fmt(point.y)}${unitSuffix}`;
      rect.append(nativeTitle);
      attachTooltip(rect, wrap, tooltip, point.x, `${fmt(point.y)}${unitSuffix}`, share, spec, point.y);
      svg.append(rect);
      addText(svg, `${fmtShort(point.y)}${spec.unit ? ` ${spec.unit}` : ""}`, left + barW + 8, barY + barH / 2 + 4, "dc-chart__val", "start");
    });

    if (spec.y_label || spec.unit) {
      addText(svg, [spec.y_label, spec.unit].filter(Boolean).join(" · "), left + plotWidth / 2, height - 10, "dc-chart__axis-label");
    }
    if (points.length > display.length) {
      const caption = document.createElement("p");
      caption.className = "dc-chart__caption";
      caption.textContent = `${display.length} premières catégories affichées sur ${points.length}.`;
      wrap.append(svg, caption, tooltip);
    } else {
      wrap.append(svg, tooltip);
    }
    container.replaceChildren(wrap);
    return svg;
  }

  const width = 760, height = 430;
  const left = 72, right = 26, top = 48, bottom = 84;
  const plotWidth = width - left - right;
  const plotHeight = height - top - bottom;
  const min = Math.min(0, ...points.map((p) => p.y));
  const max = Math.max(0, ...points.map((p) => p.y));
  const span = max - min || 1;
  const yAt = (value) => top + (max - value) / span * plotHeight;
  const numericX = points.map((point) => Number(point.x));
  const quantitativeScatter = effectiveType === "scatter" && numericX.every(Number.isFinite);
  const xMin = quantitativeScatter ? Math.min(...numericX) : 0;
  const xSpan = quantitativeScatter ? Math.max(1e-12, Math.max(...numericX) - xMin) : 1;
  const xAt = (index) => quantitativeScatter
    ? left + (numericX[index] - xMin) / xSpan * plotWidth
    : left + (index + 0.5) * plotWidth / points.length;
  const baseline = yAt(0);

  const svg = svgElement("svg", {
    viewBox: `0 0 ${width} ${height}`, role: "img",
    "aria-label": String(spec.title || "Graphique").slice(0, 120), class: "dc-chart",
  });
  const title = svgElement("title");
  title.textContent = String(spec.title || "Graphique").slice(0, 120);
  svg.append(title);
  addText(svg, spec.title || "Graphique", width / 2, 26, "dc-chart__title");
  const circular = effectiveType === "pie" || effectiveType === "donut";

  if (!circular) {
    for (let tick = 0; tick <= 4; tick += 1) {
      const value = min + span * (4 - tick) / 4;
      const y = yAt(value);
      svg.append(svgElement("line", {
        x1: left, y1: y, x2: width - right, y2: y,
        class: tick === 4 ? "dc-chart__axis" : "dc-chart__grid",
      }));
      addText(svg, fmtShort(value), left - 10, y + 4, "dc-chart__tick", "end");
    }
    svg.append(svgElement("line", { x1: left, y1: top, x2: left, y2: height - bottom, class: "dc-chart__axis" }));
  }

  if (effectiveType === "bar" || effectiveType === "histogram") {
    const band = plotWidth / points.length;
    const barWidth = Math.max(4, Math.min(54, band * 0.68));
    const maxVal = Math.max(...points.map((p) => p.y));
    points.forEach((point, index) => {
      const y = yAt(point.y);
      const rect = svgElement("rect", {
        x: xAt(index) - barWidth / 2, y: Math.min(y, baseline),
        width: barWidth, height: Math.max(2, Math.abs(baseline - y)), tabindex: "0",
        class: `dc-chart__bar${point.y === maxVal && effectiveType === "bar" ? " dc-chart__bar--lead" : ""}`,
      });
      const nativeTitle = svgElement("title");
      nativeTitle.textContent = `${point.x}: ${fmt(point.y)}${unitSuffix}`;
      rect.append(nativeTitle);
      const share = totalAbs > 0 ? `${fmt((Math.max(0, point.y) / totalAbs) * 100)} % du total` : "";
      attachTooltip(rect, wrap, tooltip, point.x, `${fmt(point.y)}${unitSuffix}`, share, spec, point.y);
      svg.append(rect);
      if (points.length <= 10) {
        addText(svg, fmtShort(point.y), xAt(index), Math.min(y, baseline) - 6, "dc-chart__val");
      }
    });
  } else if (effectiveType === "line") {
    const d = points.map((point, index) => `${index ? "L" : "M"} ${xAt(index)} ${yAt(point.y)}`).join(" ");
    svg.append(svgElement("path", { d, class: "dc-chart__line", fill: "none" }));
  } else if (effectiveType === "area") {
    const line = points.map((point, index) => `${index ? "L" : "M"} ${xAt(index)} ${yAt(point.y)}`).join(" ");
    const d = `${line} L ${xAt(points.length - 1)} ${baseline} L ${xAt(0)} ${baseline} Z`;
    svg.append(svgElement("path", { d, class: "dc-chart__area" }));
  } else if (circular) {
    if (points.some((point) => point.y < 0)) throw new TypeError("Un graphique en parts exige des valeurs positives.");
    const total = points.reduce((sum, point) => sum + Math.max(0, point.y), 0);
    if (!(total > 0)) throw new TypeError("Les parts du graphique doivent avoir une somme positive.");
    const cx = width / 2, cy = 198, radius = 128;
    let angle = -Math.PI / 2;
    points.forEach((point, index) => {
      if (point.y <= 0) return;
      const next = angle + point.y / total * Math.PI * 2;
      const x1 = cx + radius * Math.cos(angle), y1 = cy + radius * Math.sin(angle);
      const x2 = cx + radius * Math.cos(next), y2 = cy + radius * Math.sin(next);
      const large = next - angle > Math.PI ? 1 : 0;
      const d = point.y / total > 0.999999
        ? `M ${cx} ${cy - radius} A ${radius} ${radius} 0 1 1 ${cx - 0.01} ${cy - radius} A ${radius} ${radius} 0 1 1 ${cx} ${cy - radius} Z`
        : `M ${cx} ${cy} L ${x1} ${y1} A ${radius} ${radius} 0 ${large} 1 ${x2} ${y2} Z`;
      const slice = svgElement("path", { d, tabindex: "0", class: `dc-chart__slice dc-chart__slice-${index % 6}` });
      const pct = fmt((point.y / total) * 100);
      const nativeTitle = svgElement("title");
      nativeTitle.textContent = `${point.x}: ${fmt(point.y)}${unitSuffix} (${pct} %)`;
      slice.append(nativeTitle);
      attachTooltip(slice, wrap, tooltip, point.x, `${fmt(point.y)}${unitSuffix}`, `${pct} % du total`, spec, point.y);
      svg.append(slice);
      angle = next;
    });
    if (effectiveType === "donut") {
      svg.append(svgElement("circle", { cx, cy, r: 68, class: "dc-chart__donut-hole" }));
      addText(svg, fmtShort(total), cx, cy + 4, "dc-chart__donut-total");
      addText(svg, "TOTAL", cx, cy + 20, "dc-chart__donut-sub");
    }
    points.slice(0, 6).forEach((point, index) => {
      const legendY = 368 + Math.floor(index / 3) * 20;
      const legendX = 64 + (index % 3) * 228;
      svg.append(svgElement("rect", {
        x: legendX, y: legendY - 9, width: 10, height: 10, rx: 3,
        class: `dc-chart__slice dc-chart__slice-${index % 6}`,
      }));
      const pct = fmt((point.y / total) * 100);
      addText(svg, `${clip(point.x, 22)} · ${pct} %`, legendX + 15, legendY, "dc-chart__legend", "start");
    });
  }

  if (effectiveType === "scatter" || effectiveType === "line" || effectiveType === "area") {
    points.forEach((point, index) => {
      const dot = svgElement("circle", {
        cx: xAt(index), cy: yAt(point.y), r: 4.5, tabindex: "0", class: "dc-chart__point",
      });
      const nativeTitle = svgElement("title");
      nativeTitle.textContent = `${point.x}: ${fmt(point.y)}${unitSuffix}`;
      dot.append(nativeTitle);
      attachTooltip(dot, wrap, tooltip, point.x, `${fmt(point.y)}${unitSuffix}`, "", spec, point.y);
      svg.append(dot);
    });
  }

  if (!circular) {
    const labelStep = Math.max(1, Math.ceil(points.length / 8));
    points.forEach((point, index) => {
      if (index % labelStep === 0 || index === points.length - 1) {
        const label = addText(svg, clip(point.x, 16), xAt(index), height - bottom + 22, "dc-chart__label");
        if (/^\d{4}[-/.]\d{1,2}/.test(point.x)) {
          label.setAttribute("text-anchor", "end");
          label.setAttribute("transform", `rotate(-32 ${xAt(index)} ${height - bottom + 22})`);
        }
      }
    });
    if (spec.x_label) addText(svg, spec.x_label, width / 2, height - 14, "dc-chart__axis-label");
  }
  const yLabel = [spec.y_label, spec.unit].filter(Boolean).join(" · ");
  if (yLabel && !circular) {
    const text = addText(svg, yLabel, 18, height / 2, "dc-chart__axis-label");
    text.setAttribute("transform", `rotate(-90 18 ${height / 2})`);
  }

  const needsMorePoints = ["line", "area", "scatter"].includes(effectiveType) && points.length < 2;
  if (needsMorePoints) {
    const caption = document.createElement("p");
    caption.className = "dc-chart__caption is-warning";
    caption.textContent = "Données insuffisantes pour montrer une tendance : au moins 2 observations sont nécessaires.";
    wrap.append(svg, caption, tooltip);
  } else {
    wrap.append(svg, tooltip);
  }
  container.replaceChildren(wrap);
  return svg;
}
