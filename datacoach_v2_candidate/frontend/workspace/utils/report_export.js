/**
 * DataCoach V2 · Export de rapport HTML autonome (hors-ligne, SVG intégrés, empreintes SHA-256).
 * Aucun HTML arbitraire du modèle n'est exécuté : tout texte est échappé.
 */

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]
  ));
}

const CLEANING_KIND_LABELS = {
  trim_text: "Retrait espaces",
  remove_exact_duplicates: "Suppression doublons",
  remove_column_duplicates: "Dédoublonnage par colonnes",
  fill_missing_values: "Imputation valeurs manquantes",
  drop_missing_rows: "Suppression lignes incomplètes",
  normalize_case: "Normalisation de casse",
  drop_columns: "Suppression colonnes",
  clip_outliers_iqr: "Écrêtage valeurs aberrantes (IQR)",
};

const SAFE_EXPORT_SVG_TAGS = new Set([
  "svg", "g", "defs", "clippath", "path", "rect", "circle", "ellipse", "line",
  "polyline", "polygon", "text", "tspan", "title", "desc", "use", "style",
  "lineargradient", "radialgradient", "stop",
]);
const SAFE_EXPORT_SVG_ATTRS = new Set([
  "xmlns", "width", "height", "viewbox", "preserveaspectratio", "id", "class",
  "transform", "d", "x", "y", "x1", "y1", "x2", "y2", "cx", "cy", "r", "rx", "ry",
  "points", "offset", "fill", "fill-opacity", "fill-rule", "clip-rule", "stroke",
  "stroke-width", "stroke-linecap", "stroke-linejoin", "stroke-dasharray",
  "stroke-opacity", "stroke-miterlimit", "opacity", "clip-path", "font-family",
  "font-size", "font-weight", "font-style", "text-anchor", "dominant-baseline",
  "shape-rendering", "stop-color", "stop-opacity", "style", "href", "type",
]);

