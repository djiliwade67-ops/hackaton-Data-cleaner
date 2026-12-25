/**
 * DataCoach V2 · Stitch Views Controller
 * Relie les 11 écrans du design Stitch au backend réel via workspace.js / api_client.js.
 * Aucune donnée fictive : tout provient de SQLite, du profilage et des exécutions locales.
 */
import { buildStandaloneReportHtml } from "./utils/report_export.js?v=20261225-st13";

const $ = (id) => document.getElementById(id);
const root = $("dc-v3");
const ws = () => window.__dcWorkspace;

const DIST_PALETTE = [
  "var(--outline)",
  "color-mix(in srgb, var(--cyan) 65%, var(--bg))",
  "var(--cyan)",
  "color-mix(in srgb, var(--cyan) 80%, var(--ink))",
  "var(--lime)",
  "var(--cyan)",
  "color-mix(in srgb, var(--cyan) 65%, var(--bg))",
  "var(--primary)",
  "var(--coral)",
];
const PROJECT_VIZ_COLORS = ["var(--cyan)", "var(--lime)", "var(--primary)", "var(--solar)", "var(--muted)", "var(--coral)"];
const VIEWS = ["projets", "import", "workspace", "explorer", "quality", "semantic", "agent", "detail", "report", "history", "settings"];

let activeNav = "projets";
let selectedExplorerCol = "";
let filterExplorerNulls = false;
let selectedQualityAction = null;
let selectedTimelineId = null;
let cachedDatasetsByProject = new Map();
let cachedProfilesByRef = new Map();
let cachedConfigStatus = null;
let semanticOverridesCache = {};
let agentProofDismissed = false;
let agentProofForceShown = false;
let agentProofSelectedIdx = 0;
let agentProofExpanded = false;
let agentProofTypeOverride = "auto";
let lastRenderedProofSvg = null;
let lastRenderedProofTitle = "diagramme";
let pendingDuplicateDataset = null;

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]
  ));
}

