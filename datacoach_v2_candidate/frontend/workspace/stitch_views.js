/**
 * DataCoach V2 · Stitch Views Controller
 * Relie les 11 écrans du design Stitch au backend réel via workspace.js / api_client.js.
 * Aucune donnée fictive : tout provient de SQLite, du profilage et des exécutions locales.
 */
import { buildStandaloneReportHtml } from "./utils/report_export.js?v=20270104-structured-report-v1";
import { safeMatplotlibSvg } from "../visualization/chart_renderer.js?v=20261228-sec1";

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
const VIEWS = ["projets", "discussions", "import", "workspace", "explorer", "quality", "semantic", "agent", "notebook", "detail", "report", "history", "settings"];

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
let conversationIndex = [];
let conversationIndexRequest = 0;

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

function conversationPreview(value, limit = 160) {
  const clean = String(value || "")
    .replace(/```[\s\S]*?```/g, " bloc de code ")
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replace(/^\s{0,3}#{1,6}\s*/gm, "")
    .replace(/^\s*(?:[-*+]\s+|\d+[.)]\s+)/gm, "")
    .replace(/(?:\*\*|__|~~|`)/g, "")
    .replace(/[ \t]+/g, " ")
    .replace(/\s*\n\s*/g, " ")
    .trim();
  const chars = Array.from(clean);
  return chars.length > limit ? `${chars.slice(0, limit).join("").trimEnd()}…` : clean;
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
  else if (nav === "discussions") void renderDiscussionsView(state);
  else if (nav === "import") syncImportDestination();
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
  } else if (nav === "notebook") {
    void loadAndRenderNotebook(state);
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
    const kind = ds.version_kind === "prepared" ? "nettoyée" : "source";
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

function extractBestProjectChart(operations) {
  const usable = ws()?.usableChartsFrom(Array.isArray(operations) ? operations : []) || [];
  const mpl = usable.find((row) => row?.spec?.chart_type === "matplotlib" && row?.spec?.figure_svg);
  return mpl || usable[0] || null;
}

function renderRealChartPreview(host, chartRow, fallbackNode = null) {
  host.replaceChildren();
  if (chartRow?.spec && ws()?.renderChart) {
    host.classList.add("is-real-chart");
    host.classList.remove("is-empty");
    const fig = el("div", { class: "st-real-preview-frame" });
    try {
      ws().renderChart(fig, chartRow.spec);
      host.append(fig);
      return true;
    } catch {
      /* fallback below */
    }
  }
  host.classList.remove("is-real-chart", "is-empty");
  if (fallbackNode) {
    host.append(fallbackNode);
  }
  return false;
}

function buildProjectChartPlaceholder(hasDataset) {
  return el("div", { class: "st-project-card-viz is-empty" }, [
    el("span", { class: "st-project-viz-empty", text: hasDataset
      ? "Aucun graphique enregistré pour ce projet"
      : "Importez des données pour commencer" }),
  ]);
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

  // Populate Resume card from active project/dataset using its REAL chart, or decorative sparkline if none yet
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
    } else {
      $("st-resume-stats").textContent = activeDs.source_format ? String(activeDs.source_format).toUpperCase() : "Prêt";
      $("st-resume-desc").textContent = "Reprenez votre espace de travail ou posez une nouvelle question à l’agent.";
      $("st-resume-spark-value").textContent = shortVersion(activeDs.version_id);
    }
    const activeChart = extractBestProjectChart(state.response?.operations || []);
    const sparkLabel = $("st-resume-spark-label");
    if (sparkLabel) sparkLabel.textContent = activeChart?.spec?.title ? activeChart.spec.title.slice(0, 28) : "COMPLÉTUDE";
    renderRealChartPreview($("st-resume-spark-svg"), activeChart, buildMiniSparkline(stats ? stats.pct : 88));
  } else if (resumeSection) {
    resumeSection.hidden = true;
  }

  // Fetch dataset list AND real saved session charts per project in parallel
  const chartByProject = new Map();
  let conversations = [];
  try { conversations = await state.api.listConversations(); } catch { /* les projets restent accessibles */ }
  const conversationsByProject = new Map();
  for (const conversation of conversations) {
    conversationsByProject.set(conversation.project_id, (conversationsByProject.get(conversation.project_id) || 0) + 1);
  }
  await Promise.all(projects.map(async (project) => {
    try {
      const ds = await state.api.listDatasets(project.project_id);
      cachedDatasetsByProject.set(project.project_id, ds);
      const latest = ds?.[0];
      if (!latest) return;
      if (activeProject?.project_id === project.project_id && activeDs?.version_id === latest.version_id) {
        const localBest = extractBestProjectChart(state.response?.operations || []);
        if (localBest) {
          chartByProject.set(project.project_id, localBest);
          return;
        }
      }
      const ref = { project_id: project.project_id, dataset_id: latest.dataset_id, version_id: latest.version_id };
      const session = await state.api.getDatasetSession(ref);
      const best = extractBestProjectChart(session?.operations || []);
      if (best) chartByProject.set(project.project_id, best);
    } catch { /* ignore individual read errors */ }
  }));

  const datasetTotal = projects.reduce((total, project) => {
    const datasets = cachedDatasetsByProject.get(project.project_id) || [];
    return total + new Set(datasets.map((dataset) => dataset.dataset_id)).size;
  }, 0);
  const projectStat = $("st-stat-projects");
  const datasetStat = $("st-stat-datasets");
  const conversationStat = $("st-stat-conversations");
  if (projectStat) projectStat.textContent = String(projects.length);
  if (datasetStat) datasetStat.textContent = String(datasetTotal);
  if (conversationStat) conversationStat.textContent = String(conversations.length);
  renderHomeRecentConversations(conversations);

  if (!grid) return;
  grid.replaceChildren();
  if (!projects.length) {
    grid.append(el("div", { class: "st-card", style: "grid-column:1/-1;text-align:center;padding:32px;color:var(--muted)" }, [
      el("strong", { style: "display:block;color:var(--ink);font-size:15px;margin-bottom:6px", text: "Aucun projet créé pour l’instant" }),
      el("span", { text: "Créez votre premier espace ou importez un fichier CSV, Excel, JSON, PDF, TXT ou une image." }),
    ]));
    return;
  }

  for (const [idx, project] of projects.entries()) {
    const datasets = cachedDatasetsByProject.get(project.project_id) || [];
    const latest = datasets[0];
    const isCurrent = activeProject?.project_id === project.project_id;
    const datasetCount = new Set(datasets.map((dataset) => dataset.dataset_id)).size;
    const badgeText = latest ? `${datasetCount} dataset${datasetCount > 1 ? "s" : ""}` : "Vide";
    const badgeClass = latest ? (idx % 3 === 0 ? "st-badge-lime" : idx % 3 === 1 ? "st-badge-solar" : "st-badge-cyan") : "st-badge-neutral";

    const realChart = chartByProject.get(project.project_id) || null;
    const vizBox = realChart
      ? el("div", { class: "st-project-card-viz", "aria-label": realChart.spec.title || "Aperçu graphique" })
      : buildProjectChartPlaceholder(Boolean(latest));
    if (realChart) renderRealChartPreview(vizBox, realChart);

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
      vizBox,
      el("p", {
        class: "st-project-card-desc",
        text: latest
          ? `${realChart?.spec?.title ? `${realChart.spec.title} · ` : ""}${datasetCount} dataset${datasetCount > 1 ? "s" : ""} · ${conversationsByProject.get(project.project_id) || 0} discussion(s) · rôle ${project.role}.`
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

function renderHomeRecentConversations(conversations) {
  const host = $("st-home-recent-conversations");
  if (!host) return;
  host.replaceChildren();
  if (!conversations.length) {
    host.append(el("div", { class: "dc-overview-activity-empty" }, [
      el("span", { class: "dc-overview-activity-empty-icon", text: "◷" }),
      el("strong", { text: "Pas encore de discussion" }),
      el("p", { text: "Importez un dataset puis posez une question à l’agent. Chaque échange sera classé dans son projet." }),
      el("button", { type: "button", class: "st-btn st-btn-secondary st-btn-sm", text: "Ajouter des données →", onclick: () => setNav("import") }),
    ]));
    return;
  }
  for (const thread of conversations.slice(0, 5)) {
    host.append(el("button", {
      type: "button",
      class: "dc-overview-activity-item",
      "aria-label": `Ouvrir ${thread.title || "la discussion"} dans ${thread.project_name || "le projet"}`,
      onclick: () => void ws()?.openConversation({
        project_id: thread.project_id,
        dataset_id: thread.dataset_id,
        version_id: thread.version_id,
      }, thread.thread_id),
    }, [
      el("span", { class: "dc-overview-activity-icon", text: "↗" }),
      el("span", { class: "dc-overview-activity-copy" }, [
        el("strong", { text: thread.title || "Nouvelle discussion" }),
        el("small", { text: `${thread.dataset_name || "Dataset"} · ${thread.project_name || "Projet"}` }),
      el("span", { text: conversationPreview(thread.last_message) || "Aucun message pour l’instant." }),
      ]),
      el("span", { class: "dc-overview-activity-time", text: fmtDate(thread.updated_at) }),
    ]));
  }
}

function renderConversationRows() {
  const host = $("st-discussions-list");
  if (!host) return;
  const query = $("st-discussions-search")?.value?.trim().toLocaleLowerCase("fr") || "";
  const filtered = conversationIndex.filter((thread) => [thread.title, thread.project_name,
    thread.dataset_name, thread.last_message].some((value) => String(value || "").toLocaleLowerCase("fr").includes(query)));
  const count = $("st-discussions-count");
  if (count) count.textContent = `${filtered.length} discussion${filtered.length === 1 ? "" : "s"}`;
  host.replaceChildren();
  if (!filtered.length) {
    const isEmpty = !conversationIndex.length;
    host.append(el("div", { class: "st-card st-discussions-empty" }, [
      el("strong", { text: isEmpty ? "Aucune discussion enregistrée" : "Aucun résultat" }),
      el("p", { text: isEmpty
        ? "Chaque fil sera classé sous le projet et le dataset qui ont servi à l’analyse. Ouvre un dataset puis démarre une discussion avec l’agent."
        : "Essaie un autre titre, un autre projet ou un autre dataset." }),
      isEmpty ? el("button", { type: "button", class: "st-btn st-btn-primary st-btn-sm", text: "Choisir un dataset", onclick: () => setNav("projets") }) : null,
    ]));
    return;
  }

  const projects = new Map();
  for (const thread of filtered) {
    if (!projects.has(thread.project_id)) projects.set(thread.project_id, { name: thread.project_name, datasets: new Map() });
    const project = projects.get(thread.project_id);
    const key = `${thread.dataset_id}:${thread.version_id}`;
    if (!project.datasets.has(key)) project.datasets.set(key, { name: thread.dataset_name, version_id: thread.version_id, threads: [] });
    project.datasets.get(key).threads.push(thread);
  }
  for (const [projectId, project] of projects) {
    const groups = [];
    for (const [key, dataset] of project.datasets) {
      groups.push(el("section", { class: "st-discussions-dataset" }, [
        el("h3", { text: `${dataset.name} · v${shortVersion(dataset.version_id)}` }),
        ...dataset.threads.map((thread) => el("div", { class: "st-discussion-entry" }, [
          el("button", {
            type: "button",
            class: "st-discussion-row",
            onclick: () => void ws()?.openConversation({
              project_id: projectId,
              dataset_id: thread.dataset_id,
              version_id: thread.version_id,
            }, thread.thread_id),
          }, [
            el("span", { class: "st-discussion-row-main" }, [
              el("strong", { text: thread.title || "Nouvelle conversation" }),
              el("span", { class: "st-discussion-preview", text: conversationPreview(thread.last_message) || "Aucun message pour l’instant." }),
            ]),
            el("span", { class: "st-discussion-meta" }, [
              el("span", { text: `${thread.message_count || 0} message${thread.message_count === 1 ? "" : "s"}` }),
              el("span", { text: fmtDate(thread.updated_at) }),
              el("span", { class: "st-discussion-open", text: "Ouvrir →" }),
            ]),
          ]),
          el("button", {
            type: "button",
            class: "st-discussion-delete",
            "aria-label": `Supprimer la discussion ${thread.title || "sans titre"}`,
            text: "Supprimer",
            onclick: (event) => {
              event.stopPropagation();
              void ws()?.deleteThreadByRef({
                project_id: projectId,
                dataset_id: thread.dataset_id,
                version_id: thread.version_id,
              }, thread.thread_id, thread.title || "cette discussion");
            },
          }),
        ])),
      ]));
    }
    host.append(el("article", { class: "st-discussions-project" }, [
      el("h2", { text: project.name || "Projet sans nom" }),
      ...groups,
    ]));
  }
}

async function renderDiscussionsView(state) {
  const host = $("st-discussions-list");
  if (!host || !state?.api) return;
  const requestId = ++conversationIndexRequest;
  host.replaceChildren(el("div", { class: "st-card st-discussions-empty", text: "Chargement des discussions…" }));
  try {
    conversationIndex = await state.api.listConversations();
    if (requestId === conversationIndexRequest && activeNav === "discussions") renderConversationRows();
  } catch (failure) {
    if (requestId !== conversationIndexRequest) return;
    host.replaceChildren(el("div", { class: "st-card st-discussions-empty" }, [
      el("strong", { text: "Impossible de charger les discussions" }),
      el("p", { text: failure?.message || "Vérifie la connexion à l’API puis actualise la page." }),
    ]));
  }
}

function syncImportDestination() {
  const select = $("st-import-project-mode");
  const hint = $("st-import-project-hint");
  if (!select) return;
  const state = ws()?.getState();
  const project = state?.projects?.find((item) => item.project_id === $("project-select")?.value);
  const activeOption = select.querySelector('option[value="active"]');
  if (activeOption) {
    activeOption.disabled = !project;
    activeOption.textContent = project ? `Ajouter au projet actif : ${project.name}` : "Ajouter au projet actif (aucun projet sélectionné)";
  }
  if (!project && select.value === "active") select.value = "new";
  if (hint) hint.textContent = select.value === "active"
    ? "Le fichier rejoindra le projet affiché dans la barre supérieure."
    : "Par défaut, ce fichier démarre son propre espace. Choisis le projet actif seulement si les datasets font partie du même travail.";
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
  const projectId = $("st-import-project-mode")?.value === "active"
    ? ($("project-select")?.value || st?.ref?.project_id)
    : "";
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
  const isJsonl = /\.(jsonl|ndjson)$/i.test(file.name);
  const isTxt = /\.txt$/i.test(file.name);
  const isParquet = /\.parquet$/i.test(file.name);
  const isSqlite = /\.(sqlite|sqlite3|db)$/i.test(file.name);
  const isImage = /\.(png|jpg|jpeg|webp)$/i.test(file.name);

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
  } else if (isJsonl) {
    try {
      const sampleText = await file.slice(0, 256 * 1024).text();
      const lines = sampleText.split(/\r?\n/).filter((l) => l.trim()).slice(0, 6);
      const rows = [];
      for (const line of lines) {
        try {
          const obj = JSON.parse(line);
          if (obj && typeof obj === "object" && !Array.isArray(obj)) rows.push(obj);
        } catch { /* ignore truncated last line */ }
      }
      if (rows.length) {
        const headers = [...new Set(rows.flatMap((r) => Object.keys(r)))].slice(0, 6);
        const trH = el("tr");
        for (const col of headers) trH.append(el("th", { text: col }));
        head.append(trH);
        for (const row of rows.slice(0, 4)) {
          const tr = el("tr");
          for (const col of headers) {
            const v = row[col];
            const empty = v == null || v === "";
            tr.append(el("td", { style: empty ? "color:var(--coral)" : "", text: empty ? "null" : (typeof v === "object" ? JSON.stringify(v) : String(v)) }));
          }
          body.append(tr);
        }
        statsBox.replaceChildren(
          el("span", { style: "color:var(--cyan)", text: `${rows.length} ligne(s) aperçu` }),
          el("span", { style: "color:var(--lime)", text: `${headers.length} col.` }),
          el("span", { style: "color:var(--muted)", text: "JSONL/NDJSON" }),
        );
        statsBox.hidden = false; tableWrap.hidden = false;
      } else {
        throw new Error("no rows");
      }
    } catch {
      statsBox.replaceChildren(el("span", { style: "color:var(--muted)", text: "JSONL/NDJSON prêt · validation complète côté serveur" }));
      statsBox.hidden = false; tableWrap.hidden = true;
    }
  } else if (isTxt) {
    try {
      const sampleText = await file.slice(0, 64 * 1024).text();
      const lines = sampleText.split(/\r?\n/).map((l) => l.trim()).filter(Boolean).slice(0, 5);
      if (lines.length) {
        const trH = el("tr");
        trH.append(el("th", { text: "ligne" }), el("th", { text: "texte" }));
        head.append(trH);
        lines.forEach((line, idx) => {
          const tr = el("tr");
          tr.append(el("td", { text: String(idx + 1) }), el("td", { text: line.slice(0, 120) }));
          body.append(tr);
        });
        statsBox.replaceChildren(
          el("span", { style: "color:var(--cyan)", text: `${lines.length}+ ligne(s)` }),
          el("span", { style: "color:var(--lime)", text: `${(file.size / 1024).toFixed(1)} Ko` }),
          el("span", { style: "color:var(--muted)", text: "TXT → ligne, texte" }),
        );
        statsBox.hidden = false; tableWrap.hidden = false;
      }
    } catch {
      statsBox.replaceChildren(el("span", { style: "color:var(--muted)", text: "TXT prêt · extraction côté serveur" }));
      statsBox.hidden = false; tableWrap.hidden = true;
    }
  } else if (isParquet) {
    statsBox.replaceChildren(
      el("span", { style: "color:var(--cyan)", text: `${(file.size / 1024 / 1024).toFixed(2)} Mo` }),
      el("span", { style: "color:var(--lime)", text: "Parquet · types conservés côté serveur" }),
    );
    statsBox.hidden = false; tableWrap.hidden = true;
  } else if (isSqlite) {
    statsBox.replaceChildren(
      el("span", { style: "color:var(--cyan)", text: `${(file.size / 1024 / 1024).toFixed(2)} Mo` }),
      el("span", { style: "color:var(--lime)", text: "SQLite · choisissez la table à importer" }),
    );
    statsBox.hidden = false; tableWrap.hidden = true;
  } else if (isImage) {
    statsBox.replaceChildren(
      el("span", { style: "color:var(--cyan)", text: `${(file.size / 1024).toFixed(1)} Ko` }),
      el("span", { style: "color:var(--lime)", text: "OCR Tesseract (français/anglais) à l’import" }),
    );
    statsBox.hidden = false; tableWrap.hidden = true;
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
  const renameBtn = $("st-thread-rename-btn");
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
  if (renameBtn) renameBtn.hidden = !activeId || !threads.length;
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
  const rawActiveCharts = agentCharts.length ? agentCharts : allCharts;
  const activeCharts = rawActiveCharts.filter((row, index, rows) => {
    const type = (row?.spec?.chart_type || "").toLowerCase();
    const title = (row?.spec?.title || "").trim().toLowerCase();
    return rows.findIndex((cand) =>
      (cand?.spec?.chart_type || "").toLowerCase() === type
      && (cand?.spec?.title || "").trim().toLowerCase() === title) === index;
  });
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
      const secondaryWrap = $("st-proof-secondary-wrap");
      const secondaryLabel = $("st-proof-secondary-label");
      if (secondaryWrap) secondaryWrap.hidden = activeCharts.length < 2;
      if (secondaryLabel) secondaryLabel.textContent = `Autres graphiques · ${activeCharts.length - 1}`;
      if (activeCharts.length > 1) {
        activeCharts.forEach((item, idx) => {
          if (idx === safeIdx) return;
          tabsHost.append(el("button", {
            type: "button",
            class: "st-btn st-btn-secondary st-btn-sm",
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
    const isMatplotlib = chosen.spec.chart_type === "matplotlib" && Boolean(chosen.spec.figure_svg);
    const typeSelect = $("st-proof-type-select");
    if (typeSelect) typeSelect.hidden = isMatplotlib;
    const specToDraw = (!isMatplotlib && agentProofTypeOverride !== "auto")
      ? { ...chosen.spec, chart_type: agentProofTypeOverride, forceType: true }
      : { ...chosen.spec, forceType: false };
    canvas.replaceChildren();
    try {
      lastRenderedProofSvg = ws()?.renderChart(canvas, specToDraw) || null;
      lastRenderedProofTitle = (specToDraw.title || "diagramme").replace(/[^a-zA-Z0-9_-]+/g, "-").slice(0, 48);
      titleEl.textContent = specToDraw.title || "Résultat visuel";
      $("st-proof-eyebrow").textContent = isMatplotlib
        ? "MATPLOTLIB / SEABORN · FIGURE SVG"
        : `VISUALISATION INTERACTIVE · ${String(chosen.operation.language || "PYTHON").toUpperCase()}`;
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

  // Editable live Python code cell inside visualization panel (open by default)
  const codePanel = $("st-agent-code-panel");
  const chosenOp = (showProof && activeCharts.length)
    ? activeCharts[Math.min(agentProofSelectedIdx, activeCharts.length - 1)]?.operation
    : null;
  const lastCodeOp = findBestCodeOp(state, chosenOp);
  if (codePanel) {
    if (lastCodeOp?.code) {
      loadCodeIntoEditor(lastCodeOp, { reveal: !codePanel.hidden });
    } else {
      codePanel.hidden = true;
      currentCodeOp = null;
      originalCodeText = "";
    }
  }
}

/* ---------- Live editable Python code cell helpers ---------- */
let currentCodeOp = null;
let originalCodeText = "";
let codeCellDirty = false;
let codeCellRunning = false;

function findBestCodeOp(state, preferredOp = null) {
  if (preferredOp?.code) return preferredOp;
  const ops = (state?.response?.operations || []).filter((o) => o && typeof o === "object");
  const profile = state?.inspection?.profile || {};
  const profileColumnsDetailed = (Array.isArray(state?.inspection?.schema) ? state.inspection.schema : [])
    .slice(0, 30).map((column) => {
      const stats = profile[column.name] || {};
      return {
        name: String(column.name || "Variable"),
        physical_type: String(column.physical_type || column.type || "inconnu"),
        missing: Number(stats.missing || stats.missing_count || 0),
        distinct_count: Number(stats.distinct_count ?? stats.distinct ?? 0),
      };
    });
  const agentOps = ops.filter((o) => !o.local_dashboard);
  const fromAgent = [...agentOps].reverse().find((o) => o.code);
  if (fromAgent) return fromAgent;
  const fromAll = [...ops].reverse().find((o) => o.code);
  if (fromAll) return fromAll;
  const history = Array.isArray(state?.history) ? state.history : [];
  for (let i = history.length - 1; i >= 0; i -= 1) {
    const msgOps = Array.isArray(history[i]?.operations) ? history[i].operations : [];
    const found = [...msgOps].reverse().find((o) => o?.code);
    if (found) return found;
  }
  return currentCodeOp?.code ? currentCodeOp : null;
}

const PY_KEYWORDS = new Set([
  "and", "as", "assert", "async", "await", "break", "class", "continue", "def",
  "del", "elif", "else", "except", "False", "finally", "for", "from", "global",
  "if", "import", "in", "is", "lambda", "None", "nonlocal", "not", "or", "pass",
  "raise", "return", "True", "try", "while", "with", "yield",
]);
const PY_BUILTINS = new Set([
  "abs", "all", "any", "bool", "dict", "enumerate", "filter", "float", "int",
  "isinstance", "len", "list", "map", "max", "min", "print", "range", "round",
  "set", "sorted", "str", "sum", "tuple", "type", "zip", "pd", "np", "plt", "sns", "df",
]);

function escapeHtml(text) {
  return String(text || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function highlightPython(code) {
  const tokenRe = /(#[^\n]*|"""[\s\S]*?"""|'''[\s\S]*?'''|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\b\d+(?:\.\d+)?\b|\b[A-Za-z_][A-Za-z0-9_]*\b)/g;
  let out = "";
  let last = 0;
  let m;
  while ((m = tokenRe.exec(code)) !== null) {
    if (m.index > last) out += escapeHtml(code.slice(last, m.index));
    const tok = m[0];
    if (tok.startsWith("#")) {
      out += `<span class="tok-com">${escapeHtml(tok)}</span>`;
    } else if (tok.startsWith("\"") || tok.startsWith("'")) {
      out += `<span class="tok-str">${escapeHtml(tok)}</span>`;
    } else if (/^\d/.test(tok)) {
      out += `<span class="tok-num">${escapeHtml(tok)}</span>`;
    } else if (PY_KEYWORDS.has(tok)) {
      out += `<span class="tok-kw">${escapeHtml(tok)}</span>`;
    } else if (PY_BUILTINS.has(tok)) {
      out += `<span class="tok-bi">${escapeHtml(tok)}</span>`;
    } else {
      const prev = code.slice(Math.max(0, m.index - 6), m.index);
      const next = code[m.index + tok.length] || "";
      if (/\bdef\s+$/.test(prev) || /\bclass\s+$/.test(prev) || next === "(") {
        out += `<span class="tok-fn">${escapeHtml(tok)}</span>`;
      } else {
        out += escapeHtml(tok);
      }
    }
    last = tokenRe.lastIndex;
  }
  if (last < code.length) out += escapeHtml(code.slice(last));
  if (code.endsWith("\n")) out += " ";
  return out;
}

function syncCodeEditorVisuals() {
  const input = $("st-agent-code-input");
  const pre = $("st-agent-code-pre");
  const gutter = $("st-agent-code-gutter");
  if (!input || !pre || !gutter) return;
  const val = input.value || "";
  pre.innerHTML = highlightPython(val);
  const lines = Math.max(1, val.split("\n").length);
  const nums = [];
  for (let i = 1; i <= lines; i += 1) nums.push(String(i));
  gutter.textContent = nums.join("\n");
  const dirty = val !== originalCodeText;
  codeCellDirty = dirty;
  const dirtyBadge = $("st-agent-code-dirty");
  const resetBtn = $("st-agent-code-reset");
  if (dirtyBadge) dirtyBadge.hidden = !dirty;
  if (resetBtn) resetBtn.hidden = !dirty;
}

function renderCodeCellOutputs(op, { isError = false, savedAt = "" } = {}) {
  const kpiHost = $("st-agent-code-kpis");
  const outEl = $("st-agent-code-output");
  const savedEl = $("st-agent-code-saved");
  if (kpiHost) {
    kpiHost.replaceChildren();
    const kpis = Array.isArray(op?.kpis) ? op.kpis.filter((k) => k?.label) : [];
    if (kpis.length) {
      kpiHost.hidden = false;
      kpis.slice(0, 6).forEach((k, idx) => {
        const valText = Number.isFinite(Number(k.value))
          ? `${fmtNum(k.value, 2)}${k.unit ? ` ${k.unit}` : ""}`
          : String(k.value ?? "—");
        const openKpiEdit = (event) => {
          event.stopPropagation();
          openContextualEditor({
            blockId: `kpi-${idx}`,
            blockKind: "kpi",
            label: `KPI : ${String(k.label)}`,
            target: { label: String(k.label), value: k.value, unit: k.unit || "", index: idx },
            op,
          });
        };
        const editBtn = el("button", {
          type: "button",
          class: "st-ctx-target-btn",
          title: "Modifier ce KPI avec l’IA",
          text: "✎",
          onclick: openKpiEdit,
        });
        kpiHost.append(el("div", {
          class: "st-code-kpi st-ctx-target",
          title: "Cliquer pour modifier ce KPI",
          onclick: openKpiEdit,
        }, [
          editBtn,
          el("span", { text: String(k.label) }),
          el("strong", { text: valText }),
        ]));
      });
    } else {
      kpiHost.hidden = true;
    }
  }
  if (outEl) {
    let text = "";
    if (isError || op?.status === "failed") {
      text = op?.error?.message || "L’exécution Python a échoué.";
      outEl.classList.add("is-error");
    } else {
      outEl.classList.remove("is-error");
      const res = op?.results;
      if (typeof res === "string") text = res.trim();
      else if (res && typeof res === "object") {
        const parts = [];
        if (typeof res.output === "string" && res.output.trim()) parts.push(res.output.trim());
        if (typeof res.stdout === "string" && res.stdout.trim()) parts.push(res.stdout.trim());
        if (typeof res.summary === "string" && res.summary.trim()) parts.push(res.summary.trim());
        if (typeof res.text === "string" && res.text.trim()) parts.push(res.text.trim());
        if (!parts.length && Object.keys(res).length) {
          parts.push(JSON.stringify(res, null, 2).slice(0, 1200));
        }
        text = parts.join("\n");
      }
      if (!text && Array.isArray(op?.warnings) && op.warnings.length) {
        text = op.warnings.join("\n");
      }
    }
    outEl.textContent = text;
    outEl.hidden = !text;
  }
  if (savedEl) {
    if (savedAt) {
      const ts = new Date(savedAt);
      const hm = Number.isNaN(ts.getTime()) ? "" : ` à ${ts.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit", second: "2-digit" })}`;
      savedEl.textContent = `Enregistré · SQLite${hm}`;
      savedEl.hidden = false;
    } else {
      savedEl.hidden = true;
    }
  }
}

function loadCodeIntoEditor(op, { force = false, reveal = true } = {}) {
  const codePanel = $("st-agent-code-panel");
  const input = $("st-agent-code-input");
  if (!codePanel || !input || !op?.code) return;
  const sameOp = currentCodeOp?.operation_id && op.operation_id && currentCodeOp.operation_id === op.operation_id;
  codePanel.hidden = !reveal;
  $("st-agent-code-label").textContent = `Code ${String(op.language || "python").toUpperCase()} exécutable`;
  $("st-agent-code-meta").textContent = op.duration_ms != null ? `${op.duration_ms} ms` : "vérifié";
  const sha = (op.code_sha256 || "—").slice(0, 12);
  $("st-agent-code-trace").textContent = op.results?.lignes != null
    ? `${fmtNum(op.results.lignes, 0)} ligne(s) traitée(s) · SHA-256 ${sha}`
    : `SHA-256 : ${sha}`;
  if (force || !sameOp || !codeCellDirty) {
    currentCodeOp = op;
    originalCodeText = op.code;
    if (input.value !== op.code) input.value = op.code;
    syncCodeEditorVisuals();
  }
  renderCodeCellOutputs(op, { savedAt: op.executed_at || "" });
}

async function runEditedCodeInPyodide() {
  const input = $("st-agent-code-input");
  const runBtn = $("st-agent-code-run");
  const canvas = $("st-proof-canvas");
  const titleEl = $("st-proof-title");
  if (!input || !runBtn || codeCellRunning) return;
  const code = input.value;
  if (!code.trim()) {
    renderCodeCellOutputs({ status: "failed", error: { message: "La cellule Python est vide." } }, { isError: true });
    return;
  }
  codeCellRunning = true;
  runBtn.disabled = true;
  runBtn.textContent = "Exécution…";
  try {
    const baseOp = currentCodeOp || {};
    const result = await ws()?.runLocalPython(code, {
      parameters: baseOp.parameters || {},
      filters: Array.isArray(baseOp.filters) ? baseOp.filters : [],
      timeoutMs: 60_000,
    });
    if (!result) throw new Error("Runtime Pyodide indisponible.");
    const executedAt = new Date().toISOString();
    const enriched = {
      ...result,
      operation_id: result.operation_id || crypto.randomUUID(),
      executed_at: executedAt,
      source: "manual_edit",
    };

    if (enriched.status !== "succeeded") {
      renderCodeCellOutputs(enriched, { isError: true });
      $("st-agent-code-meta").textContent = "erreur";
      $("st-agent-code-trace").textContent = `SHA-256 : ${(enriched.code_sha256 || "—").slice(0, 12)}`;
      // Still persist failed runs to SQLite for traceability if API is available
      try {
        await ws()?.saveLocalExecution({ ...enriched, svg: "" });
      } catch { /* ignore persistence failure on error */ }
      return;
    }

    // Instantly re-render SVG chart right above without calling the cloud
    let serializedSvg = "";
    const charts = ws()?.usableChartsFrom([enriched]) || [];
    if (canvas && charts.length) {
      const spec = charts[0].spec;
      canvas.replaceChildren();
      try {
        lastRenderedProofSvg = ws()?.renderChart(canvas, { ...spec, forceType: false }) || null;
        lastRenderedProofTitle = (spec.title || "diagramme").replace(/[^a-zA-Z0-9_-]+/g, "-").slice(0, 48);
        if (titleEl) titleEl.textContent = spec.title || "Résultat visuel";
        if (lastRenderedProofSvg) {
          serializedSvg = new XMLSerializer().serializeToString(lastRenderedProofSvg);
        } else if (typeof spec.figure_svg === "string") {
          serializedSvg = spec.figure_svg;
        }
      } catch (err) {
        canvas.textContent = err?.message || "Impossible de dessiner la figure.";
      }
    }

    // Update current state so KPIs, detail view, and history reflect the new execution immediately
    currentCodeOp = enriched;
    originalCodeText = code;
    codeCellDirty = false;
    if ($("st-agent-code-dirty")) $("st-agent-code-dirty").hidden = true;
    if ($("st-agent-code-reset")) $("st-agent-code-reset").hidden = true;
    $("st-agent-code-meta").textContent = enriched.duration_ms != null ? `${enriched.duration_ms} ms` : "exécuté";
    $("st-agent-code-trace").textContent = enriched.results?.lignes != null
      ? `${fmtNum(enriched.results.lignes, 0)} ligne(s) traitée(s) · SHA-256 ${(enriched.code_sha256 || "—").slice(0, 12)}`
      : `SHA-256 : ${(enriched.code_sha256 || "—").slice(0, 12)}`;

    ws()?.applyLocalOperation(enriched);

    // Save code + SVG + SHA-256 + timestamp in SQLite for full traceability
    let savedAt = "";
    try {
      const saved = await ws()?.saveLocalExecution({ ...enriched, svg: serializedSvg });
      savedAt = saved?.executed_at || executedAt;
    } catch (saveErr) {
      console.warn("Enregistrement SQLite de l'exécution locale impossible :", saveErr);
    }
    renderCodeCellOutputs(enriched, { savedAt });
  } catch (err) {
    renderCodeCellOutputs(
      { status: "failed", error: { message: err?.message || "Erreur d’exécution locale." } },
      { isError: true },
    );
  } finally {
    codeCellRunning = false;
    runBtn.disabled = false;
    runBtn.textContent = "▶ Exécuter";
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
    const codeOpForDetail = findBestCodeOp(state);
    kpis.forEach((k, i) => {
      const openDetailKpiEdit = (event) => {
        event.stopPropagation();
        openContextualEditor({
          blockId: `detail-kpi-${i}`,
          blockKind: "kpi",
          label: `KPI : ${String(k.label)}`,
          target: { label: String(k.label), value: k.value, unit: k.unit || "", index: i },
          op: codeOpForDetail,
        });
      };
      kpisHost.append(el("div", {
        class: `st-detail-kpi ${colors[i % 3]} st-ctx-target`,
        title: "Cliquer pour modifier ce KPI",
        onclick: openDetailKpiEdit,
      }, [
        el("button", { type: "button", class: "st-ctx-target-btn", title: "Modifier ce KPI avec l’IA", text: "✎", onclick: openDetailKpiEdit }),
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

  const datasets = state?.datasets || [];
  const byId = new Map();
  for (const ds of datasets) {
    if (!byId.has(ds.dataset_id)) byId.set(ds.dataset_id, []);
    byId.get(ds.dataset_id).push(ds);
  }
  const sourceBySha = new Map();
  const duplicateSources = [];
  for (const versions of byId.values()) {
    versions.sort((a, b) => String(a.created_at || "").localeCompare(String(b.created_at || "")));
    versions.forEach((v, idx) => { v._versionNum = idx + 1; });
    const src = versions.find((v) => v.version_kind !== "prepared") || versions[0];
    const shaKey = String(src?.sha256 || "").toLowerCase();
    if (shaKey) {
      if (!sourceBySha.has(shaKey)) {
        sourceBySha.set(shaKey, src);
      } else if (versions.length === 1 && src.version_kind !== "prepared") {
        duplicateSources.push(src);
      }
    }
  }

  // Bandeau rapide si des sources strictement identiques (même sha256) s'entassent
  if (duplicateSources.length) {
    const project = getActiveProject(state);
    const readOnly = project?.role === "viewer";
    const dedupBar = el("div", {
      class: "st-suspect-strip",
      style: "margin-bottom:10px;display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;",
    }, [
      el("div", {}, [
        el("strong", { text: `${duplicateSources.length} doublon(s) source détecté(s)` }),
        el("small", {
          style: "display:block;color:var(--muted)",
          text: "Copies strictement identiques (même empreinte SHA-256) sans version nettoyée attachée.",
        }),
      ]),
      el("button", {
        type: "button",
        class: "st-btn st-btn-secondary st-btn-sm",
        disabled: readOnly,
        text: "Nettoyer les doublons",
        onclick: async () => {
          if (!window.confirm(`Supprimer ${duplicateSources.length} copie(s) source strictement identique(s) et leurs conversations associées ?`)) return;
          try {
            let deleted = 0;
            for (const dup of duplicateSources) {
              await state.api.deleteDatasetVersion(dup.ref);
              if (state.ref?.dataset_id === dup.dataset_id && state.ref?.version_id === dup.version_id) {
                ws()?.resetSourceView();
              }
              deleted += 1;
            }
            await ws()?.refreshDatasets();
            renderHistoryView(ws()?.getState());
            ws()?.workspaceStatus?.(`${deleted} doublon(s) supprimé(s).`);
          } catch (failure) {
            ws()?.error(failure.message || "Impossible de nettoyer les doublons.");
          }
        },
      }),
    ]);
    list.append(dedupBar);
  }

  const orderedGroups = [...byId.values()].sort((a, b) =>
    String(b[b.length - 1]?.created_at || "").localeCompare(String(a[a.length - 1]?.created_at || ""))
  );
  for (const versions of orderedGroups) {
    const srcRef = versions.find((v) => v.version_kind !== "prepared") || versions[0];
    const shaKey = String(srcRef?.sha256 || "").toLowerCase();
    const isExactDup = Boolean(shaKey && sourceBySha.get(shaKey)?.version_id !== srcRef.version_id);
    for (const ds of [...versions].reverse()) {
      const isChild = ds.version_kind === "prepared";
      const vLabel = `v${ds._versionNum || 1}`;
      events.push({
        id: `ds-${ds.version_id}`,
        type: "version",
        isChild,
        badge: isExactDup && !isChild
          ? `${vLabel} · Doublon`
          : (isChild ? `${vLabel} · Nettoyée` : `${vLabel} · Source`),
        badgeClass: isExactDup && !isChild
          ? "st-badge-coral"
          : (isChild ? "st-badge-primary" : "st-badge-lime"),
        title: `${isChild ? "└─ " : ""}${ds.name}`,
        desc: isExactDup && !isChild
          ? `Copie identique (SHA-256 ${(ds.sha256 || "").slice(0, 10)}…)`
          : `${isChild ? "Version nettoyée" : "Source importée"}${ds.operations?.length ? ` · ${ds.operations.length} opération(s)` : ""}`,
        date: fmtDate(ds.created_at),
        meta: [
          ["Type", isChild ? "Version préparée" : (isExactDup ? "Source (doublon exact)" : "Source originale")],
          ["Dataset", ds.name],
          ["Version", `${vLabel} (${shortVersion(ds.version_id)})`],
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
      style: ev.isChild ? "margin-left:18px;border-left:2px solid var(--primary-soft);" : "",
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
document.addEventListener("dc:state", () => {
  if (activeNav === "discussions") void renderDiscussionsView(ws()?.getState());
  if (activeNav === "import") syncImportDestination();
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
  const s = ws()?.getState();
  const activeKey = s?.ref ? `${s.ref.project_id}:${s.ref.dataset_id}:${s.ref.version_id}` : "";
  const respRef = s?.lastRef || "";
  const hasMatchingResponse = Boolean(s?.response && activeKey && respRef === JSON.stringify(s.ref));
  if (hasMatchingResponse) {
    setNav("workspace");
    ws()?.renderDashboard?.(s.response, s.inspection);
  } else {
    setNav(s?.ref ? "workspace" : "agent");
  }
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
$("st-discussions-search")?.addEventListener("input", () => renderConversationRows());
$("st-import-project-mode")?.addEventListener("change", () => {
  syncImportDestination();
  const file = ws()?.getState()?.file;
  if (file) void updateImportPreview(file);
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
  const projectDestination = $("st-import-project-mode")?.value || "new";
  void ws()?.runAnalysis(goal, state.file, { createProject: projectDestination !== "active" });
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
$("st-thread-rename-btn")?.addEventListener("click", () => void ws()?.renameActiveThread());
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
  // Ensure the exact code of the clicked message is loaded in the editable cell if available
  const msgOp = Array.isArray(operations) ? [...operations].reverse().find((o) => o?.code) : null;
  if (msgOp?.code && $("st-agent-code-panel")) {
    loadCodeIntoEditor(msgOp, { force: true });
    $("st-agent-code-panel").classList.remove("is-collapsed");
    if ($("st-agent-code-toggle")) {
      $("st-agent-code-toggle").textContent = "Replier";
      $("st-agent-code-toggle").setAttribute("aria-expanded", "true");
    }
  }
});

/* ---------- Mini-chat d’édition contextuelle (multi-tours, schéma réel, auto-réparation, Undo) ---------- */
let ctxEditTarget = null;
let ctxPatchRunning = false;
let ctxHistory = [];
let ctxUndoStack = [];

const CTX_SUGGESTIONS = {
  kpi: [
    "Mets la médiane au lieu de la moyenne",
    "Arrondis à 1 décimale et ajoute l’unité",
    "Ajoute un KPI écart-type / min / max",
  ],
  chart: [
    "Passe en boxplot ou heatmap Seaborn",
    "Formate les grands nombres en k/M sur les axes",
    "Trie décroissant, garde le top 8 et améliore le titre",
  ],
  block: [
    "Ajoute un filtre sur les valeurs principales",
    "Change la palette en bleu/émeraude et ajoute la moyenne",
    "Ajoute une deuxième figure comparative",
  ],
};

function buildCtxSchemaContext(state) {
  const inspection = state?.inspection || {};
  const schema = Array.isArray(inspection.schema) ? inspection.schema : [];
  const roles = inspection.semantic_map || {};
  const profile = inspection.profile || {};
  return {
    rows: inspection.row_count ?? inspection.rows ?? null,
    columns: schema.slice(0, 40).map((col) => ({
      name: col.name,
      type: col.physical_type,
      role: roles[col.name]?.role || "",
      distinct: profile[col.name]?.distinct_count ?? null,
      missing: profile[col.name]?.missing_count ?? null,
    })),
  };
}

function renderCtxThread() {
  const host = $("st-ctx-thread");
  if (!host) return;
  if (!ctxHistory.length) {
    host.hidden = true;
    host.replaceChildren();
    return;
  }
  host.hidden = false;
  host.replaceChildren();
  for (const item of ctxHistory) {
    const cls = item.role === "user" ? "st-ctx-msg is-user"
      : item.isError ? "st-ctx-msg is-error"
      : "st-ctx-msg is-assistant";
    host.append(el("div", { class: cls, text: item.content }));
  }
  host.scrollTop = host.scrollHeight;
}

function updateCtxUndoButton() {
  const btn = $("st-ctx-undo");
  if (!btn) return;
  btn.hidden = ctxUndoStack.length === 0;
}

function applyCtxOpToUi(updatedOp, blockKind, prevChartCount = null) {
  let serializedSvg = "";
  const canvas = $("st-proof-canvas");
  const titleEl = $("st-proof-title");
  const charts = ws()?.usableChartsFrom([updatedOp]) || [];
  if (prevChartCount != null && charts.length > prevChartCount) {
    agentProofSelectedIdx = charts.length - 1;
  }
  if (canvas && charts.length && (blockKind === "chart" || blockKind === "block" || activeNav === "agent")) {
    const targetIdx = Math.min(agentProofSelectedIdx, charts.length - 1);
    const spec = charts[Math.max(0, targetIdx)].spec;
    canvas.replaceChildren();
    try {
      lastRenderedProofSvg = ws()?.renderChart(canvas, { ...spec, forceType: false }) || null;
      lastRenderedProofTitle = (spec.title || "diagramme").replace(/[^a-zA-Z0-9_-]+/g, "-").slice(0, 48);
      if (titleEl) titleEl.textContent = spec.title || "Résultat visuel";
      if (lastRenderedProofSvg) serializedSvg = new XMLSerializer().serializeToString(lastRenderedProofSvg);
      else if (typeof spec.figure_svg === "string") serializedSvg = spec.figure_svg;
    } catch (drawErr) {
      canvas.textContent = drawErr?.message || "Erreur d’affichage du graphique patché.";
    }
  }
  loadCodeIntoEditor(updatedOp, { force: true });
  ws()?.applyLocalOperation(updatedOp);
  if (activeNav === "agent") renderAgentView(ws()?.getState());
  return serializedSvg;
}

function closeContextualEditor() {
  const bar = $("st-ctx-bar");
  if (bar) bar.hidden = true;
  ctxEditTarget = null;
}

function openContextualEditor({ blockId, blockKind = "chart", label = "Bloc", target = {}, op = null }) {
  const bar = $("st-ctx-bar");
  const input = $("st-ctx-input");
  const chipsHost = $("st-ctx-chips");
  const statusEl = $("st-ctx-status");
  if (!bar || !input || !chipsHost || !statusEl) return;
  const resolvedOp = op?.code ? op : findBestCodeOp(ws()?.getState());
  if (!resolvedOp?.code) {
    statusEl.hidden = false;
    statusEl.className = "st-ctx-status is-error";
    statusEl.textContent = "Aucun code Python associé à ce bloc pour appliquer un patch ciblé.";
    bar.hidden = false;
    return;
  }
  const sameTarget = ctxEditTarget && ctxEditTarget.blockId === blockId;
  if (!sameTarget) {
    ctxHistory = [];
    ctxUndoStack = [];
  }
  ctxEditTarget = { blockId, blockKind, label, target, op: resolvedOp };
  $("st-ctx-kind-badge").textContent = blockKind === "kpi" ? "KPI" : blockKind === "chart" ? "Graphique" : "Bloc";
  $("st-ctx-target-label").textContent = label;
  input.value = "";
  statusEl.hidden = true;
  statusEl.textContent = "";
  statusEl.className = "st-ctx-status";
  renderCtxThread();
  updateCtxUndoButton();
  chipsHost.replaceChildren();
  (CTX_SUGGESTIONS[blockKind] || CTX_SUGGESTIONS.block).forEach((text) => {
    chipsHost.append(el("button", {
      type: "button",
      class: "st-ctx-chip",
      text,
      onclick: () => {
        input.value = text;
        input.focus();
      },
    }));
  });
  bar.hidden = false;
  input.focus();
}

async function undoLastContextualPatch() {
  if (!ctxEditTarget || !ctxUndoStack.length || ctxPatchRunning) return;
  const prevOp = ctxUndoStack.pop();
  updateCtxUndoButton();
  const statusEl = $("st-ctx-status");
  try {
    const serializedSvg = applyCtxOpToUi(prevOp, ctxEditTarget.blockKind);
    ctxEditTarget = { ...ctxEditTarget, op: prevOp };
    ctxHistory.push({ role: "assistant", content: "↶ Version précédente restaurée." });
    renderCtxThread();
    try { await ws()?.saveLocalExecution({ ...prevOp, svg: serializedSvg }); } catch { /* non bloquant */ }
    renderCodeCellOutputs(prevOp);
    if (statusEl) {
      statusEl.hidden = false;
      statusEl.className = "st-ctx-status is-ok";
      statusEl.textContent = "↶ Modification annulée.";
    }
  } catch (err) {
    if (statusEl) {
      statusEl.hidden = false;
      statusEl.className = "st-ctx-status is-error";
      statusEl.textContent = err?.message || "Impossible de restaurer la version précédente.";
    }
  }
}

async function submitContextualPatch(event) {
  event?.preventDefault();
  if (!ctxEditTarget || ctxPatchRunning) return;
  const input = $("st-ctx-input");
  const submitBtn = $("st-ctx-submit");
  const statusEl = $("st-ctx-status");
  const instruction = (input?.value || "").trim();
  if (!instruction) {
    input?.focus();
    return;
  }
  ctxPatchRunning = true;
  if (submitBtn) { submitBtn.disabled = true; submitBtn.textContent = "Patch…"; }
  statusEl.hidden = false;
  statusEl.className = "st-ctx-status";
  statusEl.textContent = "Analyse et préparation du patch…";

  ctxHistory.push({ role: "user", content: instruction });
  renderCtxThread();
  if (input) input.value = "";

  try {
    const { blockId, blockKind, target, op } = ctxEditTarget;
    const currentCode = ($("st-agent-code-input")?.value && currentCodeOp?.operation_id === op.operation_id)
      ? $("st-agent-code-input").value
      : op.code;
    const schemaContext = buildCtxSchemaContext(ws()?.getState());
    const cleanHistory = ctxHistory
      .filter((m) => !m.isError)
      .slice(0, -1)
      .slice(-10)
      .map(({ role, content }) => ({ role, content }));

    let patch = await ws()?.patchBlock({
      block_id: blockId,
      block_kind: blockKind,
      instruction,
      current_code: currentCode,
      target,
      history: cleanHistory,
      schema_context: schemaContext,
      previous_error: "",
    });
    if (!patch?.patched_code) throw new Error("Aucun code patché reçu.");

    statusEl.textContent = "Exécution locale dans Pyodide…";
    let result = await ws()?.runLocalPython(patch.patched_code, {
      parameters: op.parameters || {},
      filters: Array.isArray(op.filters) ? op.filters : [],
      timeoutMs: 60_000,
    });

    // Auto-réparation : 1 tentative automatique si Pyodide rejette le code généré
    let autoRepaired = false;
    if (!result || result.status !== "succeeded") {
      const firstError = result?.error?.message || "Erreur d’exécution Pyodide.";
      statusEl.textContent = "Erreur détectée, auto-correction en cours…";
      patch = await ws()?.patchBlock({
        block_id: blockId,
        block_kind: blockKind,
        instruction,
        current_code: patch.patched_code,
        target,
        history: cleanHistory,
        schema_context: schemaContext,
        previous_error: firstError,
      });
      if (!patch?.patched_code) throw new Error(firstError);
      result = await ws()?.runLocalPython(patch.patched_code, {
        parameters: op.parameters || {},
        filters: Array.isArray(op.filters) ? op.filters : [],
        timeoutMs: 60_000,
      });
      if (!result || result.status !== "succeeded") {
        throw new Error(result?.error?.message || firstError);
      }
      autoRepaired = true;
    }

    // Save previous op for 1-click Undo
    ctxUndoStack.push({ ...op, code: currentCode });
    if (ctxUndoStack.length > 15) ctxUndoStack.shift();
    updateCtxUndoButton();

    const executedAt = new Date().toISOString();
    const updatedOp = {
      ...result,
      operation_id: op.operation_id || result.operation_id || crypto.randomUUID(),
      local_dashboard: Boolean(op.local_dashboard),
      status: "succeeded",
      executed_at: executedAt,
      source: "contextual_patch",
    };

    const prevChartCount = (ws()?.usableChartsFrom([op]) || []).length;
    const serializedSvg = applyCtxOpToUi(updatedOp, blockKind, prevChartCount);
    ctxEditTarget = { ...ctxEditTarget, op: updatedOp };

    let savedAt = "";
    try {
      const saved = await ws()?.saveLocalExecution({ ...updatedOp, svg: serializedSvg });
      savedAt = saved?.executed_at || executedAt;
    } catch { /* non bloquant */ }
    renderCodeCellOutputs(updatedOp, { savedAt });

    const summaryMsg = patch.summary || "Modification appliquée et vérifiée dans Pyodide.";
    ctxHistory.push({
      role: "assistant",
      content: autoRepaired ? `✓ ${summaryMsg} (auto-corrigé)` : `✓ ${summaryMsg}`,
    });
    renderCtxThread();

    statusEl.className = "st-ctx-status is-ok";
    statusEl.textContent = autoRepaired
      ? "✓ Modifié (auto-corrigé) · continue à affiner ci-dessus."
      : "✓ Modifié · tu peux enchaîner une autre retouche.";
  } catch (err) {
    const msg = err?.message || "Impossible d’appliquer la modification.";
    ctxHistory.push({ role: "assistant", content: `Erreur : ${msg}`, isError: true });
    renderCtxThread();
    statusEl.className = "st-ctx-status is-error";
    statusEl.textContent = msg;
  } finally {
    ctxPatchRunning = false;
    if (submitBtn) { submitBtn.disabled = false; submitBtn.textContent = "Appliquer"; }
    input?.focus();
  }
}

$("st-ctx-form")?.addEventListener("submit", submitContextualPatch);
$("st-ctx-close")?.addEventListener("click", closeContextualEditor);
$("st-ctx-undo")?.addEventListener("click", undoLastContextualPatch);
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    if (!$("st-ctx-bar")?.hidden) closeContextualEditor();
    else if (agentProofExpanded) {
      agentProofExpanded = false;
      renderAgentView(ws()?.getState());
    }
  }
});

$("st-proof-edit-btn")?.addEventListener("click", () => {
  const state = ws()?.getState();
  const ops = (state?.response?.operations || []).filter((o) => o.status === "succeeded");
  const agentOps = ops.filter((o) => !o.local_dashboard);
  const activeCharts = ws()?.usableChartsFrom(agentOps.length ? agentOps : ops) || [];
  const chosen = activeCharts.length
    ? activeCharts[Math.min(agentProofSelectedIdx, activeCharts.length - 1)]
    : null;
  openContextualEditor({
    blockId: `chart-${agentProofSelectedIdx}`,
    blockKind: "chart",
    label: chosen?.spec?.title || "Graphique actif",
    target: chosen ? {
      title: chosen.spec.title || "",
      chart_type: chosen.spec.chart_type || "",
      x_label: chosen.spec.x_label || "",
      y_label: chosen.spec.y_label || "",
    } : {},
    op: chosen?.operation || findBestCodeOp(state),
  });
});

$("st-agent-code-edit-btn")?.addEventListener("click", () => {
  const state = ws()?.getState();
  openContextualEditor({
    blockId: currentCodeOp?.operation_id || "code-cell",
    blockKind: "block",
    label: "Cellule Python active",
    target: { language: currentCodeOp?.language || "python" },
    op: currentCodeOp || findBestCodeOp(state),
  });
});

$("st-proof-type-select")?.addEventListener("change", () => {
  agentProofTypeOverride = $("st-proof-type-select").value || "auto";
  renderAgentView(ws()?.getState());
});
$("st-proof-code-btn")?.addEventListener("click", () => {
  const codePanel = $("st-agent-code-panel");
  if (!codePanel) return;
  const toggleBtn = $("st-agent-code-toggle");
  const state = ws()?.getState();
  const ops = (state?.response?.operations || []).filter((o) => o.status === "succeeded");
  const agentOps = ops.filter((o) => !o.local_dashboard);
  const activeCharts = ws()?.usableChartsFrom(agentOps.length ? agentOps : ops) || [];
  const chosenOp = activeCharts.length
    ? activeCharts[Math.min(agentProofSelectedIdx, activeCharts.length - 1)]?.operation
    : null;
  const op = findBestCodeOp(state, chosenOp);

  // If the panel was hidden or collapsed, always open it and show the diagram's code
  if (codePanel.hidden || codePanel.classList.contains("is-collapsed")) {
    codePanel.hidden = false;
    codePanel.classList.remove("is-collapsed");
    if (toggleBtn) {
      toggleBtn.textContent = "Replier";
      toggleBtn.setAttribute("aria-expanded", "true");
    }
    if (op?.code) {
      loadCodeIntoEditor(op, { force: false });
    } else {
      $("st-agent-code-label").textContent = "Code Python";
      $("st-agent-code-meta").textContent = "indisponible";
      renderCodeCellOutputs(
        { status: "failed", error: { message: "Aucun code Python enregistré pour ce diagramme." } },
        { isError: true },
      );
    }
    codePanel.scrollIntoView({ behavior: "smooth", block: "nearest" });
    $("st-agent-code-input")?.focus();
    return;
  }

  // Already visible and open: collapse it
  codePanel.classList.add("is-collapsed");
  if (toggleBtn) {
    toggleBtn.textContent = "Déplier";
    toggleBtn.setAttribute("aria-expanded", "false");
  }
});
$("st-agent-code-toggle")?.addEventListener("click", () => {
  const codePanel = $("st-agent-code-panel");
  const toggleBtn = $("st-agent-code-toggle");
  if (!codePanel || !toggleBtn) return;
  const collapsed = codePanel.classList.toggle("is-collapsed");
  toggleBtn.textContent = collapsed ? "Déplier" : "Replier";
  toggleBtn.setAttribute("aria-expanded", String(!collapsed));
});
$("st-agent-code-run")?.addEventListener("click", () => void runEditedCodeInPyodide());
$("st-agent-code-reset")?.addEventListener("click", () => {
  const input = $("st-agent-code-input");
  if (!input) return;
  input.value = originalCodeText;
  syncCodeEditorVisuals();
  input.focus();
});
$("st-agent-code-input")?.addEventListener("input", syncCodeEditorVisuals);
$("st-agent-code-input")?.addEventListener("scroll", () => {
  const input = $("st-agent-code-input");
  const highlight = $("st-agent-code-highlight");
  const gutter = $("st-agent-code-gutter");
  if (!input) return;
  if (highlight) {
    highlight.scrollTop = input.scrollTop;
    highlight.scrollLeft = input.scrollLeft;
  }
  if (gutter) gutter.scrollTop = input.scrollTop;
});
$("st-agent-code-input")?.addEventListener("keydown", (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
    event.preventDefault();
    void runEditedCodeInPyodide();
    return;
  }
  if (event.key === "Tab") {
    event.preventDefault();
    const input = event.currentTarget;
    const start = input.selectionStart;
    const end = input.selectionEnd;
    input.value = input.value.slice(0, start) + "    " + input.value.slice(end);
    input.selectionStart = input.selectionEnd = start + 4;
    syncCodeEditorVisuals();
  }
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
  const code = $("st-agent-code-input")?.value || $("st-agent-code-pre")?.textContent || "";
  try {
    await navigator.clipboard.writeText(code);
    btn.textContent = "Copié ✓";
  } catch { btn.textContent = "Impossible"; }
  setTimeout(() => { btn.textContent = "Copier"; }, 1600);
});

function buildFullReportData() {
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
  const automaticInsights = [...document.querySelectorAll("#report-auto-insights .report-auto-insight")].map((node) => ({
    kind: node.querySelector(".report-auto-kind")?.textContent?.trim() || "Analyse automatique",
    title: node.querySelector("h3")?.textContent?.trim() || "",
    text: node.querySelector(".report-auto-fact")?.textContent?.trim() || "",
    fact: node.querySelector(".report-auto-fact")?.textContent?.trim() || "",
    hypothesis: node.querySelector(".report-auto-hypothesis")?.textContent?.trim() || "",
    takeaway: node.querySelector(".report-auto-takeaway")?.textContent?.trim() || "",
    certainty: node.dataset.certainty || "Constat descriptif; aucune causalité établie.",
  }));
  const ops = (state?.response?.operations || []).filter((o) => o && typeof o === "object");

  return {
    title: $("report-title")?.textContent?.trim() || "Rapport d’analyse",
    projectName: project?.name || "",
    datasetName: ds?.name || $("report-file")?.textContent?.trim() || "Dataset actif",
    versionId: ds?.version_id || "",
    sha256: ds?.sha256 || "",
    scope: $("report-scope")?.textContent?.trim() || "",
    kpis,
    automaticInsights,
    chartSvgs,
    summaryText: $("report-summary")?.textContent?.trim() || "",
    warnings,
    cleaningOperations: Array.isArray(ds?.operations) ? ds.operations : [],
    profileSummary: $("report-profile-summary")?.textContent?.trim() || "",
    profileColumns,
    profileColumnsDetailed,
    evidenceOperations: ops,
    charts: (Array.isArray(state?.reportChartSpecs) ? state.reportChartSpecs : []).map((spec) => ({
      title: String(spec.title || "Graphique"),
      chart_type: String(spec.chart_type || "bar"),
      x_label: String(spec.x_label || ""),
      y_label: String(spec.y_label || ""),
      points: (Array.isArray(spec.points) ? spec.points : []).slice(0, 24).map((point) => ({
        x: point?.x ?? point?.label ?? "Groupe",
        y: point?.y ?? point?.value ?? null,
      })),
    })),
  };
}

function buildFullReportHtml() {
  return buildStandaloneReportHtml(buildFullReportData());
}

window.__dcBuildFullReportHtml = buildFullReportHtml;

$("st-export-html-report")?.addEventListener("click", () => {
  const state = ws()?.getState();
  const ds = getActiveDataset(state);
  const html = buildFullReportHtml();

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

const reportRecipientKey = "dc-report-email-recipient";
const reportAutoSendKey = "dc-report-email-auto-send";
const reportRecipientInput = $("report-email-recipient");
const reportAutoSendInput = $("report-email-auto");
const reportEmailStatus = $("report-email-status");
const reportEmailSendButton = $("report-email-send");
try {
  if (reportRecipientInput) reportRecipientInput.value = localStorage.getItem(reportRecipientKey) || "";
  if (reportAutoSendInput) reportAutoSendInput.checked = localStorage.getItem(reportAutoSendKey) === "true";
} catch { /* Préférences de navigateur facultatives. */ }

reportRecipientInput?.addEventListener("input", () => {
  try { localStorage.setItem(reportRecipientKey, reportRecipientInput.value.trim()); } catch {}
});
reportAutoSendInput?.addEventListener("change", () => {
  try { localStorage.setItem(reportAutoSendKey, String(reportAutoSendInput.checked)); } catch {}
  if (reportEmailStatus) reportEmailStatus.textContent = reportAutoSendInput.checked
    ? "L’envoi automatique est activé pour les prochaines analyses initiales."
    : "L’envoi automatique est désactivé.";
});

async function sendFullReportEmail({ automatic = false } = {}) {
  if (automatic) document.querySelector(".report-email-panel")?.setAttribute("open", "");
  const recipient = (reportRecipientInput?.value || "").trim();
  if (!recipient) {
    if (reportEmailStatus) reportEmailStatus.textContent = "Renseigne d’abord l’adresse du destinataire.";
    if (!automatic) reportRecipientInput?.focus();
    return false;
  }
  const state = ws()?.getState();
  if (!state?.api || !state?.ref) {
    if (reportEmailStatus) reportEmailStatus.textContent = "Aucun dataset actif : le rapport ne peut pas être envoyé.";
    return false;
  }
  const originalLabel = reportEmailSendButton?.textContent || "Envoyer le rapport complet";
  if (!automatic && reportEmailSendButton) {
    reportEmailSendButton.disabled = true;
    reportEmailSendButton.textContent = "Envoi…";
  }
  if (reportEmailStatus) reportEmailStatus.textContent = automatic
    ? `Envoi automatique du rapport à ${recipient}…`
    : `Envoi du rapport complet à ${recipient}…`;
  try {
    const datasetName = getActiveDataset(state)?.name || $("report-file")?.textContent?.trim() || "Dataset actif";
    const title = $("report-title")?.textContent?.trim() || "Rapport d’analyse";
    const report = buildFullReportData();
    const html = buildStandaloneReportHtml(report);
    await state.api.sendReportEmail(state.ref, {
      recipient, dataset_name: datasetName, title, html,
      report: {
        project_name: report.projectName,
        dataset_name: report.datasetName,
        version_id: report.versionId,
        sha256: report.sha256,
        scope: report.scope,
        kpis: report.kpis,
        findings: report.automaticInsights,
        charts: report.charts,
        summary_text: report.summaryText,
        profile_summary: report.profileSummary,
        profile_columns: report.profileColumnsDetailed,
        warnings: report.warnings,
        cleaning_operations: report.cleaningOperations.map((operation) => ({
          kind: operation.kind, rows_before: operation.rows_before, rows_after: operation.rows_after,
          detail: operation.detail, reason: operation.reason,
        })),
      },
    });
    if (reportEmailStatus) reportEmailStatus.textContent = `Rapport complet envoyé à ${recipient}.`;
    return true;
  } catch (error) {
    if (reportEmailStatus) reportEmailStatus.textContent = `Échec de l’envoi : ${error?.message || "erreur SMTP"}`;
    return false;
  } finally {
    if (reportEmailSendButton) {
      reportEmailSendButton.disabled = false;
      reportEmailSendButton.textContent = originalLabel;
    }
  }
}

reportEmailSendButton?.addEventListener("click", () => void sendFullReportEmail());
window.__dcAutoSendFullReport = () => reportAutoSendInput?.checked
  ? sendFullReportEmail({ automatic: true })
  : Promise.resolve(false);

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

/* ---------- Étape 5 · Carnet d'analyse modulaire (blocs dynamiques) ---------- */
let notebookBlocks = [];
let notebookRefKey = "";
let notebookSaveTimer = null;

function setNotebookSaveStatus(label, badgeClass = "st-badge-lime") {
  const elStatus = $("st-nb-save-status");
  if (!elStatus) return;
  elStatus.textContent = label;
  elStatus.className = `st-badge ${badgeClass}`;
}

function makeNotebookBlock(type) {
  const id = (typeof crypto !== "undefined" && crypto.randomUUID)
    ? crypto.randomUUID()
    : `blk-${Date.now()}-${Math.random().toString(16).slice(2, 8)}`;
  if (type === "markdown") {
    return {
      block_id: id,
      block_type: "markdown",
      title: "Note d’analyse",
      show_code: false,
      payload: { content: "## Constats clés\n\n- Ajoutez vos observations ici…" },
    };
  }
  if (type === "python_chart") {
    return {
      block_id: id,
      block_type: "python_chart",
      title: "Graphique Python",
      show_code: true,
      payload: {
        code: "fig, ax = plt.subplots(figsize=(6, 3.4))\nnum = df.select_dtypes(include='number')\nif not num.empty:\n    num.iloc[:, 0].dropna().head(20).plot(kind='bar', ax=ax, color='#3B6E7D')\nax.set_title('Aperçu du dataset')\nresult = {'lignes': int(len(df))}",
        svg: "",
        code_sha256: "",
        output: "",
      },
    };
  }
  if (type === "kpi_card") {
    return {
      block_id: id,
      block_type: "kpi_card",
      title: "Indicateur clé",
      show_code: false,
      payload: { label: "Nombre de lignes", value: "", unit: "", detail: "Calculé localement", code: "kpis = [{'label': 'Lignes', 'value': int(len(df))}]" },
    };
  }
  return {
    block_id: id,
    block_type: "table",
    title: "Tableau de données",
    show_code: false,
    payload: {
      columns: [],
      rows: [],
      code: "result = df.head(10)",
    },
  };
}

async function persistNotebookNow() {
  clearTimeout(notebookSaveTimer);
  const state = ws()?.getState();
  if (!state?.ref || !state?.api) return;
  setNotebookSaveStatus("Enregistrement…", "st-badge-neutral");
  try {
    const clean = notebookBlocks.map((b) => ({
      block_id: b.block_id,
      block_type: b.block_type,
      title: b.title || "",
      payload: b.payload || {},
      show_code: Boolean(b.show_code),
    }));
    await ws().saveNotebook(clean);
    setNotebookSaveStatus("Sauvegardé · SQLite", "st-badge-lime");
  } catch (err) {
    setNotebookSaveStatus("Erreur de sauvegarde", "st-badge-warn");
    console.warn("Sauvegarde du carnet impossible :", err);
  }
}

function scheduleNotebookSave() {
  clearTimeout(notebookSaveTimer);
  setNotebookSaveStatus("Modifications…", "st-badge-warn");
  notebookSaveTimer = setTimeout(() => { void persistNotebookNow(); }, 600);
}

async function loadAndRenderNotebook(state) {
  const ds = getActiveDataset(state);
  const badge = $("st-nb-dataset-badge");
  if (badge) badge.textContent = ds ? `${ds.name} · ${shortVersion(ds.version_id)}` : "Aucun dataset";
  const key = shortRef(state?.ref);
  if (!key || !state?.api) {
    notebookBlocks = [];
    notebookRefKey = "";
    renderNotebookView();
    return;
  }
  if (key !== notebookRefKey) {
    notebookRefKey = key;
    setNotebookSaveStatus("Chargement…", "st-badge-neutral");
    try {
      const blocks = await ws().getNotebook();
      notebookBlocks = Array.isArray(blocks) ? blocks : [];
      setNotebookSaveStatus("Sauvegardé · SQLite", "st-badge-lime");
    } catch {
      notebookBlocks = [];
      setNotebookSaveStatus("Hors ligne", "st-badge-warn");
    }
  }
  renderNotebookView();
}

async function runNotebookBlock(idx, btn) {
  const block = notebookBlocks[idx];
  if (!block) return;
  const code = (block.payload?.code || "").trim();
  if (!code) return;
  const prevText = btn ? btn.textContent : "";
  if (btn) { btn.disabled = true; btn.textContent = "Exécution…"; }
  try {
    const res = await ws()?.runLocalPython(code, { timeoutMs: 60_000 });
    if (!res || res.status !== "succeeded") {
      block.payload = { ...block.payload, output: res?.error?.message || "Échec Python.", is_error: true };
    } else {
      const nextPayload = {
        ...block.payload,
        code_sha256: res.code_sha256 || "",
        executed_at: new Date().toISOString(),
        is_error: false,
        output: res.results?.output || "",
      };
      if (block.block_type === "python_chart") {
        const charts = ws()?.usableChartsFrom([res]) || [];
        if (charts.length) {
          const spec = charts[0].spec;
          if (spec.chart_type === "matplotlib" && spec.figure_svg) {
            nextPayload.svg = spec.figure_svg;
          } else {
            const temp = document.createElement("div");
            const svgNode = ws()?.renderChart(temp, spec);
            if (svgNode) nextPayload.svg = new XMLSerializer().serializeToString(svgNode);
          }
        }
      } else if (block.block_type === "kpi_card") {
        const k = (res.kpis || [])[0];
        if (k) {
          nextPayload.label = String(k.label || nextPayload.label || "KPI");
          nextPayload.value = k.value ?? "";
          nextPayload.unit = k.unit || "";
          nextPayload.detail = k.detail || "Calcul vérifié localement";
        }
      } else if (block.block_type === "table") {
        if (res.results?.columns && Array.isArray(res.results?.rows)) {
          nextPayload.columns = res.results.columns;
          nextPayload.rows = res.results.rows.slice(0, 50);
        }
      }
      block.payload = nextPayload;
    }
    scheduleNotebookSave();
    renderNotebookView();
  } catch (err) {
    block.payload = { ...block.payload, output: err?.message || "Erreur d’exécution.", is_error: true };
    renderNotebookView();
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = prevText || "▶ Exécuter"; }
  }
}

function renderNotebookView() {
  const host = $("st-nb-list");
  if (!host) return;
  host.replaceChildren();
  if (!notebookBlocks.length) {
    host.append(el("div", { class: "st-nb-empty" }, [
      el("p", { text: "Ce carnet est encore vide pour ce dataset." }),
      el("p", { text: "Ajoutez des blocs Markdown, Graphique Python, KPI ou Tableau — ou importez l’analyse active depuis l’onglet Agent." }),
    ]));
    return;
  }

  notebookBlocks.forEach((block, idx) => {
    const typeLabel = block.block_type === "markdown" ? "MARKDOWN"
      : block.block_type === "python_chart" ? "PYTHON CHART"
      : block.block_type === "kpi_card" ? "KPI CARD"
      : "TABLE";

    const titleInput = el("input", {
      class: "st-nb-title-input",
      value: block.title || "",
      placeholder: "Titre du bloc",
      "aria-label": "Titre du bloc",
      oninput: (e) => { block.title = e.target.value; scheduleNotebookSave(); },
    });

    const actions = el("div", { class: "st-nb-block-actions" }, [
      el("button", {
        type: "button", class: "st-btn st-btn-ghost st-btn-sm", text: "↑", title: "Monter",
        disabled: idx === 0,
        onclick: () => {
          [notebookBlocks[idx - 1], notebookBlocks[idx]] = [notebookBlocks[idx], notebookBlocks[idx - 1]];
          scheduleNotebookSave(); renderNotebookView();
        },
      }),
      el("button", {
        type: "button", class: "st-btn st-btn-ghost st-btn-sm", text: "↓", title: "Descendre",
        disabled: idx === notebookBlocks.length - 1,
        onclick: () => {
          [notebookBlocks[idx], notebookBlocks[idx + 1]] = [notebookBlocks[idx + 1], notebookBlocks[idx]];
          scheduleNotebookSave(); renderNotebookView();
        },
      }),
      el("button", {
        type: "button", class: "st-btn st-btn-ghost st-btn-sm", text: "Dupliquer",
        onclick: () => {
          const clone = {
            ...block,
            block_id: (typeof crypto !== "undefined" && crypto.randomUUID) ? crypto.randomUUID() : `blk-${Date.now()}`,
            title: `${block.title || "Bloc"} (copie)`,
            payload: JSON.parse(JSON.stringify(block.payload || {})),
          };
          notebookBlocks.splice(idx + 1, 0, clone);
          scheduleNotebookSave(); renderNotebookView();
        },
      }),
    ]);

    if (block.block_type !== "markdown") {
      actions.append(el("button", {
        type: "button",
        class: `st-btn st-btn-sm ${block.show_code ? "st-btn-secondary" : "st-btn-ghost"}`,
        text: block.show_code ? "Masquer code" : "</> Code",
        onclick: () => {
          block.show_code = !block.show_code;
          scheduleNotebookSave(); renderNotebookView();
        },
      }));
      const runBtn = el("button", {
        type: "button", class: "st-btn st-btn-primary st-btn-sm", text: "▶ Exécuter",
        onclick: (e) => void runNotebookBlock(idx, e.currentTarget),
      });
      actions.append(runBtn);
    }

    actions.append(el("button", {
      type: "button", class: "st-btn st-btn-danger st-btn-sm", text: "Supprimer",
      onclick: () => {
        notebookBlocks.splice(idx, 1);
        scheduleNotebookSave(); renderNotebookView();
      },
    }));

    const body = el("div", { class: "st-nb-block-body" });

    if (block.block_type === "markdown") {
      const preview = el("div", { class: "st-nb-md-preview" });
      const drawMd = (src) => {
        preview.replaceChildren();
        if (ws()?.renderMarkdown) ws().renderMarkdown(preview, src || "");
        else preview.textContent = src || "";
      };
      drawMd(block.payload?.content || "");
      const editor = el("textarea", {
        class: "st-nb-md-editor",
        placeholder: "Écrivez en Markdown…",
        oninput: (e) => {
          block.payload = { ...block.payload, content: e.target.value };
          drawMd(e.target.value);
          scheduleNotebookSave();
        },
      });
      editor.value = block.payload?.content || "";
      body.append(el("div", { class: "st-nb-md-split" }, [editor, preview]));
    } else if (block.block_type === "python_chart") {
      const canvas = el("div", { class: "st-nb-chart-canvas" });
      if (block.payload?.svg) {
        try {
          canvas.append(safeMatplotlibSvg(block.payload.svg));
        } catch {
          canvas.textContent = "Graphique SVG invalide ou bloqué par la politique de sécurité.";
        }
      } else {
        canvas.textContent = "Cliquez sur ▶ Exécuter pour générer le graphique localement.";
      }
      body.append(canvas);
    } else if (block.block_type === "kpi_card") {
      const preview = el("div", { class: "st-nb-kpi-preview" }, [
        el("span", { text: block.payload?.label || "Indicateur" }),
        el("strong", { text: block.payload?.value !== "" && block.payload?.value != null ? `${block.payload.value}${block.payload.unit ? ` ${block.payload.unit}` : ""}` : "—" }),
        el("small", { text: block.payload?.detail || "" }),
      ]);
      const fields = el("div", { class: "st-nb-kpi-grid" }, [
        el("input", { class: "st-input", value: block.payload?.label || "", placeholder: "Libellé", oninput: (e) => { block.payload = { ...block.payload, label: e.target.value }; scheduleNotebookSave(); } }),
        el("input", { class: "st-input", value: block.payload?.value ?? "", placeholder: "Valeur", oninput: (e) => { block.payload = { ...block.payload, value: e.target.value }; scheduleNotebookSave(); } }),
        el("input", { class: "st-input", value: block.payload?.unit || "", placeholder: "Unité", oninput: (e) => { block.payload = { ...block.payload, unit: e.target.value }; scheduleNotebookSave(); } }),
        el("input", { class: "st-input", value: block.payload?.detail || "", placeholder: "Détail", oninput: (e) => { block.payload = { ...block.payload, detail: e.target.value }; scheduleNotebookSave(); } }),
      ]);
      body.append(preview, fields);
    } else if (block.block_type === "table") {
      const wrap = el("div", { class: "st-nb-table-wrap" });
      const cols = Array.isArray(block.payload?.columns) ? block.payload.columns : [];
      const rows = Array.isArray(block.payload?.rows) ? block.payload.rows : [];
      if (cols.length) {
        const thead = el("thead", {}, [el("tr", {}, cols.map((c) => el("th", { text: String(c) })))]);
        const tbody = el("tbody", {}, rows.slice(0, 50).map((r) =>
          el("tr", {}, (Array.isArray(r) ? r : []).map((cell) => el("td", { text: cell == null ? "—" : String(cell) }))),
        ));
        wrap.append(el("table", {}, [thead, tbody]));
      } else {
        wrap.append(el("p", { style: "padding:14px;margin:0;color:var(--muted)", text: "Cliquez sur ▶ Exécuter (avec result = df.head(10)) pour peupler le tableau." }));
      }
      body.append(wrap);
    }

    if (block.block_type !== "markdown" && block.show_code) {
      const codeArea = el("textarea", {
        class: "st-nb-code-editor",
        spellcheck: "false",
        placeholder: "Code Python exécuté localement dans Pyodide…",
        oninput: (e) => {
          block.payload = { ...block.payload, code: e.target.value };
          scheduleNotebookSave();
        },
      });
      codeArea.value = block.payload?.code || "";
      body.append(codeArea);
    }
    if (block.payload?.output) {
      body.append(el("pre", {
        class: `st-code-output${block.payload.is_error ? " is-error" : ""}`,
        text: String(block.payload.output),
      }));
    }

    host.append(el("article", { class: "st-nb-block" }, [
      el("div", { class: "st-nb-block-head" }, [
        el("div", { class: "st-nb-block-left" }, [
          el("span", { class: "st-badge st-badge-neutral", text: typeLabel }),
          titleInput,
        ]),
        actions,
      ]),
      body,
    ]));
  });
}

document.querySelectorAll("[data-nb-add]").forEach((btn) => {
  btn.addEventListener("click", () => {
    const type = btn.dataset.nbAdd;
    if (!type) return;
    notebookBlocks.push(makeNotebookBlock(type));
    scheduleNotebookSave();
    renderNotebookView();
  });
});

$("st-nb-save-btn")?.addEventListener("click", () => void persistNotebookNow());

$("st-nb-import-agent")?.addEventListener("click", () => {
  const state = ws()?.getState();
  const answer = (state?.response?.answer || "").trim();
  const ops = (state?.response?.operations || []).filter((o) => o?.status === "succeeded");
  const codeOp = findBestCodeOp(state);
  let added = 0;

  if (answer) {
    const md = makeNotebookBlock("markdown");
    md.title = "Synthèse de l’agent";
    md.payload = { content: answer };
    notebookBlocks.push(md);
    added += 1;
  }
  const kpis = ops.flatMap((o) => o.kpis || []).filter((k) => k?.label).slice(0, 3);
  kpis.forEach((k) => {
    const kb = makeNotebookBlock("kpi_card");
    kb.title = String(k.label);
    kb.payload = {
      label: String(k.label),
      value: k.value ?? "",
      unit: k.unit || "",
      detail: k.detail || "Importé depuis Agent Studio",
      code: codeOp?.code || "",
    };
    notebookBlocks.push(kb);
    added += 1;
  });
  if (codeOp?.code) {
    const cb = makeNotebookBlock("python_chart");
    cb.title = "Figure de l’agent";
    cb.show_code = true;
    cb.payload = {
      code: codeOp.code,
      svg: lastRenderedProofSvg ? new XMLSerializer().serializeToString(lastRenderedProofSvg) : "",
      code_sha256: codeOp.code_sha256 || "",
      output: codeOp.results?.output || "",
    };
    notebookBlocks.push(cb);
    added += 1;
  }
  if (added > 0) {
    scheduleNotebookSave();
    renderNotebookView();
  }
});

// Initial view (do not overwrite persisted active nav before session restores)
setNav("projets", { persist: false });

/* ---------- Menus déroulants personnalisés topbar (Projet & Données) ---------- */
function parseDcSelectLabel(rawText) {
  const text = String(rawText || "").trim();
  if (text.endsWith(" · source")) {
    return { name: text.slice(0, -" · source".length), badge: "Source", badgeClass: "is-source" };
  }
  if (text.endsWith(" · nettoyée")) {
    return { name: text.slice(0, -" · nettoyée".length), badge: "Nettoyée", badgeClass: "is-cleaned" };
  }
  return { name: text, badge: "", badgeClass: "" };
}

function makeDcCheckSvg() {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 16 16");
  svg.setAttribute("fill", "none");
  svg.setAttribute("aria-hidden", "true");
  svg.classList.add("dc-select-check");
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", "M3.2 8.4L6.4 11.6L12.8 4.8");
  path.setAttribute("stroke", "currentColor");
  path.setAttribute("stroke-width", "2");
  path.setAttribute("stroke-linecap", "round");
  path.setAttribute("stroke-linejoin", "round");
  svg.append(path);
  return svg;
}

const dcOpenSelectClosers = new Set();

function closeAllDcSelects(exceptClose = null) {
  dcOpenSelectClosers.forEach((closeFn) => {
    if (closeFn !== exceptClose) closeFn();
  });
}

function enhanceTopbarSelect(selectId) {
  const select = $(selectId);
  const wrap = select?.closest(".st-pill-select-wrap");
  if (!select || !wrap || wrap.dataset.dcEnhanced === "1") return;

  wrap.dataset.dcEnhanced = "1";
  wrap.classList.add("has-dc-menu");

  const triggerText = document.createElement("span");
  triggerText.className = "dc-select-trigger-text";

  const triggerBadge = document.createElement("span");
  triggerBadge.className = "dc-select-badge";
  triggerBadge.hidden = true;

  const trigger = document.createElement("button");
  trigger.type = "button";
  trigger.className = "dc-select-trigger";
  trigger.setAttribute("aria-haspopup", "listbox");
  trigger.setAttribute("aria-expanded", "false");
  trigger.append(triggerText, triggerBadge);

  const menu = document.createElement("div");
  menu.className = "dc-select-menu";
  menu.setAttribute("role", "listbox");
  menu.hidden = true;

  select.after(trigger);
  wrap.append(menu);

  const closeMenu = () => {
    menu.hidden = true;
    wrap.classList.remove("is-open");
    trigger.setAttribute("aria-expanded", "false");
  };
  dcOpenSelectClosers.add(closeMenu);

  const sync = () => {
    const options = Array.from(select.options);
    const selectedOpt = select.selectedOptions?.[0]
      || options.find((o) => o.value === select.value)
      || options[0]
      || null;

    const parsedSelected = parseDcSelectLabel(selectedOpt?.textContent || "");
    triggerText.textContent = parsedSelected.name || "Sélectionner";
    trigger.title = selectedOpt?.textContent?.trim() || "";
    if (parsedSelected.badge) {
      triggerBadge.textContent = parsedSelected.badge;
      triggerBadge.className = `dc-select-badge ${parsedSelected.badgeClass}`;
      triggerBadge.hidden = false;
    } else {
      triggerBadge.hidden = true;
    }

    menu.replaceChildren();
    const realOptions = options.filter((o) => o.value !== "" || options.length === 1);
    if (!realOptions.length) {
      const empty = document.createElement("div");
      empty.className = "dc-select-empty";
      empty.textContent = "Aucun élément disponible";
      menu.append(empty);
      return;
    }

    realOptions.forEach((opt) => {
      const isSelected = opt.value === select.value;
      const parsed = parseDcSelectLabel(opt.textContent || "");
      const item = document.createElement("button");
      item.type = "button";
      item.className = `dc-select-item${isSelected ? " is-selected" : ""}`;
      item.setAttribute("role", "option");
      item.setAttribute("aria-selected", String(isSelected));
      item.disabled = opt.disabled;

      const main = document.createElement("span");
      main.className = "dc-select-item-main";

      const name = document.createElement("span");
      name.className = "dc-select-item-name";
      name.textContent = parsed.name || opt.value;
      name.title = opt.textContent?.trim() || "";
      main.append(name);

      if (parsed.badge) {
        const badge = document.createElement("span");
        badge.className = `dc-select-badge ${parsed.badgeClass}`;
        badge.textContent = parsed.badge;
        main.append(badge);
      }

      item.append(main);
      if (isSelected) item.append(makeDcCheckSvg());

      item.addEventListener("click", (event) => {
        event.stopPropagation();
        const changed = select.value !== opt.value;
        select.value = opt.value;
        closeMenu();
        sync();
        if (changed) {
          select.dispatchEvent(new Event("change", { bubbles: true }));
        }
        trigger.focus();
      });

      menu.append(item);
    });
  };

  const toggleMenu = (event) => {
    if (menu.contains(event.target)) return;
    event.preventDefault();
    event.stopPropagation();
    const willOpen = menu.hidden;
    closeAllDcSelects(closeMenu);
    if (willOpen) {
      sync();
      menu.hidden = false;
      wrap.classList.add("is-open");
      trigger.setAttribute("aria-expanded", "true");
    } else {
      closeMenu();
    }
  };

  wrap.addEventListener("click", toggleMenu);
  select.addEventListener("change", sync);
  trigger.addEventListener("keydown", (event) => {
    if (event.key === "ArrowDown" && menu.hidden) {
      toggleMenu(event);
      menu.querySelector(".dc-select-item:not(:disabled)")?.focus();
    }
  });
  menu.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      event.preventDefault();
      closeMenu();
      trigger.focus();
      return;
    }
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      const items = Array.from(menu.querySelectorAll(".dc-select-item:not(:disabled)"));
      if (!items.length) return;
      event.preventDefault();
      const idx = items.indexOf(document.activeElement);
      const next = event.key === "ArrowDown"
        ? (idx + 1) % items.length
        : (idx - 1 + items.length) % items.length;
      items[next]?.focus();
    }
  });

  const observer = new MutationObserver(sync);
  observer.observe(select, {
    childList: true,
    subtree: true,
    attributes: true,
    attributeFilter: ["selected", "disabled", "value"],
  });

  sync();
}

document.addEventListener("click", () => closeAllDcSelects());
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") closeAllDcSelects();
});

enhanceTopbarSelect("project-select");
enhanceTopbarSelect("dataset-select");