function sanitizeExportSvg(raw) {
  const source = String(raw ?? "").trim();
  if (!source || source.length > 1_200_000) return "";
  if (typeof globalThis.DOMParser === "function") {
    try {
      const parsed = new globalThis.DOMParser().parseFromString(source, "image/svg+xml");
      const root = parsed.documentElement;
      if (!root || root.localName !== "svg" || parsed.querySelector("parsererror")) return "";
      const walk = (node) => {
        if (node.nodeType === 3) return esc(node.textContent || "");
        if (node.nodeType !== 1) return "";
        const tag = String(node.localName || "").toLowerCase();
        if (!SAFE_EXPORT_SVG_TAGS.has(tag)) return "";
        if (tag === "style") {
          const css = String(node.textContent || "");
          if (/url\s*\(|@import|@font-face|expression\s*\(|javascript\s*:|[<>]/i.test(css)) return "";
          return `<style type="text/css">${css.slice(0, 8000)}</style>`;
        }
        const attrs = [];
        for (const attr of node.attributes || []) {
          const name = String(attr.localName || "").toLowerCase();
          const val = String(attr.value || "");
          if (!SAFE_EXPORT_SVG_ATTRS.has(name) || name.startsWith("on")) continue;
          if (/[<>]|javascript\s*:|vbscript\s*:|data\s*:/i.test(val)) continue;
          if (name === "href" && !/^#[\w.-]+$/.test(val)) continue;
          if (name === "clip-path" && !/^url\(#[\w.-]+\)$/.test(val)) continue;
          if (name === "fill" && /^url\(/i.test(val) && !/^url\(#[\w.-]+\)$/.test(val)) continue;
          if (name === "style" && /url\s*\(|@import|expression\s*\(/i.test(val)) continue;
          attrs.push(`${attr.localName}="${esc(val)}"`);
        }
        const inner = Array.from(node.childNodes || []).map(walk).join("");
        return `<${node.localName}${attrs.length ? ` ${attrs.join(" ")}` : ""}>${inner}</${node.localName}>`;
      };
      return walk(root);
    } catch {
      return "";
    }
  }
  // Environnement sans DOMParser (ex. Node) : vérification conservatrice stricte
  if (!/^<svg[\s>]/i.test(source) || !/<\/svg>\s*$/i.test(source)) return "";
  if (/<\s*(script|foreignobject|iframe|object|embed|link|meta|animate|set)\b/i.test(source)) return "";
  if (/\son[a-z]+\s*=|javascript\s*:|vbscript\s*:|data\s*:/i.test(source)) return "";
  return source;
}

export function buildStandaloneReportHtml({
  title = "Rapport d’analyse Data Cleaner AI",
  projectName = "",
  datasetName = "Dataset actif",
  versionId = "",
  sha256 = "",
  scope = "",
  exportedAt = new Date().toLocaleString("fr-FR"),
  kpis = [],
  automaticInsights = [],
  chartSvgs = [],
  summaryText = "",
  warnings = [],
  cleaningOperations = [],
  profileSummary = "",
  profileColumns = [],
  evidenceOperations = [],
}) {
  const kpiCards = kpis.map((k) => `
    <div class="kpi">
      <span>${esc(k.label)}</span>
      <strong>${esc(k.value)}</strong>
    </div>`).join("");

  const chartsHtml = chartSvgs.map((item) => {
    const safeSvg = sanitizeExportSvg(item.svg);
    if (!safeSvg) return "";
    return `
    <figure class="chart">
      ${safeSvg}
      ${item.caption ? `<figcaption>${esc(item.caption)}</figcaption>` : ""}
    </figure>`;
  }).join("");

  const conclusionsHtml = automaticInsights.length
    ? `<ol class="conclusions-list">${automaticInsights.slice(0, 6).map((insight) => `
        <li><strong>${esc(insight.title || "Constat")}</strong> ${esc(insight.fact || insight.text || "")}</li>`).join("")}</ol>`
    : `<p class="muted">Le profil ne contient pas encore assez d’éléments pour établir des constats automatiques.</p>`;
  const insightsHtml = automaticInsights.map((insight, index) => `
    <article class="finding">
      <div class="finding-heading"><span>Analyse ${index + 1} · ${esc(insight.kind || "Analyse automatique")}</span><h3>${esc(insight.title || "Constat")}</h3></div>
      <section><h4>Fait mesuré</h4><p>${esc(insight.fact || insight.text || "")}</p></section>
      <section><h4>Explication possible · hypothèse</h4><p>${esc(insight.hypothesis || "Aucune explication causale n’a été testée.")}</p></section>
      <section><h4>Ce qu’il faut en retenir</h4><p>${esc(insight.takeaway || "Interpréter ce constat avec les limites de la méthode.")}</p></section>
      <div class="certainty-line"><strong>Niveau de certitude</strong><span>${esc(insight.certainty || "Constat descriptif; aucune causalité établie.")}</span></div>
    </article>`).join("");

  const warningsHtml = warnings.length
    ? `<ul>${warnings.map((w) => `<li>${esc(w)}</li>`).join("")}</ul>`
    : `<p class="muted">Aucun avertissement signalé.</p>`;

  const cleaningHtml = cleaningOperations.length
    ? `<section class="card">
        <h2>Audit du nettoyage et provenance</h2>
        <table>
          <thead><tr><th>Opération</th><th>Avant</th><th>Après</th><th>Détail</th></tr></thead>
          <tbody>
            ${cleaningOperations.map((op) => `
              <tr>
                <td><strong>${esc(CLEANING_KIND_LABELS[op.kind] || op.kind || "Opération")}</strong></td>
                <td class="mono">${esc(op.rows_before ?? "—")} lignes</td>
                <td class="mono">${esc(op.rows_after ?? "—")} lignes</td>
                <td>${esc(op.detail || op.reason || "—")}</td>
              </tr>`).join("")}
          </tbody>
        </table>
      </section>`
    : "";

  const profileHtml = profileColumns.length
    ? `<section class="card">
        <h2>Profil des colonnes</h2>
        ${profileSummary ? `<p class="muted">${esc(profileSummary)}</p>` : ""}
        <ul>${profileColumns.map((line) => `<li>${esc(line)}</li>`).join("")}</ul>
      </section>`
    : "";

  const evidenceHtml = evidenceOperations.length
    ? `<section class="card">
        <h2>Preuves d’exécution &amp; empreintes SHA-256</h2>
        ${evidenceOperations.map((op, i) => `
          <details class="ev">
            <summary>Calcul ${i + 1} · ${esc(String(op.language || "python").toUpperCase())} · ${esc(op.status || "—")} · ${esc(op.duration_ms ?? "—")} ms · SHA-256: ${esc((op.code_sha256 || "—").slice(0, 16))}</summary>
            ${op.code ? `<pre>${esc(op.code)}</pre>` : `<p class="muted">Code non disponible.</p>`}
          </details>`).join("")}
      </section>`
    : "";

  return `<!doctype html>
<html lang="fr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>${esc(title)} — ${esc(datasetName)}</title>
  <style>
    :root {
      --bg: #F7F7F5; --surface: #FFFFFF; --ink: #141416; --muted: #636368;
      --line: #E6E6E9; --outline: #D4D4D8; --primary: #634EE0; --cyan: #3B6E7D;
      --lime: #4A6B38; --coral: #A64444; --solar: #7D5B1B;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0; padding: 32px 20px; background: var(--bg); color: var(--ink);
      font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; line-height: 1.55;
      background-image: linear-gradient(to right, rgba(20,20,24,0.04) 1px, transparent 1px),
                        linear-gradient(to bottom, rgba(20,20,24,0.04) 1px, transparent 1px);
      background-size: 24px 24px;
    }
    .doc { max-width: 960px; margin: 0 auto; background: var(--surface); border: 1px solid var(--line); border-radius: 16px; padding: 36px 40px; }
    header { border-bottom: 1px solid var(--line); padding-bottom: 20px; margin-bottom: 26px; }
    .meta { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px; font-family: ui-monospace, Consolas, monospace; font-size: 11.5px; color: var(--cyan); text-transform: uppercase; letter-spacing: 0.05em; }
    h1 { margin: 10px 0 6px; font-size: 30px; letter-spacing: -0.03em; }
    h2 { margin: 0 0 12px; font-size: 17px; }
    h3 { margin: 0 0 8px; font-size: 14px; }
    .scope { margin: 0; color: var(--muted); font-size: 14px; }
    .fingerprint { margin-top: 10px; font-family: ui-monospace, Consolas, monospace; font-size: 11px; color: var(--muted); word-break: break-all; }
    .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; margin-bottom: 26px; }
    .kpi { padding: 14px 16px; border: 1px solid var(--line); border-radius: 12px; background: var(--bg); }
    .kpi span { display: block; font-size: 11.5px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; margin-bottom: 4px; }
    .kpi strong { font-size: 22px; color: var(--cyan); }
    .charts { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 14px; margin-bottom: 26px; }
    .chart { margin: 0; padding: 16px; border: 1px solid var(--line); border-radius: 12px; background: var(--bg); break-inside: avoid; }
    .chart svg { display: block; width: 100%; height: auto; }
    .chart figcaption { margin-top: 6px; font-family: ui-monospace, Consolas, monospace; font-size: 11px; color: var(--muted); }
    .conclusions { margin: 0 0 23px; padding: 16px 19px; border: 1px solid var(--line); border-radius: 9px; background: #F4F7FA; }
    .conclusions h2 { color: #1E3A5F; }
    .conclusions-list { margin: 0; padding-left: 20px; color: var(--ink); font-size: 13px; }
    .conclusions-list li { margin: 6px 0; padding-left: 3px; }
    .findings { display: grid; gap: 13px; margin: 0 0 24px; }
    .finding { padding: 16px 19px; border: 1px solid var(--line); border-left: 3px solid var(--cyan); border-radius: 9px; background: var(--surface); break-inside: avoid; }
    .finding-heading { margin-bottom: 12px; }
    .finding-heading span { color: var(--cyan); font-size: 10px; font-weight: 700; text-transform: uppercase; letter-spacing: .05em; }
    .finding-heading h3 { margin: 4px 0 0; color: #1E3A5F; font-size: 16px; }
    .finding section { margin-top: 9px; }
    .finding h4 { margin: 0 0 3px; color: #1E3A5F; font-size: 11.5px; }
    .finding p { margin: 0; color: var(--ink); font-size: 12.5px; }
    .certainty-line { display: flex; flex-wrap: wrap; gap: 5px 8px; margin-top: 12px; padding-top: 9px; border-top: 1px solid var(--line); color: var(--muted); font-size: 10.5px; }
    .certainty-line strong { color: var(--cyan); }
    .certainty-table { margin: 0 0 22px; }
    .dc-chart__title { fill: var(--ink); font-size: 16px; font-weight: 700; }
    .dc-chart__axis { stroke: var(--outline); stroke-width: 1.2; }
    .dc-chart__grid { stroke: var(--line); stroke-width: 1; stroke-dasharray: 2 3; }
    .dc-chart__tick, .dc-chart__axis-label, .dc-chart__val { fill: var(--muted); font-family: ui-monospace, Consolas, monospace; font-size: 11px; }
    .dc-chart__label, .dc-chart__legend { fill: var(--ink); font-size: 11.5px; }
    .dc-chart__bar { fill: var(--cyan); rx: 4; ry: 4; }
    .dc-chart__bar--lead { fill: var(--primary); }
    .dc-chart__line { stroke: var(--cyan); stroke-width: 2.5; fill: none; }
    .dc-chart__point { fill: var(--solar); stroke: var(--surface); stroke-width: 2; }
    .dc-chart__area { fill: rgba(59,110,125,0.18); stroke: var(--cyan); stroke-width: 2.5; }
    .dc-chart__slice-0 { fill: var(--cyan); } .dc-chart__slice-1 { fill: var(--lime); } .dc-chart__slice-2 { fill: var(--primary); }
    .dc-chart__slice-3 { fill: var(--solar); } .dc-chart__slice-4 { fill: var(--coral); } .dc-chart__slice-5 { fill: var(--muted); }
    .dc-chart__donut-hole { fill: var(--bg); }
    .dc-chart__donut-total { fill: var(--ink); font-size: 20px; font-weight: 700; }
    .dc-chart__donut-sub { fill: var(--muted); font-size: 10px; text-transform: uppercase; }
    .two-col { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 14px; margin-bottom: 22px; }
    .card { padding: 18px 20px; border: 1px solid var(--line); border-radius: 12px; background: var(--bg); margin-bottom: 18px; break-inside: avoid; }
    .muted { color: var(--muted); font-size: 13.5px; margin: 0; }
    .mono { font-family: ui-monospace, Consolas, monospace; font-size: 12px; }
    ul { margin: 0; padding-left: 18px; font-size: 13.5px; color: var(--muted); }
    table { width: 100%; border-collapse: collapse; font-size: 13px; }
    th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--line); }
    th { font-family: ui-monospace, Consolas, monospace; font-size: 11px; color: var(--muted); text-transform: uppercase; }
    details.ev { border: 1px solid var(--line); border-radius: 8px; background: var(--surface); padding: 10px 12px; margin-top: 8px; }
    details.ev summary { cursor: pointer; font-family: ui-monospace, Consolas, monospace; font-size: 12px; font-weight: 600; color: var(--primary); }
    details.ev pre { margin: 10px 0 0; padding: 12px; background: var(--bg); border-radius: 6px; overflow-x: auto; font-size: 11.5px; }
    footer { margin-top: 28px; padding-top: 14px; border-top: 1px solid var(--line); font-family: ui-monospace, Consolas, monospace; font-size: 11px; color: var(--muted); display: flex; justify-content: space-between; flex-wrap: wrap; gap: 8px; }
    @media print { body { background: #fff; padding: 0; } .doc { border: 0; padding: 0; } }
  </style>
</head>
<body>
  <article class="doc">
    <header>
      <div class="meta">
        <span>Data Cleaner AI · Rapport analytique autonome</span>
        <span>${esc(exportedAt)}</span>
      </div>
      <h1>${esc(title)}</h1>
      <p class="scope">${projectName ? `<strong>${esc(projectName)}</strong> · ` : ""}${esc(datasetName)}${versionId ? ` · v${esc(versionId.slice(0, 8))}` : ""}</p>
      ${scope ? `<p class="scope" style="margin-top:4px">${esc(scope)}</p>` : ""}
      ${sha256 ? `<div class="fingerprint">SHA-256 dataset : ${esc(sha256)}</div>` : ""}
    </header>

    <section class="conclusions"><h2>Conclusions principales</h2>${conclusionsHtml}</section>
    ${kpiCards ? `<section><h2>Indicateurs clés</h2><div class="kpis">${kpiCards}</div></section>` : ""}
    ${insightsHtml ? `<section><h2>Analyses détaillées</h2><div class="findings">${insightsHtml}</div></section>` : ""}
    ${chartsHtml ? `<section><h2>Visualisations</h2><div class="charts">${chartsHtml}</div></section>` : ""}

    <section class="certainty-table">
      <h2>Niveau de certitude</h2>
      <table><thead><tr><th>Statut</th><th>Éléments</th></tr></thead><tbody>
        <tr><td><strong>Faits mesurés</strong></td><td>Valeurs, effectifs et graphiques calculés sur la version active du dataset.</td></tr>
        <tr><td><strong>Hypothèses</strong></td><td>Explications possibles présentées comme pistes; elles ne sont pas démontrées par ces statistiques descriptives.</td></tr>
        <tr><td><strong>Inconnu</strong></td><td>Causes, représentativité et éléments externes non fournis ou non testés.</td></tr>
      </tbody></table>
    </section>

    <div class="two-col">
      <div class="card" style="margin-bottom:0">
        <h3 style="color:var(--lime)">Méthode &amp; lecture</h3>
        <p class="muted" style="white-space:pre-line">${esc(summaryText || "Observations basées sur les calculs locaux exécutés.")}</p>
      </div>
      <div class="card" style="margin-bottom:0">
        <h3 style="color:var(--coral)">Limites &amp; avertissements</h3>
        ${warningsHtml}
      </div>
    </div>

    ${cleaningHtml}
    ${profileHtml}
    ${evidenceHtml}

    <footer>
      <span>Généré localement par Data Cleaner AI (hors-ligne, sans dépendance externe)</span>
      <span>${esc(datasetName)}</span>
    </footer>
  </article>
</body>
</html>`;
}