function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = String(value);
    else if (key === "style") node.setAttribute("style", value);
    else if (key.startsWith("on") && typeof value === "function") node.addEventListener(key.slice(2), value);
    else if (value !== false && value != null) node.setAttribute(key, value === true ? "" : String(value));
  }
  for (const child of Array.isArray(children) ? children : [children]) {
    if (child == null || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

function fmtNum(v, maxFrac = 2) {
  const n = Number(v);
  if (!Number.isFinite(n)) return "—";
  return new Intl.NumberFormat("fr-FR", { maximumFractionDigits: maxFrac }).format(n);
}

function fmtDate(raw) {
  if (!raw) return "—";
  const parsed = new Date(String(raw).includes("T") ? raw : String(raw).replace(" ", "T") + "Z");
  if (Number.isNaN(parsed.getTime())) return String(raw);
  return parsed.toLocaleString("fr-FR", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
}

function shortRef(ref) {
  return ref ? `${ref.project_id}:${ref.dataset_id}:${ref.version_id}` : "";
}

function shortVersion(versionId) {
  return versionId ? `v${String(versionId).slice(0, 6)}` : "—";
}

function getActiveDataset(state) {
  if (!state?.ref) return null;
  return (state.datasets || []).find((d) =>
    d.ref?.dataset_id === state.ref.dataset_id && d.ref?.version_id === state.ref.version_id) || null;
}

function getActiveProject(state) {
  if (!state) return null;
  const pid = state.ref?.project_id || $("project-select")?.value;
  return (state.projects || []).find((p) => p.project_id === pid) || null;
}

/* ---------- Navigation ---------- */
function closeMobileSidebar() {
  $("st-sidebar")?.classList.remove("open");
  $("st-sidebar-backdrop")?.classList.remove("open");
}

function setNav(nav, { persist = true } = {}) {
  if (!VIEWS.includes(nav)) nav = "projets";
  activeNav = nav;
  root.dataset.stitchActive = nav;
  if (persist) {
    try { localStorage.setItem("dc-active-nav", nav); } catch { /* facultatif */ }
  }
  closeMobileSidebar();

  for (const section of document.querySelectorAll("[data-stitch-view]")) {
    section.hidden = section.dataset.stitchView !== nav;
  }
  const processing = $("processing");
  if (processing) processing.hidden = true;

  if (nav === "agent") {
    const drawer = $("drawer");
    if (drawer) drawer.hidden = true;
    $("open-drawer")?.setAttribute("aria-expanded", "false");
  }

  const sidebarTarget = nav === "semantic" ? "quality" : nav === "detail" ? "agent" : nav === "import" ? "workspace" : nav;
  for (const btn of document.querySelectorAll(".st-nav-item[data-nav]")) {
    if (btn.dataset.nav === sidebarTarget) btn.setAttribute("aria-current", "page");
    else btn.removeAttribute("aria-current");
  }

  const state = ws()?.getState();
  updateSidebarStatus(state);

  if (nav === "projets") void renderProjectsView(state);
  else if (nav === "workspace") renderWorkspaceView(state);
  else if (nav === "explorer") {
    void ws()?.loadDatasetExplorer().then(() => enhanceExplorerTable());
  } else if (nav === "quality") {
    void ensureInspectionAndRenderQuality(state);
  } else if (nav === "semantic") {
    void ensureInspectionAndRenderSemantic(state);
  } else if (nav === "agent") {
    ws()?.syncThreads?.();
    renderAgentView(state);
  } else if (nav === "detail") {
    renderDetailView(state);
  } else if (nav === "history") {
    renderHistoryView(state);
  } else if (nav === "settings") {
    void renderSettingsView(state);
  }
  window.scrollTo({ top: 0, behavior: "instant" });
}

function updateSidebarStatus(state) {
  const titleEl = $("st-sidebar-status-title");
  const textEl = $("st-sidebar-status-text");
  const dotEl = $("st-sidebar-status-dot");
  if (!titleEl || !textEl || !dotEl) return;

  dotEl.className = "st-sidebar-status-dot";
  if (!state?.api) {
    titleEl.textContent = "SESSION LOCALE";
    textEl.textContent = "Connexion au serveur local…";
    dotEl.classList.add("warn");
    return;
  }
  if (state.busy) {
    titleEl.textContent = "CALCUL EN COURS";
    textEl.textContent = "Exécution vérifiée dans le navigateur…";
    dotEl.classList.add("busy");
    return;
  }
  const ds = getActiveDataset(state);
  const badge = $("st-nav-quality-badge");
  const issueCount = Array.isArray(state.inspection?.quality_issues) ? state.inspection.quality_issues.length : 0;
  if (badge) {
    badge.hidden = issueCount === 0;
    badge.textContent = String(issueCount);
  }
  if (activeNav === "agent") {
    titleEl.textContent = "AGENT ACTIF";
    textEl.textContent = ds ? `Prêt sur ${shortVersion(ds.version_id)}` : "En attente d’un dataset";
  } else if (ds) {
    titleEl.textContent = "TRAÇABILITÉ ACTIVE";
    const kind = ds.version_kind === "prepared" ? "préparée" : "source";
    textEl.textContent = `Version ${shortVersion(ds.version_id)} · ${kind}`;
  } else {
    titleEl.textContent = "STUDIO ACTIF";
    textEl.textContent = `${state.projects.length} projet(s) · prêt à importer`;
  }

  const avatar = $("st-avatar-btn");
  if (avatar) {
    const project = getActiveProject(state);
    avatar.textContent = project?.name ? project.name.trim().slice(0, 2).toUpperCase() : "DC";
  }
}

/* ---------- Helper: Compute Completeness ---------- */
function computeCompleteness(inspection) {
  const schema = Array.isArray(inspection?.schema) ? inspection.schema : [];
  const profile = inspection?.profile || {};
  const rows = Number(Object.values(profile)[0]?.rows ?? profile.row_count ?? 0);
  const cells = rows * schema.length;
  if (!cells) return { rows, cols: schema.length, missing: 0, pct: 100 };
  const missing = Object.values(profile).reduce((s, item) => s + (Number(item?.missing) || 0), 0);
  return { rows, cols: schema.length, missing, pct: Math.max(0, (100 * (cells - missing)) / cells) };
}

function buildMiniSparkline(pct) {
  const yEnd = Math.max(12, Math.min(68, 72 - (pct - 50) * 1.1));
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 280 86");
  svg.setAttribute("width", "100%");
  svg.setAttribute("height", "86");
  const d1 = `M 12 64 Q 80 58, 130 48 T 210 ${Math.round(yEnd + 6)} T 268 ${Math.round(yEnd)}`;
  const d2 = `M 12 72 Q 110 66, 268 ${Math.round(yEnd + 18)}`;
  const p2 = document.createElementNS("http://www.w3.org/2000/svg", "path");
  p2.setAttribute("d", d2); p2.setAttribute("fill", "none"); p2.setAttribute("stroke", "var(--lime)");
  p2.setAttribute("stroke-width", "1.8"); p2.setAttribute("stroke-dasharray", "4 4");
  const p1 = document.createElementNS("http://www.w3.org/2000/svg", "path");
  p1.setAttribute("d", d1); p1.setAttribute("fill", "none"); p1.setAttribute("stroke", "var(--cyan)");
  p1.setAttribute("stroke-width", "2.6"); p1.setAttribute("stroke-linecap", "round");
  const dot = document.createElementNS("http://www.w3.org/2000/svg", "circle");
  dot.setAttribute("cx", "268"); dot.setAttribute("cy", String(Math.round(yEnd))); dot.setAttribute("r", "4.5");
  dot.setAttribute("fill", "var(--solar)"); dot.setAttribute("stroke", "var(--surface)"); dot.setAttribute("stroke-width", "1.5");
  svg.append(p2, p1, dot);
  return svg;
}

/* ---------- 01 · Projets ---------- */
async function renderProjectsView(state) {
  if (!state?.api) return;
  const grid = $("st-projects-grid");
  const countEl = $("st-projects-count");
  const resumeSection = $("st-resume-section");
  const emptyBanner = $("st-projects-empty-banner");
  const projects = state.projects || [];
  if (countEl) countEl.textContent = `${projects.length} espace${projects.length > 1 ? "s" : ""} actif${projects.length > 1 ? "s" : ""}`;
  if (emptyBanner) emptyBanner.hidden = projects.length > 0 && state.datasets.length > 0;

  // Populate Resume card from active project/dataset
  const activeProject = getActiveProject(state);
  const activeDs = getActiveDataset(state);
  if (resumeSection && activeProject && activeDs) {
    resumeSection.hidden = false;
    $("st-resume-title").textContent = activeProject.name;
    $("st-resume-file").textContent = `${activeDs.name} · ${shortVersion(activeDs.version_id)}`;
    $("st-resume-badge").textContent = state.history?.length ? "Investigation en cours" : "Dataset prêt";
    const stats = state.inspection ? computeCompleteness(state.inspection) : null;
    if (stats) {
      $("st-resume-stats").textContent = `${fmtNum(stats.rows, 0)} obs. · ${stats.cols} col.`;
      $("st-resume-desc").textContent = state.history?.length
        ? `${state.history.length} échange(s) enregistrés dans SQLite. Complétude observée : ${fmtNum(stats.pct, 1)} %.`
        : `Jeu de données indexé avec ${fmtNum(stats.rows, 0)} lignes et ${stats.cols} colonnes (${fmtNum(stats.pct, 1)} % renseignées).`;
      $("st-resume-spark-value").textContent = `${fmtNum(stats.pct, 1)} %`;
      $("st-resume-spark-svg").replaceChildren(buildMiniSparkline(stats.pct));
    } else {
      $("st-resume-stats").textContent = activeDs.source_format ? String(activeDs.source_format).toUpperCase() : "Prêt";
      $("st-resume-desc").textContent = "Reprenez votre espace de travail ou posez une nouvelle question à l’agent.";
      $("st-resume-spark-value").textContent = shortVersion(activeDs.version_id);
      $("st-resume-spark-svg").replaceChildren(buildMiniSparkline(88));
    }
  } else if (resumeSection) {
    resumeSection.hidden = true;
  }

  // Fetch dataset list per project in parallel (cached lightly)
  await Promise.all(projects.map(async (project) => {
    try {
      const ds = await state.api.listDatasets(project.project_id);
      cachedDatasetsByProject.set(project.project_id, ds);
    } catch { /* ignore individual read errors */ }
  }));

  if (!grid) return;
  grid.replaceChildren();
  if (!projects.length) {
    grid.append(el("div", { class: "st-card", style: "grid-column:1/-1;text-align:center;padding:32px;color:var(--muted)" }, [
      el("strong", { style: "display:block;color:var(--ink);font-size:15px;margin-bottom:6px", text: "Aucun projet créé pour l’instant" }),
      el("span", { text: "Créez votre premier espace ou importez un fichier CSV, Excel, JSON ou PDF." }),
    ]));
    return;
  }

  for (const [idx, project] of projects.entries()) {
    const datasets = cachedDatasetsByProject.get(project.project_id) || [];
    const latest = datasets[0];
    const isCurrent = activeProject?.project_id === project.project_id;
    const badgeText = latest ? `${datasets.length} ver.` : "Vide";
    const badgeClass = latest ? (idx % 3 === 0 ? "st-badge-lime" : idx % 3 === 1 ? "st-badge-solar" : "st-badge-cyan") : "st-badge-neutral";

    const vizBars = el("div", { class: "st-project-card-viz", "aria-hidden": "true" });
    const seed = project.project_id.charCodeAt(0) + project.name.length;
    for (let i = 0; i < 6; i++) {
      const h = latest ? 16 + ((seed * (i + 3) + datasets.length * 11) % 36) : 10;
      const color = latest ? PROJECT_VIZ_COLORS[(idx + i) % PROJECT_VIZ_COLORS.length] : "var(--line)";
      vizBars.append(el("span", { style: `height:${h}px;background:${color}` }));
    }

    const card = el("article", {
      class: `st-project-card${isCurrent ? " active" : ""}`,
      onclick: async () => {
        const sel = $("project-select");
        if (sel && sel.value !== project.project_id) {
          sel.value = project.project_id;
          sel.dispatchEvent(new Event("change"));
          setNav(datasets.length ? "workspace" : "import");
        } else {
          setNav(state.response ? "workspace" : datasets.length ? "agent" : "import");
        }
      },
    }, [
      el("div", {}, [
        el("div", { class: "st-project-card-head" }, [
          el("h3", { text: project.name }),
          el("span", { class: `st-badge ${badgeClass}`, text: badgeText }),
        ]),
        el("div", { class: "st-project-card-file", text: latest ? `${latest.name} · ${shortVersion(latest.version_id)}` : "Aucun dataset importé" }),
      ]),
      vizBars,
      el("p", {
        class: "st-project-card-desc",
        text: latest
          ? `${latest.version_kind === "prepared" ? "Version préparée" : "Source originale"}${latest.sheet_name ? ` · feuille ${latest.sheet_name}` : ""} · rôle ${project.role}.`
          : "Cliquez pour importer un premier fichier dans cet espace.",
      }),
      el("div", { class: "st-project-card-foot" }, [
        el("span", { text: fmtDate(latest?.created_at || project.created_at) }),
        el("strong", { text: "Ouvrir →" }),
      ]),
    ]);
    grid.append(card);
  }
}

/* ---------- 02 · Import ---------- */
async function updateImportPreview(file) {
  const stateLabel = $("st-import-preview-state");
  const statsBox = $("st-import-preview-stats");
  const tableWrap = $("st-import-preview-table-wrap");
  const head = $("st-import-preview-head");
  const body = $("st-import-preview-body");
  const warn = $("st-import-preview-warn");
  const emptyHint = $("st-import-empty-hint");
  const launchBtn = $("st-import-launch-btn");

  if (!file) {
    stateLabel.textContent = "EN ATTENTE D’UN FICHIER";
    statsBox.hidden = true; tableWrap.hidden = true; warn.hidden = true;
    emptyHint.hidden = false; launchBtn.disabled = true;
    pendingDuplicateDataset = null;
    if ($("st-import-duplicate-banner")) $("st-import-duplicate-banner").hidden = true;
    return;
  }

  emptyHint.hidden = true;
  launchBtn.disabled = false;
  stateLabel.textContent = "PRÉVISUALISATION PRÊTE";
  head.replaceChildren(); body.replaceChildren();
  warn.hidden = true;
  pendingDuplicateDataset = null;
  if ($("st-import-duplicate-banner")) $("st-import-duplicate-banner").hidden = true;

  // Check SHA-256 duplicate against active project (non-blocking)
  const st = ws()?.getState();
  const projectId = $("project-select")?.value || st?.ref?.project_id;
  if (st?.api && projectId && window.crypto?.subtle) {
    try {
      const hashBuf = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
      const sha256 = [...new Uint8Array(hashBuf)].map((b) => b.toString(16).padStart(2, "0")).join("");
      const res = await st.api.checkDuplicateDataset(projectId, sha256);
      if (res?.duplicate && res.existing && $("st-import-duplicate-banner")) {
        pendingDuplicateDataset = res.existing;
        $("st-import-duplicate-text").textContent =
          `Ce fichier existe déjà dans ce projet : « ${res.existing.name} » (${shortVersion(res.existing.version_id)} · ${fmtDate(res.existing.created_at)}).`;
        $("st-import-duplicate-banner").hidden = false;
      }
    } catch { /* facultatif */ }
  }

  const isTextTabular = /\.(csv|tsv)$/i.test(file.name);
  const isJson = /\.json$/i.test(file.name);

  if (isTextTabular) {
    try {
      const sampleText = await file.slice(0, 128 * 1024).text();
      const firstLine = sampleText.split(/\r?\n/)[0] || "";
      const sep = /\.(tsv)$/i.test(file.name) || firstLine.split("\t").length > firstLine.split(",").length && firstLine.split("\t").length > firstLine.split(";").length
        ? "\t" : firstLine.split(";").length > firstLine.split(",").length ? ";" : ",";
      const lines = sampleText.split(/\r?\n/).filter((l) => l.trim()).slice(0, 8);
      const rows = lines.map((line) => line.split(sep).map((cell) => cell.trim().replace(/^"|"$/g, "")));
      const headers = rows.shift() || [];
      const visibleCols = headers.slice(0, 6);
      const trH = el("tr");
      for (const col of visibleCols) trH.append(el("th", { text: col || "—" }));
      head.append(trH);
      let missing = 0;
      for (const r of rows.slice(0, 4)) {
        const tr = el("tr");
        visibleCols.forEach((_, idx) => {
          const val = r[idx] ?? "";
          if (!val) missing++;
          tr.append(el("td", { style: !val ? "color:var(--coral)" : "", text: val || "null" }));
        });
        body.append(tr);
      }
      statsBox.replaceChildren(
        el("span", { style: "color:var(--cyan)", text: `${headers.length} colonne(s)` }),
        el("span", { style: "color:var(--lime)", text: `${(file.size / 1024).toFixed(1)} Ko` }),
        el("span", { style: "color:var(--muted)", text: `sep. ${sep === "\t" ? "TAB" : sep}` }),
      );
      statsBox.hidden = false;
      tableWrap.hidden = visibleCols.length === 0;
      if (missing > 0) {
        warn.textContent = `⚠ ${missing} cellule(s) vide(s) repérée(s) dans cet aperçu rapide. Le profil complet sera calculé à l’import.`;
        warn.hidden = false;
      }
    } catch {
      statsBox.hidden = true; tableWrap.hidden = true;
    }
  } else if (isJson) {
    try {
      const sampleText = await file.slice(0, 256 * 1024).text();
      const parsed = JSON.parse(sampleText);
      const rows = Array.isArray(parsed) ? parsed : (parsed.data || parsed.records || parsed.ventes || parsed.sales || [parsed]);
      if (Array.isArray(rows) && rows.length && typeof rows[0] === "object" && rows[0]) {
        const headers = Object.keys(rows[0]).slice(0, 6);
        const trH = el("tr");
        for (const col of headers) trH.append(el("th", { text: col }));
        head.append(trH);
        for (const row of rows.slice(0, 4)) {
          const tr = el("tr");
          for (const col of headers) {
            const v = row[col];
            const empty = v == null || v === "";
            tr.append(el("td", { style: empty ? "color:var(--coral)" : "", text: empty ? "null" : String(v) }));
          }
          body.append(tr);
        }
        statsBox.replaceChildren(
          el("span", { style: "color:var(--cyan)", text: `${rows.length} ligne(s) aperçu` }),
          el("span", { style: "color:var(--lime)", text: `${Object.keys(rows[0]).length} col.` }),
        );
        statsBox.hidden = false; tableWrap.hidden = false;
      }
    } catch {
      statsBox.replaceChildren(el("span", { style: "color:var(--muted)", text: "JSON prêt · validation complète côté serveur" }));
      statsBox.hidden = false; tableWrap.hidden = true;
    }
  } else {
    statsBox.replaceChildren(
      el("span", { style: "color:var(--cyan)", text: `${(file.size / 1024 / 1024).toFixed(2)} Mo` }),
      el("span", { style: "color:var(--lime)", text: "Traitement serveur prêt" }),
    );
    statsBox.hidden = false;
    tableWrap.hidden = true;
  }
}

/* ---------- 03 · Workspace ---------- */
function renderWorkspaceView(state) {
  const empty = $("st-workspace-empty");
  const grid = $("st-workspace-grid");
  const hasAnalysis = Boolean(state?.response && state?.inspection);
  if (empty) empty.hidden = hasAnalysis;
  if (grid) grid.style.opacity = hasAnalysis ? "1" : "0.65";

  const activity = $("st-workspace-activity");
  if (!activity) return;
  activity.replaceChildren();
  const events = [];
  for (const op of (state?.response?.operations || []).slice(-4).reverse()) {
    events.push({
      label: op.local_dashboard ? "Calcul tableau de bord local" : `Exécution ${String(op.language || "python").toUpperCase()}`,
      meta: `${op.status === "succeeded" ? "OK" : "Vérif."} · ${op.duration_ms ?? "—"} ms`,
    });
  }
  const ds = getActiveDataset(state);
  if (ds) events.push({ label: `Import ${ds.name}`, meta: shortVersion(ds.version_id) });
  if (!events.length) {
    activity.append(el("span", { style: "font-size:12.5px;color:var(--muted)", text: "Aucune activité enregistrée." }));
    return;
  }
  for (const ev of events.slice(0, 5)) {
    activity.append(el("div", { class: "st-activity-row" }, [
      el("span", { text: ev.label }),
      el("code", { text: ev.meta }),
    ]));
  }
}

/* ---------- 04 · Explorer & Column Inspector ---------- */
function enhanceExplorerTable() {
  const state = ws()?.getState();
  const data = state?.explorer;
  if (!data || !data.headers?.length) return;
  if (!selectedExplorerCol || !data.headers.includes(selectedExplorerCol)) {
    selectedExplorerCol = data.headers.find((h) => state.inspection?.semantic_map?.[h]?.role === "measure")
      || data.headers[0];
  }
  const head = $("dataset-explorer-head");
  if (!head) return;
  const visibleCols = data.headers.slice(0, 20);
  const tr = el("tr");
  for (const col of visibleCols) {
    const schemaEntry = (state.inspection?.schema || []).find((s) => s.name === col);
    const th = el("th", {
      class: `col-selectable${col === selectedExplorerCol ? " col-active" : ""}`,
      onclick: () => {
        selectedExplorerCol = col;
        enhanceExplorerTable();
      },
    }, [
      el("span", { text: col }),
      el("span", { class: "st-col-type", text: schemaEntry?.physical_type || "texte" }),
    ]);
    tr.append(th);
  }
  head.replaceChildren(tr);

  // Highlight active column cells & style nulls/numbers
  const activeIdx = visibleCols.indexOf(selectedExplorerCol);
  const bodyEl = $("dataset-explorer-body");
  if (filterExplorerNulls && activeIdx >= 0 && bodyEl) {
    const nullRows = data.rows.filter((r) => !String(r[selectedExplorerCol] ?? "").trim());
    const pageSize = Number($("dataset-explorer-page-size")?.value) || 25;
    bodyEl.replaceChildren();
    for (const row of nullRows.slice(0, pageSize)) {
      const btr = el("tr");
      visibleCols.forEach((col, i) => {
        const raw = String(row[col] ?? "").trim();
        btr.append(el("td", {
          class: `${i === activeIdx ? "col-active " : ""}${!raw ? "is-null" : /^-?\d+([.,]\d+)?$/.test(raw) ? "is-num" : ""}`.trim(),
          text: raw || "null",
        }));
      });
      bodyEl.append(btr);
    }
    if (!nullRows.length) {
      bodyEl.append(el("tr", {}, [el("td", { colspan: String(visibleCols.length), style: "color:var(--muted)", text: `Aucune valeur nulle dans « ${selectedExplorerCol} ».` })]));
    }
    const status = $("dataset-explorer-status");
    if (status) status.textContent = `Filtre nulles actif sur « ${selectedExplorerCol} » · ${fmtNum(nullRows.length, 0)} ligne(s) vide(s)`;
    const pageLabel = $("dataset-explorer-page-label");
    if (pageLabel) pageLabel.textContent = `${fmtNum(nullRows.length, 0)} ligne(s) nulle(s)`;
  } else {
    for (const bodyRow of bodyEl?.querySelectorAll("tr") || []) {
      [...bodyRow.children].forEach((td, i) => {
        td.classList.toggle("col-active", i === activeIdx);
        const raw = td.textContent.trim();
        if (!raw) { td.textContent = "null"; td.classList.add("is-null"); }
        else if (/^-?\d+([.,]\d+)?$/.test(raw)) td.classList.add("is-num");
      });
    }
  }
  const nullsBtn = $("st-insp-nulls-btn");
  if (nullsBtn) {
    nullsBtn.textContent = filterExplorerNulls ? "Tout afficher" : "Filtrer les nulles";
    nullsBtn.classList.toggle("st-btn-primary", filterExplorerNulls);
    nullsBtn.classList.toggle("st-btn-secondary", !filterExplorerNulls);
  }
  renderColumnInspector(data, selectedExplorerCol, state);
}

function renderColumnInspector(data, colName, state) {
  $("st-insp-col-name").textContent = colName || "—";
  const schemaEntry = (state?.inspection?.schema || []).find((s) => s.name === colName);
  $("st-insp-col-type").textContent = schemaEntry?.physical_type || "texte";

  const values = data.rows.map((r) => String(r[colName] ?? "").trim());
  const nonEmpty = values.filter(Boolean);
  const missing = values.length - nonEmpty.length;
  const missPct = values.length ? (missing / values.length) * 100 : 0;
  const distinct = new Set(nonEmpty).size;

  $("st-insp-missing").textContent = `${fmtNum(missing, 0)} (${fmtNum(missPct, 1)} %)`;
  $("st-insp-missing").className = missing > 0 ? "coral" : "lime";
  $("st-insp-distinct").textContent = fmtNum(distinct, 0);

  const nums = nonEmpty.map((v) => Number(v.replace(",", "."))).filter(Number.isFinite).sort((a, b) => a - b);
  const isNumeric = nonEmpty.length > 0 && nums.length / nonEmpty.length >= 0.8;

  const barsHost = $("st-insp-dist-bars");
  const axisHost = $("st-insp-dist-axis");
  barsHost.replaceChildren(); axisHost.replaceChildren();

  if (isNumeric) {
    const median = nums[Math.floor(nums.length / 2)];
    const min = nums[0], max = nums[nums.length - 1];
    $("st-insp-stat3-label").textContent = "Médiane";
    $("st-insp-stat3").textContent = fmtNum(median, 2);
    $("st-insp-stat4-label").textContent = "Étendue (Min–Max)";
    $("st-insp-stat4").textContent = `${fmtNum(min, 1)} – ${fmtNum(max, 1)}`;
    $("st-insp-dist-title").textContent = "HISTOGRAMME DES VALEURS";

    const q1 = nums[Math.floor(nums.length * 0.25)];
    const q3 = nums[Math.floor(nums.length * 0.75)];
    const iqr = q3 - q1;
    const outliers = nums.filter((v) => v < q1 - 1.5 * iqr || v > q3 + 1.5 * iqr).length;
    $("st-insp-dist-note").textContent = outliers > 0 ? `${outliers} atypique(s)` : "";

    const binCount = 9;
    const span = max - min || 1;
    const bins = new Array(binCount).fill(0);
    for (const v of nums) bins[Math.min(binCount - 1, Math.floor(((v - min) / span) * binCount))]++;
    const peak = Math.max(1, ...bins);
    bins.forEach((count, i) => {
      barsHost.append(el("div", {
        class: "st-dist-bar",
        title: `${count} ligne(s)`,
        style: `height:${Math.max(4, Math.round((count / peak) * 100))}%;background:${DIST_PALETTE[i % DIST_PALETTE.length]}`,
      }));
    });
    axisHost.append(el("span", { text: fmtNum(min, 1) }), el("span", { text: fmtNum(median, 1) }), el("span", { text: fmtNum(max, 1) }));
  } else {
    const counts = new Map();
    for (const v of nonEmpty) counts.set(v, (counts.get(v) || 0) + 1);
    const sorted = [...counts.entries()].sort((a, b) => b[1] - a[1]);
    const top = sorted[0];
    $("st-insp-stat3-label").textContent = "Valeur fréquente";
    $("st-insp-stat3").textContent = top ? String(top[0]).slice(0, 18) : "—";
    $("st-insp-stat4-label").textContent = "Part du 1er";
    $("st-insp-stat4").textContent = top && nonEmpty.length ? `${fmtNum((top[1] / nonEmpty.length) * 100, 1)} %` : "—";
    $("st-insp-dist-title").textContent = "TOP CATÉGORIES";
    $("st-insp-dist-note").textContent = sorted.length > 9 ? `${sorted.length} modalités` : "";

    const slice = sorted.slice(0, 8);
    const peak = Math.max(1, ...slice.map((s) => s[1]));
    slice.forEach(([label, count], i) => {
      barsHost.append(el("div", {
        class: "st-dist-bar",
        title: `${label}: ${count}`,
        style: `height:${Math.max(6, Math.round((count / peak) * 100))}%;background:${DIST_PALETTE[(i + 2) % DIST_PALETTE.length]}`,
      }));
    });
    axisHost.append(
      el("span", { text: slice[0]?.[0]?.slice(0, 12) || "" }),
      el("span", { text: slice.at(-1)?.[0]?.slice(0, 12) || "" }),
    );
  }
}

/* ---------- 05 · Qualité & Préparation ---------- */
async function renderCompareVersionsCard(state) {
  const card = $("st-compare-card");
  const body = $("st-compare-body");
  if (!card || !body) return;
  const ds = getActiveDataset(state);
  if (!state?.api || !state?.ref || !ds?.parent_version_id) {
    card.hidden = true;
    return;
  }
  try {
    const res = await state.api.compareDatasetVersions(state.ref);
    if (!res?.comparable) {
      card.hidden = true;
      return;
    }
    $("st-compare-versions-badge").textContent = `${shortVersion(res.base.version_id)} → ${shortVersion(res.current.version_id)}`;
    body.replaceChildren();
    const rows = [...(res.summary || []), ...(res.numeric_impacts || [])];
    for (const row of rows) {
      const unit = row.unit ? ` ${row.unit}` : "";
      const deltaNum = Number(row.delta) || 0;
      const sign = deltaNum > 0 ? "+" : "";
      const pctText = row.pct != null ? ` (${sign}${fmtNum(row.pct, 2)} %)` : "";
      const isGood = (row.label === "Complétude" && deltaNum >= 0)
        || (["Cellules manquantes", "Lignes signalées"].includes(row.label) && deltaNum <= 0);
      const badgeCls = deltaNum === 0 ? "st-badge-neutral" : isGood ? "st-badge-lime" : "st-badge-solar";
      body.append(el("tr", {}, [
        el("td", { style: "font-weight:600", text: row.label }),
        el("td", { class: "st-diff-before", text: `${fmtNum(row.before, 2)}${unit}` }),
        el("td", { class: "st-diff-after", text: `${fmtNum(row.after, 2)}${unit}` }),
        el("td", {}, [
          el("span", {
            class: `st-badge ${badgeCls}`,
            text: deltaNum === 0 ? "Inchangé" : `${sign}${fmtNum(deltaNum, 2)}${unit}${pctText}`,
          }),
        ]),
      ]));
    }
    card.hidden = rows.length === 0;
  } catch {
    card.hidden = true;
  }
}

async function ensureInspectionAndRenderQuality(state) {
  if (!state?.api || !state?.ref) return;
  if (!state.inspection) {
    try {
      state.inspection = await state.api.getProfile(state.ref);
    } catch { return; }
  }
  if (!state.explorer || state.explorer.refKey !== shortRef(state.ref)) {
    await ws()?.loadDatasetExplorer();
  }
  renderQualityCards(state);
  void renderCompareVersionsCard(state);
}

function renderQualityCards(state) {
  const host = $("st-quality-cards");
  if (!host) return;
  host.replaceChildren();

  const insp = state?.inspection;
  if (!insp) {
    host.append(el("div", { class: "st-card", text: "Sélectionnez un dataset pour afficher son diagnostic qualité." }));
    return;
  }
  const comp = computeCompleteness(insp);
  $("st-quality-completeness-badge").textContent = `${fmtNum(comp.pct, 1)} % renseignées`;

  const rows = state.explorer?.rows || [];
  const headers = state.explorer?.headers || [];
  // Scan exact duplicates & whitespace trimming locally
  const seen = new Set();
  const duplicateDiffs = [];
  const trimDiffs = [];
  rows.forEach((row, idx) => {
    const key = JSON.stringify(headers.map((h) => row[h] ?? ""));
    if (seen.has(key)) {
      if (duplicateDiffs.length < 6) duplicateDiffs.push({ row: idx + 2, before: `${headers[0]}: ${String(row[headers[0]] ?? "").slice(0, 24)}`, after: "ligne retirée" });
    } else seen.add(key);
    for (const h of headers) {
      const val = String(row[h] ?? "");
      if (val && val !== val.trim() && trimDiffs.length < 6) {
        trimDiffs.push({ row: idx + 2, before: `« ${val} »`, after: `« ${val.trim()} »` });
      }
    }
  });
  const totalDuplicates = rows.length - seen.size;

  const cards = [];
  if (trimDiffs.length > 0) {
    cards.push({
      id: "trim_text", badge: "Espaces parasites", badgeClass: "st-badge-solar",
      col: "colonnes texte", count: `${trimDiffs.length}+ cellule(s)`, countClass: "solar",
      desc: "Certaines valeurs texte contiennent des espaces inutiles en début ou fin de chaîne pouvant fragmenter les regroupements.",
      actionLabel: "Action : Retirer les espaces autour du texte", kind: "trim_text",
      diffs: trimDiffs, title: "Retirer les espaces parasites",
    });
  }
  if (totalDuplicates > 0) {
    cards.push({
      id: "remove_exact_duplicates", badge: "Doublons exacts", badgeClass: "st-badge-coral",
      col: "dataset complet", count: `${totalDuplicates} ligne(s)`, countClass: "coral",
      desc: "Des lignes strictement identiques apparaissent plusieurs fois et peuvent gonfler les totaux ou moyennes.",
      actionLabel: "Action : Retirer les doublons exacts", kind: "remove_exact_duplicates",
      diffs: duplicateDiffs, title: "Supprimer les doublons exacts",
    });
  }
  for (const [i, issue] of (insp.quality_issues || []).entries()) {
    cards.push({
      id: `issue-${i}`, badge: issue.severity === "warning" ? "À vérifier" : "Information",
      badgeClass: issue.severity === "warning" ? "st-badge-coral" : "st-badge-solar",
      col: issue.column || "dataset", count: issue.count ? `${issue.count} ligne(s)` : "Signal",
      countClass: issue.severity === "warning" ? "coral" : "solar",
      desc: issue.message || "Anomalie détectée par le profilage.",
      actionLabel: "Inspecter dans l’explorateur", kind: null,
      inspectCol: issue.column || "",
      diffs: [], title: issue.column ? `Signal sur ${issue.column}` : "Signal de qualité",
    });
  }

  if (!cards.length) {
    host.append(el("div", { class: "st-card" }, [
      el("strong", { style: "color:var(--lime);display:block;margin-bottom:4px", text: "✓ Aucune anomalie majeure détectée" }),
      el("span", { style: "color:var(--muted);font-size:13px", text: "Vous pouvez tout de même utiliser les actions de nettoyage à droite ou vérifier la carte sémantique." }),
    ]));
    return;
  }

  const pickCard = (card) => {
    selectedQualityAction = card;
    host.querySelectorAll(".st-issue-card").forEach((n) => n.classList.toggle("active", n.dataset.cid === card.id));
    $("st-diff-title").textContent = card.title;
    const diffBody = $("st-diff-body");
    diffBody.replaceChildren();
    if (card.diffs.length) {
      for (const d of card.diffs) {
        diffBody.append(el("tr", {}, [
          el("td", { class: "dc-mono", text: `#${d.row}` }),
          el("td", { class: "st-diff-before", text: d.before }),
          el("td", { class: "st-diff-after", text: d.after }),
        ]));
      }
    } else {
      diffBody.append(el("tr", {}, [
        el("td", { colspan: "3", style: "color:var(--muted)", text: "Ce signal nécessite une revue manuelle ou une question à l’agent." }),
      ]));
    }
    const applyBtn = $("st-diff-apply-btn");
    applyBtn.disabled = !card.kind;
    applyBtn.textContent = card.kind ? "✓ Appliquer sur une nouvelle version" : "Ouvrir dans l’explorateur";
    if (!card.kind && card.inspectCol) {
      applyBtn.disabled = false;
      applyBtn.onclick = () => { selectedExplorerCol = card.inspectCol; setNav("explorer"); };
    } else {
      applyBtn.onclick = () => { if (card.kind) void ws()?.prepareDataset(card.kind); };
    }
  };

  for (const card of cards) {
    const node = el("article", {
      class: `st-issue-card${selectedQualityAction?.id === card.id ? " active" : ""}`,
      "data-cid": card.id,
      onclick: () => pickCard(card),
    }, [
      el("div", { class: "st-issue-card-top" }, [
        el("div", { style: "display:flex;align-items:center;gap:10px;flex-wrap:wrap" }, [
          el("span", { class: `st-badge ${card.badgeClass}`, text: card.badge }),
          el("span", { class: "st-issue-card-col", text: card.col }),
        ]),
        el("span", { class: `st-issue-card-count ${card.countClass}`, text: card.count }),
      ]),
      el("p", { text: card.desc }),
      el("div", { class: "st-issue-card-foot" }, [
        el("span", { text: card.actionLabel }),
        el("button", { type: "button", class: "st-btn st-btn-secondary st-btn-sm", text: card.kind ? "Prévisualiser" : "Examiner" }),
      ]),
    ]);
    host.append(node);
  }
  pickCard(cards.find((c) => c.id === selectedQualityAction?.id) || cards[0]);
}

/* ---------- 06 · Carte sémantique (persistée en SQLite) ---------- */
async function ensureInspectionAndRenderSemantic(state) {
  if (!state?.api || !state?.ref) return;
  if (!state.inspection) {
    try { state.inspection = await state.api.getProfile(state.ref); } catch { return; }
  }
  try {
    const overrides = await state.api.getSemanticOverrides(state.ref);
    semanticOverridesCache[shortRef(state.ref)] = overrides || {};
  } catch { /* fallback to current inspection */ }
  renderSemanticTable(state);
}

function getSemanticOverrides(ref) {
  return semanticOverridesCache[shortRef(ref)] || {};
}

async function persistSemanticOverride(state, colName, { role, unit = "", description = "", confirmed = true }) {
  if (!state?.api || !state?.ref) return;
  const saved = await state.api.saveSemanticOverride(state.ref, {
    column_name: colName,
    role: role || null,
    unit,
    description,
    confirmed,
  });
  const key = shortRef(state.ref);
  semanticOverridesCache[key] = { ...(semanticOverridesCache[key] || {}), [colName]: saved };
  if (state.inspection) {
    state.inspection.semantic_map = state.inspection.semantic_map || {};
    const entry = { ...(state.inspection.semantic_map[colName] || {}) };
    if (saved.role) entry.role = saved.role;
    if (saved.unit) entry.unit = saved.unit;
    if (saved.description) entry.description = saved.description;
    entry.confirmed = Boolean(saved.confirmed);
    if (entry.confirmed) {
      entry.confidence = 1.0;
      entry.reason = saved.description || entry.reason || "Validé par l’utilisateur.";
    }
    state.inspection.semantic_map[colName] = entry;
  }
}

function renderSemanticTable(state) {
  const tbody = $("quality-table-body");
  if (!tbody) return;
  tbody.replaceChildren();
  const insp = state?.inspection;
  const schema = Array.isArray(insp?.schema) ? insp.schema : [];
  const overrides = state?.ref ? getSemanticOverrides(state.ref) : {};
  const readOnly = getActiveProject(state)?.role === "viewer";
  let confirmed = 0, hypotheses = 0;

  $("st-semantic-eyebrow").textContent = `CARTE SÉMANTIQUE · ${schema.length} COLONNE${schema.length > 1 ? "S" : ""}`;

  for (const column of schema) {
    const profile = insp?.profile?.[column.name] || {};
    const sem = insp?.semantic_map?.[column.name] || {};
    const ov = overrides[column.name] || {};
    const role = ov.role || sem.role || "non déterminé";
    const unit = ov.unit || sem.unit || "";
    const description = ov.description || sem.description || "";
    const conf = (ov.confirmed || sem.confirmed)
      ? 100
      : (Number.isFinite(Number(sem.confidence)) ? Math.round(Number(sem.confidence) * 100) : 50);
    const isConfirmed = Boolean(ov.confirmed || sem.confirmed) || conf >= 85;
    if (isConfirmed) confirmed++; else hypotheses++;

    const editAction = async () => {
      const nextRole = window.prompt(`Rôle métier pour « ${column.name} » (measure, category, time, identifier, text) :`, role);
      if (nextRole === null) return;
      const nextUnit = window.prompt(`Unité / devise pour « ${column.name} » (ex. FCFA, €, km, titres — laisser vide si aucune) :`, unit);
      if (nextUnit === null) return;
      const nextDesc = window.prompt(`Description métier pour l’agent (facultatif) :`, description);
      if (nextDesc === null) return;
      try {
        await persistSemanticOverride(state, column.name, {
          role: nextRole.trim() || role,
          unit: nextUnit.trim(),
          description: nextDesc.trim(),
          confirmed: true,
        });
        renderSemanticTable(state);
      } catch (failure) {
        ws()?.error(failure.message || "Impossible d’enregistrer la colonne.");
      }
    };

    const roleNode = el("td", { style: "font-weight:500" }, [
      el("span", { text: role }),
      unit ? el("span", { class: "st-badge st-badge-cyan", style: "margin-left:6px", text: unit }) : null,
    ]);

    const actions = el("div", { style: "display:inline-flex;gap:6px;align-items:center;justify-content:flex-end" }, [
      isConfirmed
        ? el("button", { type: "button", class: "st-btn st-btn-ghost st-btn-sm", text: "Modifier", disabled: readOnly, onclick: editAction })
        : el("button", {
            type: "button", class: "st-btn st-btn-primary st-btn-sm", text: "Confirmer", disabled: readOnly,
            onclick: async () => {
              try {
                await persistSemanticOverride(state, column.name, { role, unit, description, confirmed: true });
                renderSemanticTable(state);
              } catch (failure) {
                ws()?.error(failure.message || "Impossible de confirmer la colonne.");
              }
            },
          }),
      !isConfirmed
        ? el("button", { type: "button", class: "st-btn st-btn-secondary st-btn-sm", text: "Éditer", disabled: readOnly, onclick: editAction })
        : null,
    ]);

    const tr = el("tr", { class: isConfirmed ? "" : "is-hypothesis" }, [
      el("td", { class: "st-semantic-col", text: column.name }),
      el("td", { class: "dc-mono", style: "color:var(--muted)", text: column.physical_type || "string" }),
      roleNode,
      el("td", {}, [
        el("span", {
          class: `st-badge ${isConfirmed ? "st-badge-lime" : "st-badge-solar"}`,
          text: `${isConfirmed ? "Confirmé" : "Hypothèse"} · ${conf} %`,
        }),
      ]),
      el("td", {
        style: "color:var(--muted);max-width:320px;white-space:normal",
        text: `${description || sem.reason || "Déduit du profil"} (${fmtNum(profile.distinct_count ?? profile.distinct ?? 0, 0)} distinctes · ${fmtNum(profile.missing ?? 0, 0)} manquantes)`,
      }),
      el("td", { style: "text-align:right" }, [actions]),
    ]);
    tbody.append(tr);
  }
  $("st-semantic-confirmed-pill").textContent = `${confirmed} confirmée(s)`;
  $("st-semantic-hyp-pill").textContent = `${hypotheses} hypothèse(s)`;
}

let lastAgentRefKey = "";

function renderThreadControls(state) {
  const select = $("st-thread-select");
  const delBtn = $("st-thread-del-btn");
  const newBtn = $("st-thread-new-btn");
  if (!select) return;
  const threads = Array.isArray(state?.threads) ? state.threads : [];
  const activeId = state?.threadId || "";
  select.replaceChildren();
  if (!threads.length) {
    select.add(new Option(state?.ref ? "Nouvelle conversation" : "Aucun dataset", ""));
    select.disabled = true;
  } else {
    select.disabled = false;
    for (const thread of threads) {
      const label = `${thread.title || "Conversation"}${thread.message_count ? ` (${thread.message_count})` : ""}`;
      select.add(new Option(label, thread.thread_id));
    }
    if (activeId) select.value = activeId;
  }
  if (delBtn) delBtn.hidden = !activeId || !threads.length;
  if (newBtn) newBtn.disabled = !state?.ref;
}

/* ---------- 07 · Agent Studio (Full-width text chat → Side-by-side interactive visual) ---------- */
function renderAgentView(state, { autoScrollProof = false } = {}) {
  const ds = getActiveDataset(state);
  const refKey = shortRef(state?.ref);
  if (refKey !== lastAgentRefKey) {
    lastAgentRefKey = refKey;
    agentProofDismissed = false;
    agentProofForceShown = false;
    agentProofSelectedIdx = 0;
    agentProofExpanded = false;
    agentProofTypeOverride = "auto";
    if ($("st-proof-type-select")) $("st-proof-type-select").value = "auto";
  }
  renderThreadControls(state);
  const comp = state?.inspection ? computeCompleteness(state.inspection) : null;
  $("st-agent-version-badge").textContent = ds ? shortVersion(ds.version_id) : "—";
  $("st-agent-subtitle").textContent = ds
    ? (comp ? `Prêt · ${fmtNum(comp.rows, 0)} lignes indexées` : `Prêt · ${ds.name}`)
    : "Importez ou choisissez un dataset";

  const layout = $("st-agent-layout");
  const proofPanel = $("st-agent-proof-panel");
  const showProofBtn = $("st-agent-show-proof-btn");
  const canvas = $("st-proof-canvas");
  const tabsHost = $("st-proof-chart-tabs");
  const titleEl = $("st-proof-title");
  const methodEl = $("st-proof-method");
  const limitsEl = $("st-proof-limits");
  const expandBtn = $("st-proof-expand-btn");

  const ops = (state?.response?.operations || []).filter((o) => o.status === "succeeded");
  const agentOps = ops.filter((o) => !o.local_dashboard);
  const agentCharts = ws()?.usableChartsFrom(agentOps) || [];
  const allCharts = ws()?.usableChartsFrom(ops) || [];
  const activeCharts = agentCharts.length ? agentCharts : allCharts;
  const shouldAutoShow = agentCharts.length > 0 && !agentProofDismissed;
  const showProof = Boolean(shouldAutoShow || (agentProofForceShown && allCharts.length > 0));

  if (layout) {
    layout.classList.toggle("has-visual", showProof);
    layout.classList.toggle("visual-expanded", showProof && agentProofExpanded);
  }
  if (expandBtn) expandBtn.textContent = agentProofExpanded ? "Réduire" : "Agrandir";
  if (showProofBtn) {
    showProofBtn.hidden = !(allCharts.length > 0 && !showProof);
    showProofBtn.textContent = allCharts.length > 1 ? `Voir les figures (${allCharts.length})` : "Voir la figure";
  }
  // Hide starter suggestion chips once conversation has started or visual panel is open
  const starters = $("starter-questions");
  if (starters) {
    const hasMessages = (state?.history?.length || 0) > 0 || Boolean(state?.pending);
    starters.hidden = !state?.api || hasMessages || showProof;
  }
  if (proofPanel) proofPanel.hidden = !showProof;

  if (showProof && canvas && activeCharts.length) {
    const safeIdx = Math.min(agentProofSelectedIdx, activeCharts.length - 1);
    const chosen = activeCharts[Math.max(0, safeIdx)];
    if (tabsHost) {
      tabsHost.replaceChildren();
      tabsHost.hidden = activeCharts.length < 2;
      if (activeCharts.length > 1) {
        activeCharts.forEach((item, idx) => {
          tabsHost.append(el("button", {
            type: "button",
            class: `st-btn st-btn-sm ${idx === safeIdx ? "st-btn-primary" : "st-btn-secondary"}`,
            text: item.spec.title ? item.spec.title.slice(0, 24) : `Figure ${idx + 1}`,
            onclick: () => {
              agentProofSelectedIdx = idx;
              agentProofTypeOverride = "auto";
              if ($("st-proof-type-select")) $("st-proof-type-select").value = "auto";
              renderAgentView(state);
            },
          }));
        });
      }
    }
    const specToDraw = agentProofTypeOverride !== "auto"
      ? { ...chosen.spec, chart_type: agentProofTypeOverride, forceType: true }
      : { ...chosen.spec, forceType: false };
    canvas.replaceChildren();
    try {
      lastRenderedProofSvg = ws()?.renderChart(canvas, specToDraw) || null;
      lastRenderedProofTitle = (specToDraw.title || "diagramme").replace(/[^a-zA-Z0-9_-]+/g, "-").slice(0, 48);
      titleEl.textContent = specToDraw.title || "Résultat visuel";
      $("st-proof-eyebrow").textContent = `VISUALISATION INTERACTIVE · ${String(chosen.operation.language || "PYTHON").toUpperCase()}`;
    } catch (err) {
      lastRenderedProofSvg = null;
      canvas.textContent = err?.message || "Type de graphique incompatible avec ces valeurs.";
    }
    const lastOp = chosen.operation;
    methodEl.textContent = `Calcul ${String(lastOp.language || "python").toUpperCase()} exécuté localement en ${lastOp.duration_ms ?? "—"} ms.` +
      (lastOp.filters?.length ? ` Filtres actifs : ${lastOp.filters.length}.` : " Aucun filtre actif.");
    const warns = [...(state.response?.warnings || []), ...(lastOp.warnings || [])];
    limitsEl.textContent = warns.length ? warns.slice(0, 2).join(" ") : (comp?.missing ? `${fmtNum(comp.missing, 0)} valeur(s) manquante(s) dans la version active.` : "Aucune exclusion ni avertissement signalé.");
    if (autoScrollProof && window.innerWidth <= 1080) {
      proofPanel?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  }

  // Compact collapsible executed code bar inside visualization panel
  const codePanel = $("st-agent-code-panel");
  const chosenOp = (showProof && activeCharts.length)
    ? activeCharts[Math.min(agentProofSelectedIdx, activeCharts.length - 1)]?.operation
    : null;
  const lastCodeOp = (chosenOp?.code ? chosenOp : null)
    || [...agentOps].reverse().find((o) => o.code)
    || [...ops].reverse().find((o) => o.code);
  if (codePanel) {
    if (lastCodeOp?.code) {
      codePanel.hidden = false;
      $("st-agent-code-label").textContent = `Voir le code exécuté (${String(lastCodeOp.language || "python").toUpperCase()})`;
      $("st-agent-code-meta").textContent = lastCodeOp.duration_ms != null ? `${lastCodeOp.duration_ms} ms` : "vérifié";
      $("st-agent-code-pre").textContent = lastCodeOp.code;
      $("st-agent-code-trace").textContent = lastCodeOp.results?.lignes != null
        ? `${fmtNum(lastCodeOp.results.lignes, 0)} ligne(s) traitée(s) · empreinte ${(lastCodeOp.code_sha256 || "—").slice(0, 12)}`
        : `Empreinte SHA-256 : ${(lastCodeOp.code_sha256 || "—").slice(0, 12)}`;
    } else {
      codePanel.hidden = true;
      codePanel.open = false;
    }
  }
}

/* ---------- 08 · Détail d'un résultat ---------- */
function renderDetailView(state) {
  const ds = getActiveDataset(state);
  $("st-detail-file-badge").textContent = ds ? `${ds.name} · ${shortVersion(ds.version_id)}` : "Aucun dataset";
  const answer = state?.response?.answer || "";
  const firstSentence = answer.replace(/[*#`]/g, "").split(/(?<=[.!?])\s+/)[0] || "Lancez une analyse pour inspecter le détail complet.";
  $("st-detail-headline").textContent = firstSentence.slice(0, 180);

  const ops = (state?.response?.operations || []).filter((o) => o.status === "succeeded");
  const kpisHost = $("st-detail-kpis");
  kpisHost.replaceChildren();
  const kpis = ops.flatMap((o) => o.kpis || []).filter((k) => k?.label && Number.isFinite(Number(k.value))).slice(0, 3);
  const colors = ["cyan", "lime", "coral"];
  if (kpis.length) {
    kpis.forEach((k, i) => {
      kpisHost.append(el("div", { class: `st-detail-kpi ${colors[i % 3]}` }, [
        el("span", { text: k.label }),
        el("strong", { text: `${fmtNum(k.value, 2)}${k.unit ? ` ${k.unit}` : ""}` }),
        el("small", { text: k.detail || "Calcul vérifié" }),
      ]));
    });
  } else {
    const comp = computeCompleteness(state?.inspection);
    kpisHost.append(
      el("div", { class: "st-detail-kpi cyan" }, [el("span", { text: "Lignes" }), el("strong", { text: fmtNum(comp.rows, 0) }), el("small", { text: "Observations indexées" })]),
      el("div", { class: "st-detail-kpi lime" }, [el("span", { text: "Complétude" }), el("strong", { text: `${fmtNum(comp.pct, 1)} %` }), el("small", { text: "Cellules renseignées" })]),
      el("div", { class: "st-detail-kpi coral" }, [el("span", { text: "Manquantes" }), el("strong", { text: fmtNum(comp.missing, 0) }), el("small", { text: "Cellules vides" })]),
    );
  }

  const chartHost = $("st-detail-chart-host");
  const chart = (ws()?.usableChartsFrom(ops) || [])[0];
  chartHost.replaceChildren();
  if (chart) {
    $("st-detail-chart-title").textContent = chart.spec.title || "Visualisation";
    $("st-detail-chart-sub").textContent = `${chart.spec.x_label || "Dimension"} · ${chart.spec.y_label || "Mesure"}`;
    try { ws()?.renderChart(chartHost, chart.spec); } catch { chartHost.textContent = "Graphique indisponible."; }
  } else {
    chartHost.textContent = "Aucun graphique disponible pour cette analyse.";
  }

  const lastCodeOp = [...ops].reverse().find((o) => o.code);
  $("st-detail-code").textContent = lastCodeOp?.code || "Aucun code exécuté pour cette vue.";
  $("st-detail-method").textContent = lastCodeOp
    ? `Exécution ${String(lastCodeOp.language || "python").toUpperCase()} sur ${ds?.name || "le dataset actif"} (${shortVersion(ds?.version_id)}) en ${lastCodeOp.duration_ms ?? "—"} ms. Empreinte SHA-256 : ${(lastCodeOp.code_sha256 || "—").slice(0, 16)}.`
    : "Les exécutions Python/SQL locales enregistrent automatiquement leur méthode et leur empreinte.";
  const warnings = [...(state?.response?.warnings || []), ...((state?.inspection?.quality_issues || []).map((q) => q.message))];
  $("st-detail-limits").textContent = warnings.length
    ? warnings.slice(0, 3).join(" · ")
    : "Les comparaisons sont descriptives et ne prouvent pas une causalité.";
}

/* ---------- 10 · Historique & versions ---------- */
function renderHistoryView(state) {
  const list = $("st-timeline-list");
  if (!list) return;
  list.replaceChildren();
  const events = [];

  for (const ds of state?.datasets || []) {
    events.push({
      id: `ds-${ds.version_id}`,
      type: "version",
      badge: ds.version_kind === "prepared" ? `Préparée ${shortVersion(ds.version_id)}` : `Source ${shortVersion(ds.version_id)}`,
      badgeClass: ds.version_kind === "prepared" ? "st-badge-primary" : "st-badge-lime",
      title: `${ds.version_kind === "prepared" ? "Préparation" : "Import"} ${ds.name}`,
      desc: `Empreinte SHA-256 ${(ds.sha256 || "").slice(0, 12)}…${ds.operations?.length ? ` · ${ds.operations.length} opération(s)` : ""}`,
      date: fmtDate(ds.created_at),
      meta: [
        ["Type", ds.version_kind === "prepared" ? "Version préparée" : "Source originale"],
        ["Dataset", ds.name],
        ["Version", shortVersion(ds.version_id)],
        ["Parent", ds.parent_version_id ? shortVersion(ds.parent_version_id) : "—"],
        ["SHA-256", (ds.sha256 || "—").slice(0, 20) + "…"],
        ["Format", ds.source_format || "—"],
      ],
      actionLabel: "Ouvrir cette version",
      dataset: ds,
      onAction: () => {
        const sel = $("dataset-select");
        if (sel) {
          sel.value = `${ds.dataset_id}:${ds.version_id}`;
          sel.dispatchEvent(new Event("change"));
          setNav("workspace");
        }
      },
    });
  }

  for (const op of (state?.response?.operations || []).filter((o) => !o.local_dashboard)) {
    events.push({
      id: `op-${op.operation_id}`,
      type: "operation",
      badge: op.status === "succeeded" ? "Analyse agent" : "À vérifier",
      badgeClass: op.status === "succeeded" ? "st-badge-primary" : "st-badge-coral",
      title: `Exécution ${String(op.language || "python").toUpperCase()}`,
      desc: op.error?.message || `Terminée en ${op.duration_ms ?? "—"} ms`,
      date: op.duration_ms != null ? `${op.duration_ms} ms` : "Session",
      meta: [
        ["Opération", (op.operation_id || "—").slice(0, 16)],
        ["Langage", String(op.language || "python").toUpperCase()],
        ["Statut", op.status || "—"],
        ["Filtres", String(op.filters?.length || 0)],
        ["Code SHA-256", (op.code_sha256 || "—").slice(0, 20) + "…"],
      ],
      actionLabel: "Ouvrir le résultat complet",
      onAction: () => setNav("detail"),
    });
  }

  $("st-history-count-badge").textContent = `${events.length} événement${events.length > 1 ? "s" : ""}`;
  if (!events.length) {
    list.append(el("div", { class: "st-card", style: "color:var(--muted)", text: "Aucun historique enregistré pour ce projet." }));
    return;
  }

  const pick = (ev) => {
    selectedTimelineId = ev.id;
    list.querySelectorAll(".st-timeline-item").forEach((n) => n.classList.toggle("active", n.dataset.eid === ev.id));
    $("st-hist-det-eyebrow").textContent = ev.type === "operation" ? "PROVENANCE · EXÉCUTION" : "PROVENANCE · VERSION";
    $("st-hist-det-title").textContent = ev.title;
    const kv = $("st-hist-det-kv");
    kv.replaceChildren();
    for (const [k, v] of ev.meta) {
      kv.append(el("div", { class: "st-kv-row" }, [el("span", { text: k }), el("code", { text: v })]));
    }
    const btn = $("st-hist-det-action");
    btn.disabled = false;
    btn.textContent = ev.actionLabel;
    btn.onclick = ev.onAction;

    const manage = $("st-hist-det-manage");
    const renameBtn = $("st-hist-rename-btn");
    const deleteBtn = $("st-hist-delete-btn");
    if (manage) manage.hidden = ev.type !== "version" || !ev.dataset;
    if (ev.type === "version" && ev.dataset) {
      const ds = ev.dataset;
      const project = getActiveProject(state);
      const readOnly = project?.role === "viewer";
      if (renameBtn) {
        renameBtn.disabled = readOnly;
        renameBtn.onclick = async () => {
          const nextName = window.prompt("Nouveau nom du dataset :", ds.name);
          if (!nextName || !nextName.trim() || nextName.trim() === ds.name) return;
          try {
            await state.api.renameDataset(ds.ref, nextName.trim());
            await ws()?.refreshDatasets(`${ds.dataset_id}:${ds.version_id}`);
            renderHistoryView(ws()?.getState());
          } catch (failure) {
            ws()?.error(failure.message || "Impossible de renommer ce dataset.");
          }
        };
      }
      if (deleteBtn) {
        deleteBtn.disabled = readOnly;
        deleteBtn.onclick = async () => {
          if (!window.confirm(`Supprimer définitivement « ${ds.name} » (${shortVersion(ds.version_id)}) et ses conversations associées ?`)) return;
          try {
            await state.api.deleteDatasetVersion(ds.ref);
            if (state.ref?.dataset_id === ds.dataset_id && state.ref?.version_id === ds.version_id) {
              ws()?.resetSourceView();
            }
            await ws()?.refreshDatasets();
            renderHistoryView(ws()?.getState());
          } catch (failure) {
            ws()?.error(failure.message || "Impossible de supprimer cette version.");
          }
        };
      }
    }
  };

  for (const ev of events) {
    const item = el("button", {
      type: "button",
      class: `st-timeline-item${selectedTimelineId === ev.id ? " active" : ""}`,
      "data-eid": ev.id,
      onclick: () => pick(ev),
    }, [
      el("div", { class: "st-timeline-item-top" }, [
        el("span", { class: `st-badge ${ev.badgeClass}`, text: ev.badge }),
        el("span", { class: "st-timeline-date", text: ev.date }),
      ]),
      el("h3", { text: ev.title }),
      el("p", { text: ev.desc }),
    ]);
    list.append(item);
  }
  pick(events.find((e) => e.id === selectedTimelineId) || events[0]);
}

/* ---------- 11 · Paramètres ---------- */
async function renderSettingsView(state) {
  const project = getActiveProject(state);
  $("st-settings-name").value = project?.name || "";
  $("st-settings-role").textContent = project?.role || "—";
  $("st-settings-feedback").textContent = "";
  const goalKey = project ? `dc-project-goal:${project.project_id}` : "";
  try { $("st-settings-goal").value = goalKey ? (localStorage.getItem(goalKey) || "") : ""; } catch { /* facultatif */ }
  $("st-settings-save").disabled = !project || project.role === "viewer";
  $("st-settings-delete").disabled = !project || project.role !== "owner";

  const providersBox = $("st-settings-providers");
  providersBox.replaceChildren();
  if (state?.api && !cachedConfigStatus) {
    try { cachedConfigStatus = await state.api.getConfigStatus(); } catch { cachedConfigStatus = null; }
  }
  if (cachedConfigStatus) {
    providersBox.append(
      el("div", { class: `st-provider-row${cachedConfigStatus.provider_configured ? "" : " offline"}` }, [
        el("div", {}, [
          el("strong", { text: `Fournisseur Principal (${cachedConfigStatus.provider.toUpperCase()})` }),
          el("small", { text: cachedConfigStatus.model ? `Modèle : ${cachedConfigStatus.model} · clé masquée côté serveur` : "Clé non configurée" }),
        ]),
        el("span", {
          class: `st-badge ${cachedConfigStatus.provider_configured ? "st-badge-lime" : "st-badge-coral"}`,
          text: cachedConfigStatus.provider_configured ? "Disponible" : "Indisponible",
        }),
      ]),
      el("div", { class: `st-provider-row${cachedConfigStatus.fallback_configured ? "" : " offline"}` }, [
        el("div", {}, [
          el("strong", { text: "Fournisseur Secondaire (Secours)" }),
          el("small", { text: cachedConfigStatus.fallback_model ? `Modèle : ${cachedConfigStatus.fallback_model}` : "Aucun modèle de secours défini" }),
        ]),
        el("span", {
          class: `st-badge ${cachedConfigStatus.fallback_configured ? "st-badge-lime" : "st-badge-neutral"}`,
          text: cachedConfigStatus.fallback_configured ? "Configuré" : "Non défini",
        }),
      ]),
    );
  } else {
    providersBox.append(el("span", { style: "color:var(--muted);font-size:13px", text: "État des fournisseurs indisponible." }));
  }
}

/* ---------- Pipeline Highlight ---------- */
document.addEventListener("dc:processing-step", ({ detail: { step } }) => {
  const order = ["upload", "inspect", "runtime", "agent"];
  const target = order.indexOf(step);
  document.querySelectorAll("#st-pipeline-strip [data-pipe]").forEach((node) => {
    const map = { inspect: 1, plan: 1, runtime: 2, agent: 3, result: 4 };
    const idx = map[node.dataset.pipe] ?? 0;
    node.classList.toggle("done", idx < target);
    node.classList.toggle("active", idx === target);
  });
});

/* ---------- Wire Global Events ---------- */
document.addEventListener("dc:state", ({ detail: { state } }) => {
  updateSidebarStatus(state);
  if (activeNav === "projets") void renderProjectsView(state);
  else if (activeNav === "workspace") renderWorkspaceView(state);
  else if (activeNav === "agent") renderAgentView(state);
  else if (activeNav === "detail") renderDetailView(state);
  else if (activeNav === "history") renderHistoryView(state);
  else if (activeNav === "semantic") renderSemanticTable(state);
});

document.addEventListener("dc:session-ready", ({ detail: { restored } }) => {
  const state = ws()?.getState();
  updateSidebarStatus(state);
  let lastNav = "";
  try { lastNav = localStorage.getItem("dc-active-nav") || ""; } catch { /* facultatif */ }
  if (lastNav && VIEWS.includes(lastNav)) setNav(lastNav);
  else if (restored) setNav("workspace");
  else setNav("projets");
});

document.addEventListener("dc:show-view", ({ detail: { view } }) => {
  if (view === "processing") {
    for (const s of document.querySelectorAll("[data-stitch-view]")) s.hidden = true;
    $("processing").hidden = false;
  } else if (view === "dashboard") {
    if (!["workspace", "explorer", "quality", "semantic", "detail", "report", "history", "settings"].includes(activeNav)) {
      setNav("workspace");
    } else {
      setNav(activeNav);
    }
  } else if (view === "chat") {
    if (activeNav === "projets" || activeNav === "import" || activeNav === "settings" || activeNav === "history") {
      setNav(activeNav);
    } else {
      setNav("agent");
    }
  }
});

document.addEventListener("dc:navigate", ({ detail: { nav } }) => setNav(nav));
document.addEventListener("dc:explorer-loaded", () => enhanceExplorerTable());
document.addEventListener("dc:file", ({ detail: { file } }) => { void updateImportPreview(file); });
document.addEventListener("dc:dashboard", () => {
  const state = ws()?.getState();
  if (activeNav === "workspace") renderWorkspaceView(state);
  if (activeNav === "agent") renderAgentView(state);
  if (activeNav === "detail") renderDetailView(state);
  if (activeNav === "quality") {
    renderQualityCards(state);
    void renderCompareVersionsCard(state);
  }
  if (activeNav === "semantic") renderSemanticTable(state);
  if (activeNav === "history") renderHistoryView(state);
});

/* ---------- Click bindings ---------- */
document.querySelectorAll(".st-nav-item[data-nav]").forEach((btn) => {
  btn.addEventListener("click", () => setNav(btn.dataset.nav));
});
document.querySelectorAll("[data-go-nav]").forEach((btn) => {
  btn.addEventListener("click", () => setNav(btn.dataset.goNav));
});
$("st-brand-link")?.addEventListener("click", (e) => { e.preventDefault(); setNav("projets"); });
$("st-topbar-ask")?.addEventListener("click", () => setNav("agent"));
$("st-avatar-btn")?.addEventListener("click", () => setNav("settings"));
$("st-mobile-menu")?.addEventListener("click", () => {
  $("st-sidebar")?.classList.toggle("open");
  $("st-sidebar-backdrop")?.classList.toggle("open");
});
$("st-sidebar-backdrop")?.addEventListener("click", closeMobileSidebar);

$("st-btn-new-project")?.addEventListener("click", () => $("project-dialog")?.showModal());
$("st-btn-go-import")?.addEventListener("click", () => setNav("import"));
$("st-btn-first-import")?.addEventListener("click", () => setNav("import"));
$("st-resume-btn")?.addEventListener("click", () => {
  const state = ws()?.getState();
  setNav(state?.response ? "workspace" : "agent");
});

$("st-import-open-existing")?.addEventListener("click", () => {
  const existing = pendingDuplicateDataset;
  if (!existing) return;
  pendingDuplicateDataset = null;
  if ($("st-import-duplicate-banner")) $("st-import-duplicate-banner").hidden = true;
  $("remove-file")?.click();
  const sel = $("dataset-select");
  if (sel) {
    sel.value = `${existing.dataset_id}:${existing.version_id}`;
    sel.dispatchEvent(new Event("change"));
  }
  setNav("workspace");
});
$("st-import-dismiss-dup")?.addEventListener("click", () => {
  pendingDuplicateDataset = null;
  if ($("st-import-duplicate-banner")) $("st-import-duplicate-banner").hidden = true;
});

$("st-choose-file-btn")?.addEventListener("click", () => ws()?.pickFile());
$("st-import-launch-btn")?.addEventListener("click", () => {
  const state = ws()?.getState();
  if (!state?.file) { ws()?.error("Sélectionnez un fichier avant de lancer l’analyse."); return; }
  const goal = $("st-import-goal")?.value?.trim() || "";
  if ($("st-import-goal")) $("st-import-goal").value = "";
  void ws()?.runAnalysis(goal, state.file);
});

// Dropzone drag/drop styling
const dz = $("st-dropzone");
if (dz) {
  dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("dragging"); });
  dz.addEventListener("dragleave", () => dz.classList.remove("dragging"));
  dz.addEventListener("drop", (e) => {
    e.preventDefault(); dz.classList.remove("dragging");
    const file = e.dataTransfer?.files?.[0];
    if (file) void ws()?.setFile(file);
  });
}

// Column Inspector buttons
$("st-insp-ask-btn")?.addEventListener("click", () => {
  if (!selectedExplorerCol) return;
  setNav("agent");
  const input = $("home-input");
  if (input) {
    input.value = `Analyse en détail la colonne « ${selectedExplorerCol} » : distribution, valeurs atypiques et limites.`;
    input.focus();
  }
});
$("st-insp-nulls-btn")?.addEventListener("click", () => {
  if (!selectedExplorerCol) return;
  filterExplorerNulls = !filterExplorerNulls;
  if (!filterExplorerNulls) ws()?.renderDatasetExplorer();
  enhanceExplorerTable();
});
$("st-explorer-dl-csv")?.addEventListener("click", () => $("quality-download-current")?.click());

// Re-enhance Explorer after search/pagination
for (const id of ["dataset-explorer-search", "dataset-explorer-page-size"]) {
  $(id)?.addEventListener("input", () => { filterExplorerNulls = false; enhanceExplorerTable(); });
  $(id)?.addEventListener("change", () => { filterExplorerNulls = false; enhanceExplorerTable(); });
}
for (const id of ["dataset-explorer-prev", "dataset-explorer-next"]) {
  $(id)?.addEventListener("click", () => { filterExplorerNulls = false; enhanceExplorerTable(); });
}

// Settings save & delete
$("st-settings-form")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const state = ws()?.getState();
  const project = getActiveProject(state);
  if (!state?.api || !project) return;
  const name = $("st-settings-name").value.trim();
  const goal = $("st-settings-goal").value.trim();
  try {
    await state.api.renameProject(project.project_id, name);
    try { localStorage.setItem(`dc-project-goal:${project.project_id}`, goal); } catch { /* facultatif */ }
    await ws()?.refreshProjects(project.project_id);
    $("st-settings-feedback").textContent = "Modifications enregistrées ✓";
  } catch (failure) {
    ws()?.error(failure.message || "Impossible de renommer le projet.");
  }
});

$("st-settings-delete")?.addEventListener("click", async () => {
  const state = ws()?.getState();
  const project = getActiveProject(state);
  if (!state?.api || !project) return;
  if (!window.confirm(`Supprimer définitivement le projet « ${project.name} » et tous ses datasets ?`)) return;
  try {
    await state.api.deleteProject(project.project_id);
    cachedDatasetsByProject.delete(project.project_id);
    ws()?.resetSourceView();
    await ws()?.refreshProjects();
    setNav("projets");
  } catch (failure) {
    ws()?.error(failure.message || "Impossible de supprimer le projet.");
  }
});

/* ---------- Theme Icon & Settings Switch Sync ---------- */
function syncThemeUI(theme) {
  const isDark = theme === "dark";
  const icon = $("st-theme-icon");
  if (icon) {
    icon.innerHTML = isDark
      ? '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/>'
      : '<path d="M21 12.79A9 9 0 1111.21 3 7 7 0 0021 12.79z"/>';
  }
  const label = $("st-theme-label");
  if (label) label.textContent = isDark ? "Clair" : "Sombre";
  $("st-theme-light-btn")?.setAttribute("aria-pressed", String(!isDark));
  $("st-theme-dark-btn")?.setAttribute("aria-pressed", String(isDark));
}
document.addEventListener("dc:theme", ({ detail: { theme } }) => syncThemeUI(theme));
$("st-theme-light-btn")?.addEventListener("click", () => {
  if (root.dataset.theme !== "light") $("theme-button")?.click();
});
$("st-theme-dark-btn")?.addEventListener("click", () => {
  if (root.dataset.theme !== "dark") $("theme-button")?.click();
});
syncThemeUI(root.dataset.theme || document.documentElement.dataset.theme || "light");

document.addEventListener("dc:agent-reply", ({ detail: { hasCharts } }) => {
  if (hasCharts) {
    agentProofDismissed = false;
    agentProofForceShown = true;
    agentProofTypeOverride = "auto";
    if ($("st-proof-type-select")) $("st-proof-type-select").value = "auto";
    const ops = (ws()?.getState()?.response?.operations || []).filter((o) => o.status === "succeeded" && !o.local_dashboard);
    const charts = ws()?.usableChartsFrom(ops) || [];
    agentProofSelectedIdx = Math.max(0, charts.length - 1);
  }
  const state = ws()?.getState();
  if (activeNav === "agent") renderAgentView(state, { autoScrollProof: hasCharts });
});

document.addEventListener("dc:thread-reset", () => {
  agentProofDismissed = false;
  agentProofForceShown = false;
  agentProofSelectedIdx = 0;
  agentProofExpanded = false;
  agentProofTypeOverride = "auto";
  if ($("st-proof-type-select")) $("st-proof-type-select").value = "auto";
  if (activeNav === "agent") renderAgentView(ws()?.getState());
});

$("st-thread-select")?.addEventListener("change", () => {
  const tid = $("st-thread-select").value;
  if (!tid) return;
  agentProofDismissed = false;
  agentProofForceShown = false;
  agentProofSelectedIdx = 0;
  void ws()?.switchThread(tid);
});
$("st-thread-new-btn")?.addEventListener("click", () => void ws()?.createNewThread());
$("st-thread-del-btn")?.addEventListener("click", () => void ws()?.deleteActiveThread());

document.addEventListener("dc:open-visual", ({ detail: { chart, messageId, operations } }) => {
  agentProofDismissed = false;
  agentProofForceShown = true;
  agentProofTypeOverride = "auto";
  if ($("st-proof-type-select")) $("st-proof-type-select").value = "auto";
  const ops = (ws()?.getState()?.response?.operations || []).filter((o) => o.status === "succeeded");
  const agentOps = ops.filter((o) => !o.local_dashboard);
  const list = ws()?.usableChartsFrom(agentOps.length ? agentOps : ops) || [];
  if (chart?.title) {
    const idx = list.findIndex((item) => item.spec.title === chart.title);
    if (idx >= 0) agentProofSelectedIdx = idx;
  }
  renderAgentView(ws()?.getState(), { autoScrollProof: true });
  // Ensure the exact code of the clicked message is shown in the collapsible bar if available
  const msgOp = Array.isArray(operations) ? [...operations].reverse().find((o) => o?.code) : null;
  if (msgOp?.code && $("st-agent-code-panel")) {
    $("st-agent-code-panel").hidden = false;
    $("st-agent-code-label").textContent = `Voir le code exécuté (${String(msgOp.language || "python").toUpperCase()})`;
    $("st-agent-code-meta").textContent = msgOp.duration_ms != null ? `${msgOp.duration_ms} ms` : "vérifié";
    $("st-agent-code-pre").textContent = msgOp.code;
  }
});

$("st-proof-type-select")?.addEventListener("change", () => {
  agentProofTypeOverride = $("st-proof-type-select").value || "auto";
  renderAgentView(ws()?.getState());
});
$("st-proof-expand-btn")?.addEventListener("click", () => {
  agentProofExpanded = !agentProofExpanded;
  renderAgentView(ws()?.getState());
});
$("st-proof-dl-svg")?.addEventListener("click", () => {
  if (!lastRenderedProofSvg) return;
  const serialized = new XMLSerializer().serializeToString(lastRenderedProofSvg);
  const blob = new Blob([serialized], { type: "image/svg+xml;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${lastRenderedProofTitle || "diagramme"}.svg`;
  document.body.append(link); link.click(); link.remove();
  URL.revokeObjectURL(url);
});
$("st-agent-show-proof-btn")?.addEventListener("click", () => {
  agentProofDismissed = false;
  agentProofForceShown = true;
  renderAgentView(ws()?.getState(), { autoScrollProof: true });
});
$("st-agent-hide-proof-btn")?.addEventListener("click", () => {
  agentProofDismissed = true;
  agentProofForceShown = false;
  agentProofExpanded = false;
  renderAgentView(ws()?.getState());
});
$("st-agent-code-copy")?.addEventListener("click", async () => {
  const btn = $("st-agent-code-copy");
  const code = $("st-agent-code-pre")?.textContent || "";
  try {
    await navigator.clipboard.writeText(code);
    btn.textContent = "Code copié ✓";
  } catch { btn.textContent = "Copie impossible"; }
  setTimeout(() => { btn.textContent = "Copier le code"; }, 1600);
});

$("st-export-html-report")?.addEventListener("click", () => {
  const state = ws()?.getState();
  const project = getActiveProject(state);
  const ds = getActiveDataset(state);
  const kpis = [...document.querySelectorAll("#report-kpis .report-kpi")].map((node) => ({
    label: node.querySelector("span")?.textContent?.trim() || "",
    value: node.querySelector("strong")?.textContent?.trim() || "",
  })).filter((k) => k.label);
  const chartSvgs = [...document.querySelectorAll("#report-charts .report-chart")].map((fig) => {
    const svg = fig.querySelector("svg");
    if (!svg) return null;
    const serialized = new XMLSerializer().serializeToString(svg);
    return { svg: serialized, caption: fig.querySelector("figcaption")?.textContent?.trim() || "" };
  }).filter(Boolean);
  const warnings = [...document.querySelectorAll("#report-warnings li")]
    .map((li) => li.textContent?.trim() || "")
    .filter(Boolean);
  const profileColumns = [...document.querySelectorAll("#report-profile-columns li")]
    .map((li) => li.textContent?.trim() || "")
    .filter(Boolean);
  const ops = (state?.response?.operations || []).filter((o) => o && typeof o === "object");

  const html = buildStandaloneReportHtml({
    title: $("report-title")?.textContent?.trim() || "Rapport d’analyse",
    projectName: project?.name || "",
    datasetName: ds?.name || $("report-file")?.textContent?.trim() || "Dataset actif",
    versionId: ds?.version_id || "",
    sha256: ds?.sha256 || "",
    scope: $("report-scope")?.textContent?.trim() || "",
    kpis,
    chartSvgs,
    summaryText: $("report-summary")?.textContent?.trim() || "",
    warnings,
    cleaningOperations: Array.isArray(ds?.operations) ? ds.operations : [],
    profileSummary: $("report-profile-summary")?.textContent?.trim() || "",
    profileColumns,
    evidenceOperations: ops,
  });

  const safeBase = (ds?.name || "rapport-datacoach").replace(/\.[^.]+$/, "").replace(/[^a-zA-Z0-9_-]+/g, "-");
  const blob = new Blob([html], { type: "text/html;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${safeBase}-rapport.html`;
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
});

document.addEventListener("dc:chart-drilldown", async ({ detail: { label, spec } }) => {
  const query = String(label || "").trim();
  if (!query || query === "Toutes les valeurs" || query === "Toutes les lignes") return;
  filterExplorerNulls = false;
  setNav("explorer");
  await ws()?.loadDatasetExplorer();
  const search = $("dataset-explorer-search");
  if (search) {
    search.value = query;
    search.dispatchEvent(new Event("input"));
  }
  const status = $("dataset-explorer-status");
  if (status) {
    const title = spec?.title ? ` · depuis « ${spec.title} »` : "";
    status.textContent = `Filtre actif : « ${query} »${title} — ${status.textContent}`;
  }
});

// Auto-grow chat textarea smoothly (no tiny scrollbar)
const homeInput = $("home-input");
if (homeInput) {
  const autoResize = () => {
    homeInput.style.height = "auto";
    homeInput.style.height = `${Math.min(120, Math.max(40, homeInput.scrollHeight))}px`;
  };
  homeInput.addEventListener("input", autoResize);
  homeInput.form?.addEventListener("submit", () => {
    setTimeout(() => { homeInput.style.height = "40px"; }, 0);
  });
}

// Initial view (do not overwrite persisted active nav before session restores)
setNav("projets", { persist: false });
