import { WorkspaceApiClient } from "./api_client.js?v=20261226-st23";
import { createWorkspaceRuntime } from "./workspace_runtime.js?v=20261227-9";
import { normalizeChartSpec, renderChart } from "../visualization/chart_renderer.js?v=20261227-7";
import { buildDashboardChartCodes, buildDashboardCode, createDashboardConfig, inferDashboardColumns } from "./dashboard_analysis.js?v=20261227-mpl6";
import { renderMarkdown } from "./utils/markdown.js?v=20261225-st12";
import { parseCsvText, formatReadingNumber, getDatasetType } from "./utils/csv_parse.js?v=20261225-st12";
import {
  dashboardRefKey,
  dashboardCacheKey,
  activeDatasetKey,
  saveActiveThreadId,
  loadActiveThreadId,
} from "./utils/storage_keys.js?v=20261225-st12";

const $ = (id) => document.getElementById(id);
const state = { api: null, token: "", projects: [], datasets: [], ref: null,
  file: null, runtime: null, inspection: null, response: null, history: [], busy: false,
  standaloneQuality: false, sheetName: "", headerRow: 1, dashboardConfig: null, contextEpoch: 0,
  explorer: null, threadId: null, threads: [] };
const root = $("dc-v3");
let threadTransitionId = 0;

function usableChartsFrom(operations) {
  const allowed = new Set(["bar", "hbar", "line", "scatter", "histogram", "area", "pie", "donut", "matplotlib"]);
  return (Array.isArray(operations) ? operations : []).flatMap((operation) => {
    const charts = Array.isArray(operation?.charts) ? operation.charts : [];
    return charts.map(normalizeChartSpec).filter((spec) => {
      if (!spec || !allowed.has(spec.chart_type)) return false;
      if (spec.chart_type === "matplotlib") return Boolean(spec.figure_svg);
      if (!Array.isArray(spec.points) || !spec.points.length) return false;
      if (!spec.points.every((point) => Number.isFinite(Number(point?.y)))) return false;
      return spec.chart_type !== "pie" && spec.chart_type !== "donut"
        || (spec.points.every((point) => Number(point.y) >= 0) && spec.points.some((point) => Number(point.y) > 0));
    }).map((spec) => ({ operation, spec }));
  });
}
function usableChartCount(operations) {
  return new Set(usableChartsFrom(operations).map(({ spec }) =>
    `${spec.chart_type}:${spec.title.trim().toLocaleLowerCase("fr")}`)).size;
}

function text(id, value) { $(id).textContent = value == null ? "" : String(value); }
function error(message = "") { const node = $("error"); node.textContent = message; node.hidden = !message; }
function workspaceStatus(message = "") {
  const node = $("workspace-status");
  node.textContent = message;
  node.hidden = !message;
}
function kpiIdentity(kpi) {
  if (kpi?.aggregation && kpi.metric_column !== undefined) return `${kpi.aggregation}:${kpi.metric_column}`;
  const label = String(kpi?.label || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "")
    .toLocaleLowerCase("fr").replace(/[^a-z0-9]+/g, " ").trim();
  if (/(nombre|total|count|volume|nb).*(ligne|row|commande|order)/.test(label)) return "count:__rows__";
  return label;
}
function setTheme(theme, persist = true) {
  const next = theme === "dark" ? "dark" : "light";
  root.dataset.theme = next;
  document.documentElement.dataset.theme = next;
  const label = $("st-theme-label");
  if (label) label.textContent = next === "dark" ? "Clair" : "Sombre";
  else if ($("theme-button")) $("theme-button").textContent = next === "dark" ? "Clair" : "Sombre";
  if (persist) try { localStorage.setItem("dc-theme", next); } catch { /* facultatif */ }
  document.dispatchEvent(new CustomEvent("dc:theme", { detail: { theme: next } }));
}
try {
  const savedTheme = localStorage.getItem("dc-theme");
  const initialTheme = savedTheme || (window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  setTheme(initialTheme, false);
} catch { setTheme("light", false); }

function emitDc(name, detail = {}) {
  document.dispatchEvent(new CustomEvent(name, { detail }));
}
function emitState() { emitDc("dc:state", { state }); }

function showView(view) {
  root.dataset.view = view;
  const processing = $("processing");
  if (processing) processing.hidden = view !== "processing";
  if (view !== "dashboard") closeDrawer();
  emitDc("dc:show-view", { view });
  window.scrollTo({ top: 0, behavior: "instant" });
}
function closeDrawer() { $("drawer").hidden = true; $("open-drawer").setAttribute("aria-expanded", "false"); }
function openDrawer() {
  if (root.dataset.stitchActive === "agent") return;
  $("drawer").hidden = false;
  $("open-drawer").setAttribute("aria-expanded", "true");
  $("drawer-input").focus();
}
function getRef() { return state.ref; }
function resetSourceView() {
  workspaceStatus("");
  state.contextEpoch += 1;
  state.busy = false;
  state.runtime?.close(); state.runtime = null;
  state.file = null; state.sheetName = ""; state.headerRow = 1;
  state.history = []; state.pending = ""; state.response = null; state.inspection = null;
  state.dashboardConfig = null; state.lastRef = ""; state.threadId = null; state.threads = [];
  $("file-input").value = ""; $("header-row").value = "1";
  $("sheet-picker").hidden = true; $("header-row-picker").hidden = true;
  $("attachment").hidden = true; $("home-input").value = ""; $("drawer-input").value = "";
  $("home-send").disabled = !state.api; $("drawer-send").disabled = !state.api;
  $("home-form").removeAttribute("aria-busy"); $("drawer-form").removeAttribute("aria-busy");
  error(""); syncThreads(); showView("chat");
}

const UI_LANG = {
  fr: {
    langBtn: "EN",
    langAria: "Switch interface to English",
    you: "Vous",
    thinking: "DataCoach prépare sa réponse…",
    copy: "Copier",
    copied: "Copié",
    copyFail: "Indisponible",
    homePlaceholder: "Posez votre question ou demandez un graphique (ex. « Montre un graphique par catégorie »)…",
    drawerPlaceholder: "Interroger les résultats ou demander un graphique…",
    attach: "Joindre un fichier",
    send: "Envoyer",
    backChat: "Conversation",
    drawerTips: "Entrée pour envoyer · Maj + Entrée pour aller à la ligne",
    drawerContext: "Dataset actif · calculs locaux",
    starterLabel: "Pour commencer",
    welcomeSub: "Joignez un fichier ou posez une question sur un dataset. Demandez des graphiques directement dans le chat.",
    newAnalysis: "Nouvelle analyse",
    themeDark: "Thème sombre",
    themeLight: "Thème clair",
    disclaimer: "Les calculs Python et SQL s’exécutent localement. Les questions et agrégats utiles sont envoyés à Gemini.",
    starters: [
      { label: "Première lecture", prompt: "Fais une première lecture de ce dataset et résume les tendances principales." },
      { label: "Créer un graphique", prompt: "Crée un graphique clair des principales tendances et explique ce qu’il montre." },
      { label: "Vérifier les anomalies", prompt: "Repère les anomalies et explique leur impact sur les indicateurs." },
      { label: "Comparer les résultats", prompt: "Compare les résultats selon les principales catégories disponibles." }
    ]
  },
  en: {
    langBtn: "FR",
    langAria: "Passer l’interface en français",
    you: "You",
    thinking: "DataCoach is thinking…",
    copy: "Copy",
    copied: "Copied",
    copyFail: "Unavailable",
    homePlaceholder: "Ask anything or request a chart (e.g. “Show a bar chart by category”)…",
    drawerPlaceholder: "Ask a follow-up or request a chart…",
    attach: "Attach file",
    send: "Send",
    backChat: "Chat",
    drawerTips: "Enter to send · Shift + Enter for a new line",
    drawerContext: "Active dataset · local compute",
    starterLabel: "Get started",
    welcomeSub: "Attach a file or ask a question about any dataset. Request interactive charts directly in the chat.",
    newAnalysis: "New analysis",
    themeDark: "Dark theme",
    themeLight: "Light theme",
    disclaimer: "Python and SQL run locally in your browser. Questions and relevant aggregates are sent to Gemini.",
    starters: [
      { label: "First overview", prompt: "Give me a clear overview of this dataset and summarize the main trends in English." },
      { label: "Create a chart", prompt: "Create a clear chart of the main trends and explain what it shows in English." },
      { label: "Check anomalies", prompt: "Identify anomalies or missing values and explain their impact on key metrics in English." },
      { label: "Compare categories", prompt: "Compare results across the main categories and show a chart in English." }
    ]
  }
};
let uiLang = "fr";
try { if (localStorage.getItem("dc-lang") === "en") uiLang = "en"; } catch {}
const uiText = (key) => (UI_LANG[uiLang] || UI_LANG.fr)[key];

function applyUiLanguage() {
  document.documentElement.lang = uiLang;
  const langBtn = $("lang-toggle");
  if (langBtn) { langBtn.textContent = uiText("langBtn"); langBtn.setAttribute("aria-label", uiText("langAria")); }
  const setLabelKeepIcon = (node, label) => {
    if (!node) return;
    const span = node.querySelector("span");
    if (span) span.textContent = label;
    else if (!node.querySelector("svg")) node.textContent = label;
    else node.setAttribute("aria-label", label);
  };
  if ($("home-input")) $("home-input").placeholder = uiText("homePlaceholder");
  if ($("drawer-input")) $("drawer-input").placeholder = uiText("drawerPlaceholder");
  setLabelKeepIcon($("attach"), uiText("attach"));
  setLabelKeepIcon($("home-send"), uiText("send"));
  setLabelKeepIcon($("drawer-send"), uiText("send"));
  if ($("back-chat")) {
    const label = uiLang === "en" ? "Ask a question" : "Poser une question";
    setLabelKeepIcon($("back-chat"), label);
  }
  if ($("drawer-tips")) $("drawer-tips").textContent = uiText("drawerTips");
  if ($("drawer-context-detail")) $("drawer-context-detail").textContent = uiText("drawerContext");
  if ($("starter-label")) $("starter-label").textContent = uiText("starterLabel");
  if ($("new-analysis")) $("new-analysis").textContent = uiText("newAnalysis");
  const disclaimer = document.querySelector(".v3-disclaimer");
  if (disclaimer) disclaimer.textContent = uiText("disclaimer");
  const welcomeSub = document.querySelector("#welcome > p");
  if (welcomeSub) welcomeSub.textContent = uiText("welcomeSub");
  const themeBtn = $("theme-button");
  if (themeBtn) {
    const label = $("st-theme-label");
    const text = $("dc-v3").dataset.theme === "dark" ? "Clair" : "Sombre";
    if (label) label.textContent = text;
    else themeBtn.textContent = text;
  }
  const chips = $("starter-questions")?.querySelectorAll("button[data-prompt]");
  if (chips && uiLang === "en") {
    uiText("starters").forEach((item, index) => {
      if (!chips[index]) return;
      chips[index].textContent = item.label;
      chips[index].dataset.prompt = item.prompt;
    });
  }
}

function extractMessageCharts(response) {
  const specs = [];
  for (const op of response?.operations || []) {
    if (op?.status !== "succeeded") continue;
    for (const raw of op.charts || []) {
      const normalized = normalizeChartSpec(raw);
      if (normalized && (normalized.points?.length || normalized.figure_svg)) specs.push(normalized);
      if (specs.length >= 4) return specs;
    }
  }
  return specs;
}

function extractMessageKpis(response) {
  const out = [];
  const seen = new Set();
  for (const op of response?.operations || []) {
    if (op?.status !== "succeeded") continue;
    for (const kpi of op.kpis || []) {
      if (!kpi || typeof kpi.label !== "string" || !kpi.label.trim()) continue;
      const key = kpi.label.trim().toLowerCase();
      if (seen.has(key)) continue;
      seen.add(key);
      out.push(kpi);
      if (out.length >= 4) return out;
    }
  }
  return out;
}

function addMessage(container, role, content, model = "", extras = {}) {
  const isUser = role === "user";
  const row = document.createElement("article");
  row.className = `v5-message-row ${isUser ? "user" : "bot"}${extras.pending ? " dc-typing-row" : ""}`;
  if (!isUser) {
    const avatar = document.createElement("span");
    avatar.className = "v5-message-avatar dc-chat-avatar";
    avatar.setAttribute("aria-hidden", "true");
    avatar.textContent = "D";
    row.append(avatar);
  }
  const bubble = document.createElement("div"); bubble.className = "v5-message-body";
  const label = document.createElement("strong"); label.className = "v5-message-label";
  label.textContent = isUser ? uiText("you") : model ? `DataCoach · ${model}` : "DataCoach";
  const contentBox = document.createElement("div"); contentBox.className = "v5-message-content";
  if (extras.pending) {
    const typing = document.createElement("div");
    typing.className = "dc-typing-bubble";
    const dots = document.createElement("span");
    dots.className = "dc-typing-dots";
    dots.append(document.createElement("i"), document.createElement("i"), document.createElement("i"));
    const statusText = document.createElement("span");
    statusText.textContent = content || uiText("thinking");
    typing.append(dots, statusText);
    bubble.append(label, typing);
  } else {
    const message = document.createElement("div"); message.className = "v5-message-text";
    renderMarkdown(message, content);
    bubble.append(label, message);
    if (!isUser && extras.kpis?.length) {
      const kpiStrip = document.createElement("div");
      kpiStrip.className = "dc-chat-kpis";
      for (const kpi of extras.kpis) {
        const chip = document.createElement("div");
        chip.className = "dc-chat-kpi";
        const kLabel = document.createElement("span");
        kLabel.textContent = kpi.label;
        const kVal = document.createElement("strong");
        const numVal = Number(kpi.value);
        const formatted = (kpi.value != null && kpi.value !== "" && Number.isFinite(numVal))
          ? new Intl.NumberFormat(uiLang === "en" ? "en-US" : "fr-FR", { maximumFractionDigits: 2 }).format(numVal)
          : String(kpi.value ?? "—");
        kVal.textContent = formatted + (kpi.unit ? ` ${kpi.unit}` : "");
        chip.append(kLabel, kVal);
        kpiStrip.append(chip);
      }
      bubble.append(kpiStrip);
    }
    if (!isUser && extras.charts?.length) {
      const openBtn = document.createElement("button");
      openBtn.type = "button";
      openBtn.className = "st-chat-chart-link";
      openBtn.textContent = extras.charts.length > 1
        ? `📊 Voir les ${extras.charts.length} diagrammes interactifs →`
        : `📊 Voir le diagramme : ${extras.charts[0].title || "Visualisation"} →`;
      openBtn.addEventListener("click", () => emitDc("dc:open-visual", { chart: extras.charts[0], messageId: extras.messageId || "", operations: extras.operations || [] }));
      bubble.append(openBtn);
    }
    if (!isUser) {
      const footer = document.createElement("div");
      footer.className = "dc-msg-footer";
      const copyBtn = document.createElement("button");
      copyBtn.type = "button";
      copyBtn.className = "dc-copy-btn";
      copyBtn.textContent = uiText("copy");
      copyBtn.addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(String(content || ""));
          copyBtn.textContent = uiText("copied");
        } catch { copyBtn.textContent = uiText("copyFail"); }
        setTimeout(() => { copyBtn.textContent = uiText("copy"); }, 1600);
      });
      footer.append(copyBtn);
      bubble.append(footer);
    }
  }
  contentBox.append(bubble); row.append(contentBox); container.append(row);
}
function syncThreads() {
  for (const container of [$("full-thread"), $("drawer-thread")]) {
    if (!container) continue;
    container.replaceChildren();
    for (const item of state.history) {
      addMessage(container, item.role, item.content, item.model || "", {
        charts: item.charts,
        kpis: item.kpis,
        operations: item.operations,
        messageId: item.message_id || "",
      });
    }
    if (state.pending) addMessage(container, "assistant", state.pending, "", { pending: true });
    container.scrollTop = container.scrollHeight;
  }
  const empty = $("st-agent-empty-state");
  if (empty) {
    empty.hidden = state.history.length > 0 || Boolean(state.pending);
    if (!empty.hidden && $("full-thread")) $("full-thread").append(empty);
  }
  if ($("full-thread")) $("full-thread").hidden = false;
  if ($("welcome")) $("welcome").hidden = state.history.length > 0 || Boolean(state.pending);
  emitState();
}

function setProcessingStep(step) {
  const order = ["upload", "inspect", "runtime", "agent"];
  for (const item of $("processing-steps").querySelectorAll("li[data-step]")) {
    const index = order.indexOf(item.dataset.step), target = order.indexOf(step);
    item.classList.toggle("ok1", index < target);
    item.classList.toggle("run", index === target);
  }
  emitDc("dc:processing-step", { step });
}
function getDatasetName() {
  return state.file?.name || state.datasets.find((item) => item.ref.dataset_id === state.ref?.dataset_id
    && item.ref.version_id === state.ref?.version_id)?.name || "Dataset";
}
function activeFilterContext() {
  return (Array.isArray(state.dashboardConfig?.filters) ? state.dashboardConfig.filters : [])
    .filter((filter) => filter && typeof filter.column === "string" && filter.column.length <= 200)
    .slice(0, 10);
}
function formatFilterContext(filters) {
  return filters.map((filter) => `${filter.column} ${filter.operator || "est"} ${JSON.stringify(filter.value)}`).join(" · ");
}
function updateSourcePicker() {
  const chosen = state.datasets.find((item) => item.ref.dataset_id === state.ref?.dataset_id && item.ref.version_id === state.ref?.version_id);
  $("dataset-select").value = chosen ? `${chosen.ref.dataset_id}:${chosen.ref.version_id}` : "";
}
function currentRefFromSelect() {
  return state.datasets.find(({ ref }) => `${ref.dataset_id}:${ref.version_id}` === $("dataset-select").value)?.ref || null;
}
function applyDashboardTab(tabName) {
  const tabs = [...document.querySelectorAll(".v3-tabs [data-tab]")];
  if (!tabs.some((tab) => tab.dataset.tab === tabName)) tabName = "overview";
  for (const tab of tabs) {
    tab.hidden = false;
    if (tab.dataset.tab === tabName) tab.setAttribute("aria-current", "page");
    else tab.removeAttribute("aria-current");
  }
  if (tabName === "quality") void loadDatasetExplorer();
  emitDc("dc:tab", { tab: tabName });
}
async function loadDatasetExplorer() {
  if (!state.api || !state.ref) return;
  const refKey = dashboardRefKey(state.ref);
  if (state.explorer?.refKey === refKey) { renderDatasetExplorer(); return; }
  text("dataset-explorer-status", "Chargement des données…");
  try {
    const csv = await state.api.getDatasetCsv(state.ref);
    if (dashboardRefKey(state.ref) !== refKey) return;
    const parsed = parseCsvText(csv);
    $("dataset-explorer-search").value = "";
    state.explorer = { ...parsed, refKey, page: 0, query: "" };
    renderDatasetExplorer();
    emitDc("dc:explorer-loaded", { explorer: state.explorer });
  } catch (failure) { text("dataset-explorer-status", failure.message || "Impossible de charger les données."); }
}
function renderDatasetExplorer() {
  const data = state.explorer; if (!data) return;
  data.query = $("dataset-explorer-search").value.trim().toLocaleLowerCase("fr");
  const matches = data.rows.filter((row) => !data.query || data.headers.some((column) => String(row[column] ?? "").toLocaleLowerCase("fr").includes(data.query)));
  const pageSize = Number($("dataset-explorer-page-size").value) || 25;
  const pageCount = Math.max(1, Math.ceil(matches.length / pageSize)); data.page = Math.min(data.page, pageCount - 1);
  const visibleColumns = data.headers.slice(0, 20);
  const head = $("dataset-explorer-head"); head.replaceChildren();
  const heading = document.createElement("tr");
  for (const column of visibleColumns) { const th = document.createElement("th"); th.textContent = column; heading.append(th); }
  head.append(heading);
  const body = $("dataset-explorer-body"); body.replaceChildren();
  for (const row of matches.slice(data.page * pageSize, (data.page + 1) * pageSize)) {
    const tr = document.createElement("tr");
    for (const column of visibleColumns) { const td = document.createElement("td"); td.textContent = String(row[column] ?? ""); tr.append(td); }
    body.append(tr);
  }
  text("dataset-explorer-status", `${new Intl.NumberFormat("fr-FR").format(matches.length)} ligne(s) affichable(s) · ${data.headers.length} colonne(s)${data.headers.length > 20 ? " · 20 premières colonnes visibles" : ""}`);
  text("dataset-explorer-page-label", `Page ${data.page + 1} / ${pageCount}`);
  $("dataset-explorer-prev").disabled = data.page === 0; $("dataset-explorer-next").disabled = data.page >= pageCount - 1;
}
function saveDashboardTab(tabName) {
  if (!state.ref) return;
  try {
    const cacheKey = dashboardCacheKey(state.ref);
    const saved = JSON.parse(localStorage.getItem(cacheKey) || "{}");
    localStorage.setItem(cacheKey, JSON.stringify({ ...saved, ref: state.ref, activePanel: tabName }));
  } catch { /* le tableau de bord reste disponible sans stockage navigateur */ }
}

async function refreshDatasets(preferred = "") {
  const projectId = $("project-select").value;
  const rows = projectId ? await state.api.listDatasets(projectId) : [];
  if ($("project-select").value !== projectId) return;
  state.datasets = rows.map((dataset) => ({ ...dataset, ref: {
    project_id: projectId, dataset_id: dataset.dataset_id, version_id: dataset.version_id,
  } }));
  const select = $("dataset-select"); select.replaceChildren(new Option("Sélectionner un dataset", ""));
  for (const item of state.datasets) {
    const kind = item.version_kind === "prepared" ? "préparée" : "source";
    const parent = item.parent_version_id ? ` · parent ${item.parent_version_id.slice(0, 8)}` : "";
    const sheet = item.sheet_name ? ` · feuille ${item.sheet_name}` : "";
    select.add(new Option(`${item.name || item.dataset_id} · ${kind}${sheet}${parent}`,
      `${item.ref.dataset_id}:${item.ref.version_id}`));
  }
  if (preferred) select.value = preferred;
  if (!select.value && projectId) {
    try { select.value = localStorage.getItem(activeDatasetKey(projectId)) || ""; }
    catch { /* le sélecteur reste utilisable sans stockage local */ }
  }
  if (!select.value && state.datasets.length) select.value = `${state.datasets[0].ref.dataset_id}:${state.datasets[0].ref.version_id}`;
  state.ref = currentRefFromSelect();
  if (projectId && select.value) {
    try { localStorage.setItem(activeDatasetKey(projectId), select.value); }
    catch { /* le sélecteur reste utilisable sans stockage local */ }
  }
}
async function refreshProjects(selected = "") {
  state.projects = await state.api.listProjects();
  const select = $("project-select"); select.replaceChildren(new Option("Sélectionner un projet", ""));
  for (const project of state.projects) select.add(new Option(project.name, project.project_id));
  let remembered = selected;
  if (!remembered) try { remembered = localStorage.getItem("dc-active-project") || ""; } catch { /* facultatif */ }
  if (remembered && state.projects.some((project) => project.project_id === remembered)) select.value = remembered;
  else if (state.projects.length) select.value = state.projects[0].project_id;
  if (select.value) try { localStorage.setItem("dc-active-project", select.value); } catch { /* facultatif */ }
  await refreshDatasets();
}
async function restoreSavedDashboard() {
  const ref = state.ref;
  if (!ref) {
    workspaceStatus($("project-select").value
      ? "Ce projet n’a pas encore de dataset. Ajoute un fichier pour commencer."
      : "Sélectionne un projet ou ajoute un fichier pour commencer.");
    return false;
  }
  const epoch = state.contextEpoch;
  const refKey = dashboardRefKey(ref);
  const stillSelected = () => epoch === state.contextEpoch && dashboardRefKey(state.ref) === refKey;
  workspaceStatus("Recherche de la dernière analyse enregistrée…");
  let saved;
  try { saved = JSON.parse(localStorage.getItem(dashboardCacheKey(ref)) || "null"); }
  catch { saved = null; }
  const rememberedThreadId = loadActiveThreadId(ref);
  const session = await state.api.getDatasetSession(ref, rememberedThreadId);
  if (!stillSelected()) return false;
  state.threads = Array.isArray(session.threads) ? session.threads : [];
  state.threadId = session.thread_id || null;
  if (state.threadId) saveActiveThreadId(ref, state.threadId);
  if (!Array.isArray(session.conversation) || !session.conversation.length) {
    emitState();
    workspaceStatus("Dataset prêt. Aucune conversation n’est encore enregistrée pour cette version.");
    return false;
  }
  state.inspection = await state.api.inspectDataset(ref);
  if (!stillSelected()) return false;
  state.history = session.conversation.map((turn) => ({
    ...turn,
    charts: Array.isArray(turn.charts) ? turn.charts : [],
    kpis: Array.isArray(turn.kpis) ? turn.kpis : [],
    operations: Array.isArray(turn.operations) ? turn.operations : [],
  }));
  const answer = [...state.history].reverse().find((turn) => turn.role === "assistant")?.content || "";
  if (!answer) {
    syncThreads();
    workspaceStatus("Dataset prêt. Pose une question pour commencer une analyse.");
    return false;
  }
  // Fallback only for legacy turns that have no per-message charts saved yet
  const anyPerMessageCharts = state.history.some((t) => t.role === "assistant" && t.charts?.length);
  if (!anyPerMessageCharts) {
    const lastAssistant = [...state.history].reverse().find((turn) => turn.role === "assistant");
    const restoredAgentOps = (session.operations || []).filter((op) => !op.local_dashboard && op.status === "succeeded");
    if (lastAssistant && restoredAgentOps.length) {
      const restoredCharts = extractMessageCharts({ operations: restoredAgentOps });
      const restoredKpis = extractMessageKpis({ operations: restoredAgentOps });
      if (restoredCharts.length) lastAssistant.charts = restoredCharts;
      if (restoredKpis.length) lastAssistant.kpis = restoredKpis;
    }
  }
  state.lastRef = JSON.stringify(ref);
  state.dashboardConfig = dashboardRefKey(saved?.ref) === refKey && saved.dashboardConfig
    ? saved.dashboardConfig : { ...createDashboardConfig(state.inspection), refKey };
  state.response = { answer, status: (session.operations || []).some((operation) => operation.status === "failed")
    ? "needs_review" : "succeeded", operations: session.operations || [],
    warnings: [], models_used: session.models_used || [], model_usage: session.model_usage || {} };
  syncThreads();
  const savedOperations = state.response.operations || [];
  const savedLocalOperations = savedOperations.filter((operation) => operation.local_dashboard
    && operation.status === "succeeded");
  const savedChartCount = usableChartCount(savedOperations);
  const savedAllKpiCount = new Set(savedOperations.flatMap((operation) => operation.kpis || [])
    .filter((kpi) => kpi && typeof kpi.label === "string" && kpi.label.trim()
      && kpi.value != null && Number.isFinite(Number(kpi.value)))
    .map(kpiIdentity)).size;
  const savedNeedsLocalView = Boolean(state.dashboardConfig?.forceLocalView
    || state.dashboardConfig?.excludeSuspects || state.dashboardConfig?.filters?.length);
  const savedHasOnlyMatplotlibCharts = savedChartCount > 0
    && savedOperations.flatMap((op) => op.charts || [])
      .filter((c) => c && typeof c === "object")
      .every((c) => c.chart_type === "matplotlib" && Boolean(c.figure_svg));
  if ((!savedLocalOperations.length && (savedNeedsLocalView || savedAllKpiCount < 4 || savedChartCount < 4 || !savedHasOnlyMatplotlibCharts)) || (savedLocalOperations.length && (savedChartCount === 0 || !savedHasOnlyMatplotlibCharts))) {
    try {
      const localOperation = await executeDashboardView(state.dashboardConfig);
      if (!stillSelected()) return false;
      state.dashboardConfig = { ...state.dashboardConfig, forceLocalView: true };
      state.response = { ...state.response,
        operations: [...savedOperations.filter((operation) => !operation.local_dashboard), localOperation] };
    } catch (dashboardErr) {
      console.error("Erreur lors de la génération des graphiques Matplotlib/Seaborn :", dashboardErr);
      error(dashboardErr?.message || "Impossible de générer les graphiques locaux.");
    }
  }
  if (!stillSelected()) return false;
  syncThreads();
  renderDashboard(state.response, state.inspection); showView("dashboard");
  workspaceStatus("");
  return true;
}
let authMode = "login";

function syncAuthThemeLabel() {
  const isDark = (document.documentElement.dataset.theme || root?.dataset?.theme) === "dark";
  const lbl = $("auth-theme-label");
  if (lbl) lbl.textContent = isDark ? "Clair" : "Sombre";
}

function setAuthFormMode(mode) {
  authMode = mode === "register" ? "register" : "login";
  const isRegister = authMode === "register";
  const nameWrap = $("auth-name-wrap");
  if (nameWrap) nameWrap.style.display = isRegister ? "flex" : "none";
  text("auth-title", isRegister ? "Créer un compte" : "Bon retour");
  text("auth-status", isRegister
    ? "Rejoins DataCoach et conserve tes analyses en local."
    : "Renseigne tes identifiants pour accéder à tes projets.");
  text("auth-submit", isRegister ? "Créer mon compte" : "Se connecter");
  text("auth-switch-prompt", isRegister ? "Déjà un compte ?" : "Pas encore de compte ?");
  text("auth-tab-toggle", isRegister ? "Se connecter" : "Créer un compte");
  const pwd = $("auth-password");
  if (pwd) pwd.autocomplete = isRegister ? "new-password" : "current-password";
  showAuthError("");
}

function showAuthError(message) {
  const el = $("auth-error");
  if (!el) return;
  el.textContent = message || "";
  el.hidden = !message;
}

function updateAvatarForUser(user) {
  const btn = $("st-avatar-btn");
  if (!btn || !user) return;
  const label = (user.display_name || user.email || user.user_id || "DC").trim();
  const initials = label.split(/\s+/).slice(0, 2).map((w) => w[0]?.toUpperCase() || "").join("") || "DC";
  btn.textContent = initials;
  btn.title = user.email ? `${label} (${user.email})` : label;
}

function showAuthCard(message = "") {
  if (root) root.dataset.auth = "out";
  $("auth-card").hidden = false;
  $("starter-actions").hidden = true;
  $("file-memory").hidden = true;
  $("home-input").disabled = true;
  $("attach").disabled = true;
  $("home-send").disabled = true;
  $("logout-button").hidden = true;
  $("new-analysis").hidden = true;
  $("retry-session").hidden = false;
  setAuthFormMode(authMode);
  if (message) text("auth-status", message);
  syncAuthThemeLabel();
}

async function activateSession(token, { persist = true, user = null } = {}) {
  const api = new WorkspaceApiClient({ getAccessToken: () => state.token });
  state.token = token; state.api = api;
  try {
    await refreshProjects();
    if (persist && token) try { localStorage.setItem("dc-access-token", token); } catch { /* stockage facultatif */ }
    if (user) { state.user = user; updateAvatarForUser(user); }
    else {
      try {
        const meRes = await fetch("/api/auth/me", { credentials: "same-origin", cache: "no-store" });
        if (meRes.ok) {
          const meData = await meRes.json();
          state.user = meData.user || null;
          updateAvatarForUser(state.user);
        }
      } catch { /* optionnel */ }
    }
    if (root) root.dataset.auth = "in";
    $("auth-card").hidden = true; $("starter-actions").hidden = false; $("file-memory").hidden = false;
    $("home-input").disabled = false; $("attach").disabled = false; $("home-send").disabled = false;
    $("starter-questions").hidden = false;
    $("logout-button").hidden = false; $("new-analysis").hidden = false;
    showAuthError("");
    error("");
    const restored = await restoreSavedDashboard();
    emitState();
    emitDc("dc:session-ready", { restored });
    return true;
  } catch (failure) {
    state.api = null; state.token = "";
    workspaceStatus("");
    try { localStorage.removeItem("dc-access-token"); } catch { /* stockage indisponible */ }
    showAuthCard("Connecte-toi ou crée un compte pour accéder à tes projets.");
    showAuthError(failure.message || "Connexion impossible.");
    return false;
  }
}

async function checkExistingSession() {
  text("auth-status", "Vérification de votre session…");
  showAuthError("");
  try {
    const response = await fetch("/api/auth/me", {
      method: "GET", credentials: "same-origin", cache: "no-store",
    });
    if (response.ok) {
      const data = await response.json();
      await activateSession("", { persist: false, user: data.user || null });
      return;
    }
  } catch { /* pas de session active */ }
  showAuthCard("Connecte-toi ou crée un compte pour accéder à tes projets.");
}

async function submitAuthForm(event) {
  event.preventDefault();
  const submitBtn = $("auth-submit");
  const email = ($("auth-email")?.value || "").trim().toLowerCase();
  const password = $("auth-password")?.value || "";
  const displayName = ($("auth-name")?.value || "").trim();
  const isRegister = authMode === "register";

  if (!email || !email.includes("@")) {
    showAuthError("Renseigne une adresse e-mail valide.");
    $("auth-email")?.focus();
    return;
  }
  if (!password || (isRegister && password.length < 8)) {
    showAuthError(isRegister
      ? "Le mot de passe doit contenir au moins 8 caractères."
      : "Renseigne ton mot de passe.");
    $("auth-password")?.focus();
    return;
  }

  const endpoint = isRegister ? "/api/auth/register" : "/api/auth/login";
  const body = isRegister ? { email, password, display_name: displayName } : { email, password };

  showAuthError("");
  if (submitBtn) submitBtn.disabled = true;
  try {
    const response = await fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      cache: "no-store",
      body: JSON.stringify(body),
    });
    let data = {};
    try { data = await response.json(); } catch { /* réponse non JSON */ }
    if (!response.ok) {
      throw new Error(data.detail || "Identifiants invalides ou erreur serveur.");
    }
    if ($("auth-password")) $("auth-password").value = "";
    await activateSession("", { persist: false, user: data.user || null });
  } catch (failure) {
    showAuthError(failure.message || "Connexion impossible.");
  } finally {
    if (submitBtn) submitBtn.disabled = false;
  }
}

async function connectLocalSession() {
  $("retry-session").disabled = true;
  text("auth-status", "Ouverture de la session locale…");
  showAuthError("");
  error("");
  try {
    const response = await fetch("/api/session/local", {
      method: "POST", credentials: "same-origin", cache: "no-store",
    });
    if (!response.ok) {
      let detail = "La session locale est désactivée ou indisponible.";
      try { detail = (await response.json()).detail || detail; } catch { /* réponse non JSON */ }
      throw new Error(detail);
    }
    await activateSession("", { persist: false });
  } catch (failure) {
    showAuthCard("Connecte-toi ou crée un compte pour accéder à tes projets.");
    showAuthError(failure.message || "Session locale impossible.");
  } finally { $("retry-session").disabled = false; }
}

function addKpi(label, value, note = "", metricQuestion = "", metricKey = "") {
  const card = document.createElement("button"); card.type = "button"; card.className = "v4-score official-kpi";
  card.dataset.indicator = label;
  card.dataset.metricQuestion = metricQuestion;
  card.dataset.metricKey = metricKey;
  const title = document.createElement("span"); title.className = "v4-score-heading"; title.textContent = label;
  const number = document.createElement("strong"); number.className = "v4-score-value"; number.textContent = value;
  card.append(title, number);
  if (note) { const detail = document.createElement("small"); detail.className = "v4-score-meta"; detail.textContent = note; card.append(detail); }
  $("dashboard-kpis").append(card);
}
function renderQuality(inspection) {
  const schema = Array.isArray(inspection?.schema) ? inspection.schema : [];
  const profile = inspection?.profile || {};
  const byName = new Map(Object.entries(profile));
  $("quality-table-body").replaceChildren();
  for (const column of schema) {
    const data = byName.get(column.name) || {};
    const semantic = inspection?.semantic_map?.[column.name] || {};
    const tr = document.createElement("tr");
    const confidence = Number(semantic.confidence);
    for (const value of [column.name, column.physical_type || column.type || "—",
      semantic.role || "non déterminé", Number.isFinite(confidence) ? `${Math.round(confidence * 100)} %` : "—",
      data.distinct_count ?? data.distinct ?? "—", data.missing ?? data.null_count ?? data.missing_count ?? "—"]) {
      const td = document.createElement("td"); td.textContent = String(value); tr.append(td);
    }
    if (semantic.reason) tr.title = semantic.reason;
    $("quality-table-body").append(tr);
  }
  const issues = Array.isArray(inspection?.quality_issues) ? inspection.quality_issues : [];
  const issueList = $("quality-issues"); issueList.replaceChildren();
  if (!issues.length) {
    const item = document.createElement("li"); item.textContent = "Aucun problème détecté par les contrôles disponibles.";
    issueList.append(item);
  } else {
    for (const issue of issues) {
      const item = document.createElement("li");
      const severity = issue.severity === "warning" ? "À vérifier" : "Information";
      item.textContent = `${severity} · ${issue.column} · ${issue.message}`;
      issueList.append(item);
    }
  }
  const suspectRows = Array.isArray(inspection?.suspect_rows) ? inspection.suspect_rows : [];
  text("suspect-row-count", inspection?.suspect_count
    ? `${inspection.suspect_count} ligne(s) · aperçu ${suspectRows.length}`
    : "Aucune ligne signalée");
  text("suspect-row-summary", inspection?.suspect_count
    ? "Une ligne apparaît ici une seule fois, même si plusieurs contrôles l’ont signalée."
    : "Aucun signalement selon les contrôles du profil.");
  const suspectBody = $("suspect-table-body"); suspectBody.replaceChildren();
  for (const suspect of suspectRows) {
    const tr = document.createElement("tr");
    const number = document.createElement("td"); number.textContent = String(suspect.row_number ?? "—");
    const reason = document.createElement("td"); reason.textContent = suspect.reason || "À vérifier";
    const values = document.createElement("td");
    values.textContent = Object.entries(suspect.values || {}).map(([key, value]) => `${key}: ${value}`).join(" · ") || "—";
    tr.append(number, reason, values); suspectBody.append(tr);
  }
  if (inspection?.suspect_count && !suspectRows.length) {
    const tr = document.createElement("tr"), cell = document.createElement("td");
    cell.colSpan = 3; cell.textContent = "Le détail des lignes n’est pas disponible dans cette inspection.";
    tr.append(cell); suspectBody.append(tr);
  }
  $("quality-kpis").replaceChildren();
  const total = Object.values(profile)[0]?.rows ?? profile.row_count ?? "—";
  const score = schema.length;
  const a = document.createElement("article"); a.className = "v4-score";
  a.innerHTML = "";
  const p = document.createElement("span"); p.textContent = "Lignes profilées";
  const strong = document.createElement("strong"); strong.textContent = String(total);
  a.append(p, strong); $("quality-kpis").append(a);
  const b = document.createElement("article"); b.className = "v4-score";
  const p2 = document.createElement("span"); p2.textContent = "Colonnes";
  const s2 = document.createElement("strong"); s2.textContent = String(score);
  b.append(p2, s2); $("quality-kpis").append(b);
  const c = document.createElement("article"); c.className = "v4-score";
  const p3 = document.createElement("span"); p3.textContent = "Lignes signalées";
  const s3 = document.createElement("strong"); s3.textContent = new Intl.NumberFormat("fr-FR").format(inspection?.suspect_count || 0);
  c.append(p3, s3); $("quality-kpis").append(c);
  const rows = Number(total) || 0;
  const cells = rows * schema.length;
  const missing = Object.values(profile).reduce((sum, item) => sum + (Number(item.missing) || 0), 0);
  const completeness = cells ? Math.max(0, 100 * (cells - missing) / cells) : 0;
  const d = document.createElement("article"); d.className = "v4-score";
  const p4 = document.createElement("span"); p4.textContent = "Complétude";
  const s4 = document.createElement("strong"); s4.textContent = `${completeness.toLocaleString("fr-FR", { maximumFractionDigits: 1 })} %`;
  d.append(p4, s4); $("quality-kpis").append(d);
  const selected = state.datasets.find((item) => item.ref.dataset_id === state.ref?.dataset_id
    && item.ref.version_id === state.ref?.version_id);
  text("quality-version", selected
    ? `${selected.version_kind === "prepared" ? "Version préparée" : "Version source"} · ${selected.ref.version_id.slice(0, 8)}`
    : "Version active");
  const project = state.projects.find((item) => item.project_id === state.ref?.project_id);
  const readOnly = project?.role === "viewer";
  $("prepare-trim").disabled = readOnly || !state.ref;
  $("prepare-deduplicate").disabled = readOnly || !state.ref;
  $("analyze-prepared-version").hidden = !state.ref || Boolean(state.response && state.lastRef === JSON.stringify(state.ref));
  renderPreparationHistory();
}
function renderFilteredData(operation, inspection, filters = []) {
  const result = operation?.results || {};
  const rows = Array.isArray(result.apercu) ? result.apercu : [];
  const schema = Array.isArray(inspection?.schema) ? inspection.schema : [];
  const columns = (rows.length ? Object.keys(rows[0]) : schema.map((column) => column.name)).slice(0, 12);
  const originalCount = Object.values(inspection?.profile || {})[0]?.rows ?? inspection?.profile?.row_count ?? result.lignes ?? 0;
  const filterNote = filters.length ? ` · filtres : ${formatFilterContext(filters)}` : " · aucun filtre actif";
  text("filtered-data-summary", `${new Intl.NumberFormat("fr-FR").format(result.lignes ?? originalCount)} ligne(s) retenue(s) sur ${new Intl.NumberFormat("fr-FR").format(originalCount)}${filterNote}`);
  const head = $("filtered-data-head"); head.replaceChildren();
  const heading = document.createElement("tr");
  for (const column of columns) { const th = document.createElement("th"); th.textContent = column; heading.append(th); }
  if (heading.children.length) head.append(heading);
  const body = $("filtered-data-body"); body.replaceChildren();
  for (const row of rows) {
    const tr = document.createElement("tr");
    for (const column of columns) { const td = document.createElement("td"); td.textContent = String(row?.[column] ?? ""); tr.append(td); }
    body.append(tr);
  }
  const empty = $("filtered-data-empty");
  empty.hidden = rows.length > 0;
  empty.textContent = Number(result.lignes) === 0
    ? "Aucune ligne ne correspond aux filtres actifs. Effacez-les pour retrouver les données."
    : "L’aperçu filtré sera disponible après le prochain calcul du tableau de bord.";
}
function preparationCode(operation) {
  if (operation.kind === "trim_text") {
    return `selected_columns = ${JSON.stringify(operation.columns || [])}\nselected_positions = [index for index, name in enumerate(header) if name in selected_columns]\nfor row in rows:\n    for index in selected_positions:\n        value = row[index]\n        trimmed = value.strip()\n        if trimmed != value:\n            row[index] = trimmed`;
  }
  return "seen = set()\nunique = []\nfor row in rows:\n    key = tuple(row)\n    if key not in seen:\n        seen.add(key)\n        unique.append(row)\nrows = unique";
}
function renderPreparationRecord(container, operation, compact = false) {
  const article = document.createElement("article"); article.className = "preparation-record";
  const title = document.createElement("h3");
  title.textContent = operation.kind === "trim_text" ? "Retrait des espaces en bordure" : "Retrait des doublons exacts";
  const reason = document.createElement("p"); reason.textContent = operation.reason || "Raison non enregistrée pour cette ancienne version.";
  const detail = document.createElement("p"); detail.textContent = operation.detail || "Détail de l’opération indisponible.";
  const scope = document.createElement("small");
  scope.textContent = `${operation.rows_before} ligne(s) avant · ${operation.rows_after} après${operation.columns?.length ? ` · colonnes : ${operation.columns.join(", ")}` : ""}`;
  article.append(title, reason, detail, scope);
  const changes = Array.isArray(operation.changes) ? operation.changes : [];
  if (changes.length) {
    const details = document.createElement("details");
    const summary = document.createElement("summary");
    const total = operation.kind === "trim_text" ? operation.affected_cells : Math.max(0, operation.rows_before - operation.rows_after);
    summary.textContent = `Voir ${changes.length} exemple(s) sur ${total} changement(s)`;
    const wrap = document.createElement("div"); wrap.className = "official-table-wrap";
    const table = document.createElement("table"); table.className = "quality-table preparation-changes";
    const head = document.createElement("thead"), header = document.createElement("tr");
    const duplicate = operation.kind === "remove_exact_duplicates";
    for (const name of duplicate ? ["Ligne retirée", "Doublon conservé", "Valeurs (aperçu)"] : ["Ligne", "Colonne", "Avant", "Après"]) {
      const th = document.createElement("th"); th.textContent = name; header.append(th);
    }
    head.append(header); table.append(head);
    const body = document.createElement("tbody");
    for (const change of changes.slice(0, compact ? 10 : 100)) {
      const row = document.createElement("tr");
      const values = duplicate
        ? [change.row_number, change.duplicate_of_row ?? "—", Object.entries(change.values || {}).map(([key, value]) => `${key}: ${value}`).join(" · ")]
        : [change.row_number, change.column || "—", change.before ?? "", change.after ?? ""];
      for (const value of values) { const td = document.createElement("td"); td.textContent = String(value); row.append(td); }
      body.append(row);
    }
    table.append(body); wrap.append(table); details.append(summary, wrap); article.append(details);
  } else {
    const unchanged = document.createElement("p"); unchanged.className = "v4-score-meta";
    unchanged.textContent = "Aucune valeur n’a été modifiée par cette opération."; article.append(unchanged);
  }
  const code = document.createElement("details"); code.className = "preparation-code";
  const codeSummary = document.createElement("summary"); codeSummary.textContent = "Voir l’extrait Python de la transformation";
  const pre = document.createElement("pre"); pre.textContent = preparationCode(operation);
  code.append(codeSummary, pre); article.append(code);
  container.append(article);
}
function renderPreparationHistory() {
  const selected = state.datasets.find((item) => item.ref.dataset_id === state.ref?.dataset_id
    && item.ref.version_id === state.ref?.version_id);
  const operations = Array.isArray(selected?.operations) ? selected.operations : [];
  const history = $("preparation-history"); history.hidden = operations.length === 0;
  const report = $("report-cleaning-history"); report.hidden = operations.length === 0;
  $("preparation-history-content").replaceChildren(); $("report-cleaning-content").replaceChildren();
  if (!operations.length) return;
  const parentLabel = selected.parent_version_id ? selected.parent_version_id.slice(0, 8) : "inconnue";
  text("preparation-history-context", `Version préparée ${selected.ref.version_id.slice(0, 8)} à partir de la version ${parentLabel}. La source originale est conservée et téléchargeable.`);
  const reportLine = document.createElement("p");
  reportLine.textContent = `Version préparée depuis ${parentLabel} · ${operations.length} opération(s) de nettoyage enregistrée(s).`;
  $("report-cleaning-content").append(reportLine);
  for (const operation of operations) {
    renderPreparationRecord($("preparation-history-content"), operation);
    renderPreparationRecord($("report-cleaning-content"), operation, true);
  }
}
function renderReportContents({ inspection, sourceRows, localOperation, filters, excludeSuspects, kpis, chartRows, operations, warnings }) {
  const filteredRows = Number(localOperation?.results?.lignes);
  const renderedCount = Number.isFinite(filteredRows) && (filters.length || excludeSuspects) ? filteredRows : sourceRows;
  const scopeParts = [`${formatReadingNumber(renderedCount)} ligne(s) dans la vue exportée`];
  if (filters.length) scopeParts.push(`filtres : ${formatFilterContext(filters)}`);
  else scopeParts.push("aucun filtre de colonne");
  if (excludeSuspects) scopeParts.push(`${formatReadingNumber(localOperation?.results?.lignes_suspectes_exclues || 0)} ligne(s) signalée(s) exclue(s)`);
  text("report-scope", `${scopeParts.join(" · ")}.`);

  const kpiHost = $("report-kpis"); kpiHost.replaceChildren();
  for (const kpi of (kpis || []).slice(0, 4)) {
    const item = document.createElement("article"); item.className = "report-kpi";
    const label = document.createElement("span"); label.textContent = kpi.label;
    const value = document.createElement("strong"); value.textContent = `${formatReadingNumber(kpi.value)}${kpi.unit ? ` ${kpi.unit}` : ""}`;
    item.append(label, value); kpiHost.append(item);
  }
  if (!kpiHost.children.length) { const empty = document.createElement("p"); empty.textContent = "Aucun KPI calculé exploitable pour cette vue."; kpiHost.append(empty); }

  const chartHost = $("report-charts"); chartHost.replaceChildren();
  for (const { spec } of chartRows || []) {
    const figure = document.createElement("figure"); figure.className = "report-chart";
    try {
      renderChart(figure, spec);
      const caption = document.createElement("figcaption"); caption.textContent = `${spec.x_label || "Dimension"}${spec.y_label ? ` · ${spec.y_label}` : ""}`;
      figure.append(caption); chartHost.append(figure);
    } catch { /* les graphiques invalides restent omis du rapport */ }
  }
  if (!chartHost.children.length) { const empty = document.createElement("p"); empty.textContent = "Aucun graphique calculé exploitable pour cette vue."; chartHost.append(empty); }

  const schema = Array.isArray(inspection?.schema) ? inspection.schema : [];
  const profile = inspection?.profile || {};
  const missing = Object.values(profile).reduce((sum, item) => sum + (Number(item.missing) || 0), 0);
  text("report-profile-summary", `${formatReadingNumber(sourceRows)} ligne(s) profilée(s) · ${schema.length} colonne(s) · ${formatReadingNumber(missing)} valeur(s) manquante(s) relevée(s) dans la version active.`);
  const profileList = $("report-profile-columns"); profileList.replaceChildren();
  for (const column of schema.slice(0, 30)) {
    const item = document.createElement("li");
    const details = profile[column.name] || {};
    item.textContent = `${column.name} · ${column.physical_type || column.type || "type inconnu"} · ${formatReadingNumber(details.missing || 0)} manquant(s) · ${formatReadingNumber(details.distinct_count ?? details.distinct ?? 0)} valeur(s) distincte(s)`;
    profileList.append(item);
  }
  if (schema.length > 30) { const item = document.createElement("li"); item.textContent = `${schema.length - 30} colonne(s) supplémentaire(s), consultables dans l’onglet Données.`; profileList.append(item); }

  const evidence = $("report-evidence"); evidence.replaceChildren();
  for (const [index, operation] of (operations || []).entries()) {
    const article = document.createElement("article"); article.className = "official-report-operation";
    const heading = document.createElement("h3"); heading.textContent = `Calcul ${index + 1} · ${String(operation.language || "analyse").toUpperCase()}`;
    const meta = document.createElement("p");
    meta.textContent = `${operation.status || "statut inconnu"} · ${operation.duration_ms ?? "—"} ms · ${operation.code_sha256 || "empreinte indisponible"}`;
    article.append(heading, meta);
    if (operation.error?.message) { const errorText = document.createElement("p"); errorText.textContent = `Erreur : ${operation.error.message}`; article.append(errorText); }
    const structured = document.createElement("details");
    const structuredSummary = document.createElement("summary"); structuredSummary.textContent = "Résultats structurés, filtres et exclusions";
    const structuredPre = document.createElement("pre");
    structuredPre.textContent = JSON.stringify({ results: operation.results, kpis: operation.kpis, filters: operation.filters, exclusions: operation.exclusions }, null, 2);
    structured.append(structuredSummary, structuredPre); article.append(structured);
    if (operation.code) {
      const code = document.createElement("details"); const codeSummary = document.createElement("summary");
      codeSummary.textContent = `Voir le code ${String(operation.language || "").toUpperCase()} exécuté`;
      const codePre = document.createElement("pre"); codePre.textContent = operation.code;
      code.append(codeSummary, codePre); article.append(code);
    }
    evidence.append(article);
  }
  if (!(operations || []).length) { const empty = document.createElement("p"); empty.textContent = "Aucune opération enregistrée pour cette analyse."; evidence.append(empty); }

  const issueWarnings = (inspection?.quality_issues || []).map((issue) => `${issue.column ? `${issue.column} · ` : ""}${issue.message}`);
  const warningList = $("report-warnings"); warningList.replaceChildren();
  const allWarnings = [...new Set([...(warnings || []), ...issueWarnings])];
  if (excludeSuspects) allWarnings.push("Les indicateurs et graphiques de ce rapport excluent les lignes signalées selon le profil courant.");
  for (const warning of allWarnings) { const li = document.createElement("li"); li.textContent = warning; warningList.append(li); }
  if (!allWarnings.length) { const li = document.createElement("li"); li.textContent = "Aucun avertissement signalé par les contrôles ou les calculs."; warningList.append(li); }
}

async function openQualityWorkspace() {
  if (!state.ref) { error("Sélectionne d’abord un dataset."); return; }
  try {
    state.inspection = await state.api.getProfile(state.ref);
    const refKey = dashboardRefKey(state.ref);
    if (!state.dashboardConfig || state.dashboardConfig.refKey !== refKey) {
      state.dashboardConfig = { ...createDashboardConfig(state.inspection), refKey };
    }
    let dataOperation = state.lastRef === JSON.stringify(state.ref)
      ? [...(state.response?.operations || [])].reverse().find((operation) => operation.local_dashboard) : null;
    if (!dataOperation) {
      try { dataOperation = await executeDashboardView(state.dashboardConfig); }
      catch (failure) { text("quality-feedback", `Aperçu des lignes indisponible : ${failure.message || "erreur de calcul"}`); }
    }
    state.standaloneQuality = true;
    saveDashboardTab("quality");
    text("dash-file", getDatasetName());
    text("dash-title", "Profil des données");
    text("dash-period", "Profil et contrôles qualité de la version sélectionnée");
    $("print-report").hidden = true;
    for (const tab of document.querySelectorAll('.v3-tabs [data-tab]')) {
      const active = tab.dataset.tab === "quality";
      tab.hidden = !active;
      tab.toggleAttribute("aria-current", active);
    }
    for (const panel of document.querySelectorAll("[data-panel]")) panel.hidden = panel.dataset.panel !== "quality";
    renderQuality(state.inspection);
    renderFilteredData(dataOperation, state.inspection, activeFilterContext());
    void loadDatasetExplorer();
    showView("dashboard");
  } catch (failure) { error(failure.message || "Profil indisponible."); }
}

async function prepareSelectedDataset(kind) {
  if (!state.ref || state.busy) return;
  const actionLabel = kind === "trim_text" ? "retirer les espaces autour du texte" : "retirer les doublons exacts";
  if (!window.confirm(`Créer une nouvelle version pour ${actionLabel} ? La source originale restera conservée.`)) return;
  const button = kind === "trim_text" ? $("prepare-trim") : $("prepare-deduplicate");
  button.disabled = true; text("quality-feedback", "Préparation de la nouvelle version…");
  try {
    const result = await state.api.prepareDataset(state.ref, [{ kind }]);
    await refreshDatasets(`${result.ref.dataset_id}:${result.ref.version_id}`);
    state.ref = result.ref; state.file = null; state.response = null; state.history = []; state.lastRef = "";
    state.inspection = await state.api.getProfile(state.ref);
    state.dashboardConfig = { ...createDashboardConfig(state.inspection), refKey: dashboardRefKey(state.ref) };
    text("dash-file", getDatasetName());
    text("dash-title", "Profil des données");
    text("dash-period", "Profil et contrôles qualité de la version préparée");
    state.standaloneQuality = true; $("print-report").hidden = true;
    for (const tab of document.querySelectorAll('.v3-tabs [data-tab]')) {
      const active = tab.dataset.tab === "quality";
      tab.hidden = !active; tab.toggleAttribute("aria-current", active);
    }
    for (const panel of document.querySelectorAll("[data-panel]")) panel.hidden = panel.dataset.panel !== "quality";
    renderQuality(state.inspection);
    try {
      const preview = await executeDashboardView(state.dashboardConfig);
      renderFilteredData(preview, state.inspection, []);
    } catch (failure) {
      renderFilteredData(null, state.inspection, []);
      text("quality-feedback", `Version créée, mais aperçu des lignes indisponible : ${failure.message || "erreur de calcul"}`);
    }
    const changed = result.operations.reduce((sum, operation) => sum + operation.affected_cells
      + Math.max(0, operation.rows_before - operation.rows_after), 0);
    if (!$("quality-feedback").textContent.startsWith("Version créée, mais")) {
      text("quality-feedback", `Version ${state.ref.version_id.slice(0, 8)} créée. ${changed} changement(s) enregistré(s) ; détails et exemples ci-dessous.`);
    }
  } catch (failure) {
    text("quality-feedback", failure.message || "La préparation a échoué.");
  } finally { renderQuality(state.inspection); }
}
function renderEvidence(response) {
  const host = $("dashboard-evidence-content"); host.replaceChildren();
  for (const [index, operation] of (response.operations || []).entries()) {
    const section = document.createElement("section"); section.className = "evidence-item";
    section.dataset.operationId = operation.operation_id || "";
    const h = document.createElement("h3"); h.textContent = `Preuve ${index + 1} · ${(operation.language || "analyse").toUpperCase()}`;
    const meta = document.createElement("p"); meta.textContent = `${operation.status || "inconnu"} · ${operation.duration_ms ?? "—"} ms · ${operation.code_sha256 || "empreinte indisponible"}`;
    const details = document.createElement("details"); const summary = document.createElement("summary"); summary.textContent = "Résultats structurés";
    const pre = document.createElement("pre"); pre.textContent = JSON.stringify({ results: operation.results, units: operation.units, filters: operation.filters, exclusions: operation.exclusions }, null, 2);
    details.append(summary, pre); section.append(h, meta);
    if (operation.error?.message) {
      const failure = document.createElement("p"); failure.className = "evidence-error";
      failure.textContent = `Erreur : ${operation.error.message}`; section.append(failure);
      details.open = true;
    }
    section.append(details);
    if (operation.code) { const code = document.createElement("details"); code.dataset.operationCode = operation.operation_id || ""; const cs = document.createElement("summary"); cs.textContent = `Code ${String(operation.language || "").toUpperCase()} exécuté`; const cp = document.createElement("pre"); cp.textContent = operation.code; code.append(cs, cp); section.append(code); }
    host.append(section);
  }
  $("dashboard-evidence").hidden = !(response.operations || []).length;
  $("dashboard-evidence").open = false;
}
function lastAgentOperation() {
  const operations = state.response?.operations || [];
  return [...operations].reverse().find((operation) => !operation.local_dashboard && operation.code)
    || [...operations].reverse().find((operation) => operation.code)
    || null;
}
function addReadingSection(container, title, content) {
  const section = document.createElement("section"); section.className = "agent-reading-section";
  const heading = document.createElement("h3"); heading.textContent = title; section.append(heading);
  if (content) section.append(content);
  container.append(section);
  return section;
}
function renderGroundedReading(container, { inspection, sourceRows, localOperation, filters, chartRows, kpis }, includeActions = true) {
  const schema = Array.isArray(inspection?.schema) ? inspection.schema : [];
  const profile = inspection?.profile || {};
  const roles = inspection?.semantic_map || {};
  const fileName = getDatasetName() || "ce dataset";
  const filteredRows = Number(localOperation?.results?.lignes);
  const hasFilteredView = Number.isFinite(filteredRows) && Boolean(filters.length || state.dashboardConfig?.excludeSuspects);
  const activeRowCount = hasFilteredView ? filteredRows : Number(sourceRows) || 0;
  const totalCells = Math.max(1, (Number(sourceRows) || 0) * Math.max(1, schema.length));
  const totalMissing = Object.values(profile).reduce((sum, item) => sum + (Number(item?.missing) || 0), 0);
  const completeness = Math.max(0, Math.min(100, Math.round((1 - totalMissing / totalCells) * 1000) / 10));

  const inferred = inferDashboardColumns(inspection);
  const categoricalNames = inferred.groups.filter((column) => !inferred.time.includes(column)).map((column) => column.name);
  const numericNames = inferred.numeric.filter((column) => !["identifier", "time"].includes(roles[column.name]?.role)
    && !/^(id|uuid|code|reference|ref)(_|$)/i.test(column.name)).map((column) => column.name);
  const timeNames = inferred.time.map((column) => column.name);
  const idNames = schema.filter((column) => roles[column.name]?.role === "identifier"
    || /^(id|uuid|show_id|code|reference|ref)(_|$)/i.test(column.name)).map((column) => column.name);

  // 1. En bref — explication naturelle du dataset
  const overview = document.createElement("p");
  const parts = [];
  parts.push(
    hasFilteredView
      ? `Vous consultez une vue filtrée de « ${fileName} » (${formatReadingNumber(activeRowCount)} lignes sur ${formatReadingNumber(sourceRows)}, réparties sur ${schema.length} colonnes).`
      : `Le fichier « ${fileName} » rassemble ${formatReadingNumber(sourceRows)} enregistrements décrits par ${schema.length} colonnes.`
  );
  const typeSummary = [];
  if (categoricalNames.length) typeSummary.push(`${categoricalNames.length} catégorie(s)`);
  if (numericNames.length) typeSummary.push(`${numericNames.length} mesure(s) numérique(s)`);
  if (timeNames.length) typeSummary.push(`${timeNames.length} date(s)/année(s)`);
  if (typeSummary.length) parts.push(`Il combine ${typeSummary.join(", ")}.`);
  parts.push(`Le taux global de remplissage est de ${formatReadingNumber(completeness)} %.`);
  overview.textContent = parts.join(" ");
  addReadingSection(container, "En bref", overview);

  // 2. Ce que contient le dataset — rôle clair des colonnes
  const variables = document.createElement("ul");
  const pushCols = (label, names) => {
    if (!names.length) return;
    const item = document.createElement("li");
    item.textContent = `${label} : ${names.slice(0, 6).join(", ")}${names.length > 6 ? ` (+${names.length - 6})` : ""}.`;
    variables.append(item);
  };
  pushCols("Catégories principales", categoricalNames);
  pushCols("Mesures numériques", numericNames);
  pushCols("Repères temporels", timeNames);
  pushCols("Identifiants", idNames);
  if (!variables.children.length) {
    const item = document.createElement("li");
    item.textContent = "Colonnes non classées automatiquement ; vérifiez le schéma dans Explorer.";
    variables.append(item);
  }
  addReadingSection(container, "Contenu du dataset", variables);

  // 3. Ce que montrent les analyses — KPIs & synthèse visuelle
  const indicatorList = document.createElement("ul");
  for (const kpi of (kpis || []).slice(0, 4)) {
    const item = document.createElement("li");
    item.textContent = `${kpi.label} : ${formatReadingNumber(kpi.value)}${kpi.unit ? ` ${kpi.unit}` : ""}.`;
    indicatorList.append(item);
  }
  const chartTitles = (chartRows || []).map(({ spec }) => spec?.title).filter(Boolean).slice(0, 4);
  if (chartTitles.length) {
    const item = document.createElement("li");
    item.textContent = `Graphiques générés : ${chartTitles.join(" · ")}.`;
    indicatorList.append(item);
  }
  if (indicatorList.children.length) addReadingSection(container, "Résumé des analyses", indicatorList);

  // 4. Qualité et points d'attention
  const qualityList = document.createElement("ul");
  const missingColumns = Object.entries(profile)
    .filter(([, item]) => Number(item?.missing) > 0)
    .sort((a, b) => Number(b[1].missing) - Number(a[1].missing));
  if (missingColumns.length) {
    const topMissing = missingColumns.slice(0, 3).map(([col, item]) => {
      const pct = sourceRows ? Math.round((Number(item.missing) / Number(sourceRows)) * 1000) / 10 : 0;
      return `« ${col} » (${formatReadingNumber(item.missing)} manquantes, ${formatReadingNumber(pct)} %)`;
    });
    const item = document.createElement("li");
    item.textContent = `Données incomplètes dans : ${topMissing.join(", ")}.`;
    qualityList.append(item);
  } else {
    const item = document.createElement("li");
    item.textContent = "Aucune valeur manquante détectée dans le profil source.";
    qualityList.append(item);
  }
  const issues = Array.isArray(inspection?.quality_issues) ? inspection.quality_issues : [];
  if (issues.length) {
    const item = document.createElement("li");
    item.textContent = `${issues.length} point(s) de qualité signalé(s) à vérifier dans l’onglet Qualité.`;
    qualityList.append(item);
  }
  addReadingSection(container, "Qualité des données", qualityList);

  // 5. Pistes d'analyse concrètes
  const suggestions = [];
  if (categoricalNames.length && numericNames.length) {
    suggestions.push({
      text: `Comparer « ${numericNames[0]} » selon « ${categoricalNames[0]} » et repérer les écarts majeurs.`,
      prompt: `Analyse « ${numericNames[0]} » par « ${categoricalNames[0]} » avec un calcul Python vérifié et un graphique clair.`,
    });
  }
  if (timeNames.length) {
    suggestions.push({
      text: `Étudier l’évolution dans le temps via « ${timeNames[0]} » (pics, tendances, ruptures).`,
      prompt: `Analyse l’évolution temporelle selon « ${timeNames[0]} » et indique les pics et tendances observés avec un graphique Matplotlib/Seaborn.`,
    });
  }
  if (missingColumns.length) {
    suggestions.push({
      text: `Vérifier l’impact des valeurs manquantes de « ${missingColumns[0][0]} » sur les résultats.`,
      prompt: `Évalue l’impact des valeurs manquantes dans « ${missingColumns[0][0]} » sur les principaux indicateurs du dataset.`,
    });
  }
  if (suggestions.length) {
    const list = document.createElement("ul");
    for (const s of suggestions.slice(0, 3)) {
      const item = document.createElement("li");
      item.textContent = s.text;
      if (includeActions) {
        const button = document.createElement("button"); button.type = "button";
        button.className = "dashboard-prompt agent-reading-prompt";
        button.dataset.dashboardPrompt = s.prompt;
        button.textContent = "Explorer →";
        item.append(button);
      }
      list.append(item);
    }
    addReadingSection(container, "Pistes pour approfondir", list);
  }
}
function renderDashboard(response, inspection) {
  state.standaloneQuality = false;
  $("print-report").hidden = false;
  for (const tab of document.querySelectorAll('.v3-tabs [data-tab]')) tab.hidden = false;
  state.response = response; state.inspection = inspection;
  const operations = Array.isArray(response.operations) ? response.operations : [];
  $("dashboard-last-action-code").disabled = !operations.some((operation) => !operation.local_dashboard && operation.code)
    && !operations.some((operation) => operation.code);
  const localOperation = [...operations].reverse().find((operation) => operation.local_dashboard);
  const modelOperations = operations.filter((operation) => !operation.local_dashboard && operation.status === "succeeded");
  const name = getDatasetName(); text("dash-file", name); text("drawer-file", name);
  const activeFilters = activeFilterContext();
  text("drawer-context-detail", activeFilters.length
    ? `Filtres actifs · ${formatFilterContext(activeFilters)}`
    : "Dataset actif · calculs locaux");
  text("dashboard-source-name", name); text("dashboard-source-type", getDatasetType(name));
  const projectName = state.projects.find((project) => project.project_id === state.ref?.project_id)?.name;
  const profile = inspection?.profile || {};
  const rowCount = Object.values(profile)[0]?.rows ?? profile.row_count ?? 0;
  const missingCount = Object.values(profile).reduce((sum, column) => sum + (Number(column.missing) || 0), 0);
  text("dash-title", projectName || name.replace(/\.[^.]+$/, ""));
  text("dash-period", `Première lecture de ${name} · ${new Intl.NumberFormat("fr-FR").format(rowCount)} lignes · ${inspection?.schema?.length ?? 0} colonnes`);
  text("quality-state", response.status === "succeeded" ? "Analyse terminée" : response.status === "needs_review" ? "Analyse à vérifier" : "Analyse échouée");
  const excludeSuspects = Boolean(state.dashboardConfig?.excludeSuspects);
  const hasConfiguredFilters = Array.isArray(state.dashboardConfig?.filters) && state.dashboardConfig.filters.length > 0;
  const useLocalView = excludeSuspects || hasConfiguredFilters || Boolean(state.dashboardConfig?.forceLocalView);
  const compare = $("suspect-compare");
  compare.hidden = !(Number(inspection?.suspect_count) > 0);
  $("include-suspects").setAttribute("aria-pressed", String(!excludeSuspects));
  $("exclude-suspects").setAttribute("aria-pressed", String(excludeSuspects));
  const excludedCount = localOperation?.results?.lignes_suspectes_exclues || 0;
  text("suspect-compare-summary", excludeSuspects
    ? `${excludedCount} ligne(s) signalée(s) exclue(s) des calculs affichés.`
    : `${inspection?.suspect_count || 0} ligne(s) signalée(s), incluses dans les calculs.`);
  if (excludeSuspects) text("quality-state", `Comparaison sans ${excludedCount} ligne(s) signalée(s)`);
  const modelNames = Array.isArray(response.models_used) ? response.models_used.filter(Boolean) : [];
  const viewNote = useLocalView ? " · KPI et graphiques recalculés sur la vue active" : "";
  text("dashboard-meta", modelNames.length
    ? `Réponse ${modelNames.join(" · ")} · ${operations.filter((operation) => !operation.local_dashboard).length} calcul(s) agent${viewNote}`
    : `Réponse du modèle indisponible · indicateurs locaux de secours${viewNote}`);
  text("mode", modelNames.length ? modelNames.join(" · ") : "Modèle indisponible");
  const summary = $("dashboard-summary"); summary.replaceChildren();
  const h = document.createElement("h2"); h.textContent = "Résumé du dataset";
  const modelTag = document.createElement("span"); modelTag.className = "dashboard-model-tag";
  modelTag.textContent = "Synthèse automatique · profil vérifié";
  summary.append(h, modelTag);
  $("dashboard-kpis").replaceChildren();
  const rawModelKpis = modelOperations
    .flatMap((op) => Array.isArray(op.kpis) ? op.kpis : [])
    .filter((kpi) => kpi && typeof kpi.label === "string" && kpi.label.trim()
      && kpi.value != null && Number.isFinite(Number(kpi.value)));
  const seenKpis = new Set();
  const modelKpis = (useLocalView ? [] : rawModelKpis).filter((kpi) => {
    const identity = kpiIdentity(kpi);
    if (seenKpis.has(identity)) return false;
    seenKpis.add(identity); return true;
  }).slice(0, 4);
  const fallbackKpis = (localOperation ? [localOperation] : [])
    .flatMap((op) => Array.isArray(op.kpis) ? op.kpis : [])
    .filter((kpi) => kpi && typeof kpi.label === "string" && kpi.label.trim()
      && kpi.value != null && Number.isFinite(Number(kpi.value)))
    .slice(0, 4);
  const occupiedKpis = new Set(modelKpis.map(kpiIdentity));
  const complementaryKpis = fallbackKpis.filter((kpi) => {
    const identity = kpiIdentity(kpi);
    if (occupiedKpis.has(identity)) return false;
    occupiedKpis.add(identity); return true;
  });
  const agentKpis = [...modelKpis, ...complementaryKpis].slice(0, 8);
  if (agentKpis.length) {
    for (const kpi of agentKpis) addKpi(kpi.label, `${typeof kpi.value === "number"
      ? new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 2 }).format(kpi.value) : String(kpi.value)}${kpi.unit ? ` ${kpi.unit}` : ""}`,
    kpi.detail || "Cliquer pour explorer", kpi.question || kpi.label, kpi.id || "");
  } else {
    const succeeded = operations.filter((op) => op.status === "succeeded").length;
    addKpi("Lignes analysées", new Intl.NumberFormat("fr-FR").format(rowCount), "Cliquer pour explorer ce dataset");
    addKpi("Variables disponibles", String(inspection?.schema?.length ?? 0), "Découper un indicateur par colonne");
    addKpi("Valeurs manquantes", new Intl.NumberFormat("fr-FR").format(missingCount), "Somme des cellules vides repérées");
    addKpi("Calculs vérifiés", String(succeeded), `${operations.length} calcul(s) exécuté(s)`);
  }
  if (state.dashboardConfig && !state.dashboardConfig.refKey) state.dashboardConfig.refKey = dashboardRefKey(state.ref);
  const dashboardChartKind = state.dashboardConfig?.chartType || "bar";
  $("dashboard-chart-kind").value = dashboardChartKind;
  const dashboardMetricColumn = state.dashboardConfig?.metricColumn || "";
  populateMetricColumnSelect($("dashboard-chart-metric"), dashboardMetricColumn || "__rows__");
  const dashboardGroup = dashboardChartKind === "scatter"
    ? state.dashboardConfig?.xColumn || state.dashboardConfig?.groupColumn || ""
    : state.dashboardConfig?.groupColumn || "";
  populateChartGroupSelect($("dashboard-chart-group"), {
    type: dashboardChartKind, metricColumn: dashboardMetricColumn, selected: dashboardGroup,
  });
  $("dashboard-chart-group-label").textContent = dashboardChartKind === "scatter" ? "Axe X" : "Découper par";
  $("dashboard-main-chart").replaceChildren();
  $("dashboard-mini-charts").replaceChildren();
  const modelChartRows = useLocalView ? [] : usableChartsFrom(modelOperations);
  const localChartRows = usableChartsFrom(localOperation ? [localOperation] : []);
  const combinedChartRows = [...localChartRows, ...modelChartRows].filter((row) => row?.spec);
  const matplotlibOnlyRows = combinedChartRows.filter((row) => row.spec.chart_type === "matplotlib" && row.spec.figure_svg);
  const chartRows = (matplotlibOnlyRows.length ? matplotlibOnlyRows : combinedChartRows)
    .filter((row, index, rows) => rows.findIndex((candidate) =>
      candidate?.spec?.chart_type === row.spec.chart_type
      && candidate.spec.title.trim().toLocaleLowerCase("fr") === row.spec.title.trim().toLocaleLowerCase("fr")) === index)
    .slice(0, 8);
  let renderedChartCount = 0;
  let chartFailure = "";
  for (const { operation, spec } of chartRows) {
    const chartIndex = renderedChartCount;
    const card = document.createElement("figure"); card.className = "official-chart";
    try {
      renderChart(card, spec);
      const actions = document.createElement("div"); actions.className = "official-chart-actions";
      const explore = document.createElement("button"); explore.type = "button";
      explore.className = "v3-button v3-secondary"; explore.textContent = "Explorer / filtrer";
      explore.dataset.chartExploreGroup = spec.x_label || state.dashboardConfig?.groupColumn || "";
      const code = document.createElement("button"); code.type = "button";
      code.className = "v3-button v3-ghost"; code.textContent = "Voir le code";
      const codeDetails = document.createElement("details"); codeDetails.className = "official-chart-code";
      codeDetails.dataset.localCode = "";
      const codeSummary = document.createElement("summary"); codeSummary.textContent = `Code Python · ${spec.title || `Graphique ${chartIndex + 1}`}`;
      const chartOnlyCode = spec.code || (Array.isArray(operation.chart_codes) ? operation.chart_codes[chartIndex] : "") || operation.code || "Code indisponible.";
      const codePre = document.createElement("pre"); codePre.textContent = chartOnlyCode;
      codeDetails.append(codeSummary, codePre);
      code.addEventListener("click", () => { codeDetails.open = !codeDetails.open; if (codeDetails.open) codeDetails.scrollIntoView({ behavior: "smooth", block: "nearest" }); });
      actions.append(explore, code); card.append(actions, codeDetails);
      card.classList.add(chartIndex === 0 ? "official-chart-primary" : "official-chart-mini");
      (chartIndex === 0 ? $("dashboard-main-chart") : $("dashboard-mini-charts")).append(card);
      renderedChartCount += 1;
    } catch (failure) {
      chartFailure = failure.message || "La configuration de ce graphique est invalide.";
    }
  }
  if (!$("dashboard-main-chart").children.length) {
    const empty = document.createElement("section"); empty.className = "official-empty chart-empty";
    const noRows = localOperation?.results?.lignes === 0;
    const localError = localOperation?.error?.message || "";
    const localWarning = Array.isArray(localOperation?.warnings) ? localOperation.warnings.filter(Boolean).join(" · ") : "";
    empty.textContent = noRows
      ? "Aucune ligne ne correspond aux filtres actifs. Modifiez ou effacez les filtres pour afficher un graphique."
      : chartFailure || localError || localWarning || "Aucun graphique valide n’est disponible pour cette vue. Choisissez des variables compatibles ou créez un graphique.";
    $("dashboard-main-chart").append(empty);
  }
  const issues = Array.isArray(inspection?.quality_issues) ? inspection.quality_issues : [];
  text("dashboard-issue-count", issues.length ? `${issues.length} à vérifier` : "Aucun signalement");
  const issueList = $("dashboard-issues"); issueList.replaceChildren();
  for (const issue of issues.slice(0, 4)) {
    const item = document.createElement("li");
    item.textContent = `${issue.column || "Dataset"} · ${issue.message || "À vérifier"}`;
    issueList.append(item);
  }
  if (!issues.length) {
    const item = document.createElement("li"); item.textContent = "Aucune anomalie de profil détectée."; issueList.append(item);
  }
  const modelFilters = modelOperations.flatMap((operation) => Array.isArray(operation.filters) ? operation.filters : []);
  const appliedFilters = hasConfiguredFilters ? state.dashboardConfig.filters
    : modelFilters.length ? modelFilters : (localOperation?.filters || []);
  const filterView = $("dashboard-filter-view");
  filterView.hidden = !appliedFilters.length;
  if (appliedFilters.length) {
    text("dashboard-filter-label", `Vue filtrée · ${appliedFilters.map((filter) =>
      `${filter.column} ${filter.operator} ${JSON.stringify(filter.value)}`).join(" · ")}`);
  }
  renderGroundedReading(summary, { inspection, sourceRows: rowCount, localOperation, filters: appliedFilters, chartRows, kpis: agentKpis });
  renderQuality(inspection); renderFilteredData(localOperation, inspection, appliedFilters); renderEvidence(response);
  text("report-title", "Rapport d’analyse"); text("report-file", name);
  emitDc("dc:dashboard", { api: state.api, ref: state.ref, name, response, inspection, chartRows, kpis: agentKpis, appliedFilters, excludeSuspects, localOperation });
  emitState();
  const reportSummary = $("report-summary"); reportSummary.replaceChildren();
  renderGroundedReading(reportSummary, { inspection, sourceRows: rowCount, localOperation, filters: appliedFilters, chartRows, kpis: agentKpis }, false);
  const warnings = [...(response.warnings || []), ...operations.flatMap((op) => op.warnings || [])];
  renderReportContents({ inspection, sourceRows: rowCount, localOperation, filters: appliedFilters,
    excludeSuspects, kpis: agentKpis, chartRows, operations, warnings });
  const overviewTab = document.querySelector('.v3-tabs [data-tab="overview"]');
  for (const tab of document.querySelectorAll(".v3-tabs [data-tab]")) tab.removeAttribute("aria-current");
  overviewTab?.setAttribute("aria-current", "page");
  applyDashboardTab("overview");
  try {
    const saved = JSON.parse(localStorage.getItem(dashboardCacheKey(state.ref)) || "null");
    if (saved?.activePanel) applyDashboardTab(saved.activePanel);
  } catch { /* vue d'ensemble par défaut */ }
  try {
    localStorage.setItem(dashboardCacheKey(state.ref), JSON.stringify({
      ref: state.ref, dashboardConfig: state.dashboardConfig,
      activePanel: document.querySelector(".v3-tabs [aria-current='page']")?.dataset.tab || "overview",
    }));
  } catch { /* la mémoire serveur permet de reprendre la conversation si le cache navigateur est plein */ }
}

async function ensureProject() {
  if ($("project-select").value) return $("project-select").value;
  const name = (state.file?.name || "Mon premier projet").replace(/\.(csv|tsv|xlsx|xls|json|pdf)$/i, "").slice(0, 120) || "Mon premier projet";
  const result = await state.api.createProject(name);
  await refreshProjects(result.project_id);
  return result.project_id;
}
async function ensureDashboardRuntime() {
  const refKey = dashboardRefKey(state.ref);
  if (state.runtime && state.runtime.refKey !== refKey) { state.runtime.close(); state.runtime = null; }
  if (!state.runtime || state.runtime.socket.readyState > 1) {
    state.runtime = await createWorkspaceRuntime({ api: state.api, ref: state.ref });
    state.runtime.refKey = refKey;
  }
  await state.runtime.ready;
}
async function executeDashboardView(config) {
  await ensureDashboardRuntime();
  const code = buildDashboardCode(state.inspection, config);
  const chartCodes = buildDashboardChartCodes(state.inspection, config);
  const operation = await state.runtime.execution.runLocalAnalysis({
    ref: state.ref, code, filters: config.filters || [], timeoutMs: 45_000,
  });
  if (operation.status !== "succeeded") throw new Error(operation.error?.message || "Le calcul du dashboard a échoué.");
  const charts = Array.isArray(operation.charts)
    ? operation.charts.map((chart, idx) => ({ ...chart, code: chartCodes[idx] || chart.code || "" }))
    : [];
  return { ...operation, charts, chart_codes: chartCodes, local_dashboard: true };
}
async function updateDashboardView(config) {
  if (state.busy || !state.ref || !state.inspection || !state.response) return;
  state.busy = true;
  text("quality-state", "Mise à jour de la vue…");
  const panel = document.querySelector("[data-panel='overview']");
  panel.inert = true; panel.setAttribute("aria-busy", "true");
  try {
    const operation = await executeDashboardView(config);
    state.dashboardConfig = { ...config, forceLocalView: true, refKey: dashboardRefKey(state.ref) };
    state.response = { ...state.response,
      operations: [...(state.response.operations || []).filter((item) => !item.local_dashboard), operation] };
    renderDashboard(state.response, state.inspection);
  } catch (failure) {
    text("quality-state", "Vue inchangée"); error(failure.message || "Impossible de recalculer cette vue.");
  } finally { state.busy = false; panel.inert = false; panel.removeAttribute("aria-busy"); }
}
async function runAnalysis(question, file = null) {
  if (state.busy) return;
  const contextEpoch = state.contextEpoch;
  const contextIsCurrent = () => contextEpoch === state.contextEpoch;
  if (!file && !state.ref) {
    error("Joignez un fichier ou choisissez un dataset avant d’envoyer votre question.");
    if (state.api) $("home-input").focus();
    return;
  }
  state.busy = true; error(""); workspaceStatus("");
  const isFollowup = Boolean(state.response && !file && state.lastRef === JSON.stringify(state.ref));
  const ask = question.trim() || "Présente les principales caractéristiques de ce dataset et propose une première analyse utile.";
  $("home-send").disabled = true; $("drawer-send").disabled = true;
  $("home-form").setAttribute("aria-busy", "true"); $("drawer-form").setAttribute("aria-busy", "true");
  state.history.push({ role: "user", content: ask });
  state.pending = "Analyse de votre question…"; syncThreads();
  if (isFollowup && root.dataset.view === "dashboard" && root.dataset.stitchActive !== "agent") openDrawer();
  else if (isFollowup && root.dataset.stitchActive !== "agent") showView("chat");
  else if (isFollowup) closeDrawer();
  else { showView("processing"); text("processing-file", file?.name || getDatasetName()); setProcessingStep("upload"); }
  try {
    if (file) {
      if (file.size > 50 * 1024 * 1024) throw new Error("Le fichier dépasse la limite de 50 Mo.");
      const projectId = await ensureProject();
      const result = await state.api.uploadDataset(projectId, file,
        { sheetName: state.sheetName, headerRow: state.headerRow });
      if (!contextIsCurrent()) return;
      await refreshDatasets(`${result.ref.dataset_id}:${result.ref.version_id}`);
      if (!contextIsCurrent()) return;
      state.ref = result.ref;
      state.dashboardConfig = null;
      // Le fichier vient d’être enregistré par le serveur. Le conserver dans state.file
      // provoquerait une seconde importation si le formulaire d’accueil était réutilisé.
      state.file = null;
    }
    if (!state.ref) throw new Error("Choisis un dataset ou joins un fichier CSV, TSV, XLSX, XLS, JSON tabulaire ou PDF avant d’envoyer ta question.");
    if (!isFollowup) { setProcessingStep("inspect"); state.inspection = await state.api.inspectDataset(state.ref); }
    if (!contextIsCurrent()) return;
    const activeRefKey = dashboardRefKey(state.ref);
    if (!state.dashboardConfig || state.dashboardConfig.refKey !== activeRefKey) {
      state.dashboardConfig = { ...createDashboardConfig(state.inspection), refKey: activeRefKey };
    }
    if (!isFollowup) setProcessingStep("runtime");
    if (state.runtime && state.runtime.refKey !== dashboardRefKey(state.ref)) state.runtime.close();
    if (!state.runtime || state.runtime.socket.readyState > 1) {
      state.runtime = await createWorkspaceRuntime({ api: state.api, ref: state.ref });
      state.runtime.refKey = dashboardRefKey(state.ref);
    }
    await state.runtime.ready;
    if (!contextIsCurrent()) return;
    if (!isFollowup) setProcessingStep("agent");
    const activeFilters = isFollowup ? activeFilterContext() : [];
    const contextualAsk = activeFilters.length
      ? `${ask}\n\nFiltres actifs du tableau de bord : ${formatFilterContext(activeFilters)}. Interprète la question dans ce périmètre.`
      : ask;
    let response;
    try { response = await state.api.ask(state.ref, contextualAsk, state.threadId); }
    catch (failure) {
      response = { answer: `L’agent n’a pas pu répondre : ${failure.message || "erreur inconnue"}. Les indicateurs et graphiques locaux restent disponibles.`,
        status: "needs_review", operations: [], warnings: [failure.message || "Réponse de l’agent indisponible."], models_used: [] };
    }
    if (!contextIsCurrent()) return;
    if (response.thread_id) {
      state.threadId = response.thread_id;
      saveActiveThreadId(state.ref, state.threadId);
      try { state.threads = await state.api.listThreads(state.ref); } catch { /* facultatif */ }
    }
    if (isFollowup) {
      // Une question de suivi utilise le dataset déjà sélectionné et le runtime déjà ouvert.
      // On fusionne les nouvelles opérations pour mettre à jour la preuve visuelle et le code.
      state.pending = "";
      state.lastRef = JSON.stringify(state.ref);
      const newOps = Array.isArray(response.operations) ? response.operations : [];
      if (state.response) {
        const mergedModels = [...new Set([...(state.response.models_used || []), ...(response.models_used || [])])];
        const mergedWarnings = [...new Set([...(state.response.warnings || []), ...(response.warnings || [])])];
        state.response = {
          ...state.response,
          answer: response.answer || state.response.answer,
          status: response.status || state.response.status,
          operations: [...(state.response.operations || []), ...newOps],
          warnings: mergedWarnings,
          models_used: mergedModels,
        };
      } else {
        state.response = response;
      }
      const msgCharts = Array.isArray(response.charts) && response.charts.length
        ? response.charts : extractMessageCharts(response);
      const msgKpis = Array.isArray(response.kpis) && response.kpis.length
        ? response.kpis : extractMessageKpis(response);
      state.history.push({ role: "assistant", content: response.answer || "L’agent n’a pas fourni de réponse.",
        model: response.models_used?.join(" · ") || "",
        message_id: response.assistant_message_id || "",
        charts: msgCharts,
        kpis: msgKpis,
        operations: newOps });
      syncThreads();
      if (msgCharts.length || newOps.some((op) => op.code)) {
        emitDc("dc:agent-reply", { response, hasCharts: msgCharts.length > 0 });
      }
      return;
    }
    if (!(state.dashboardConfig.filters || []).length) {
      const agentFilters = (response.operations || []).filter((operation) => operation.status === "succeeded")
        .flatMap((operation) => Array.isArray(operation.filters) ? operation.filters : [])
        .filter((filter) => filter && typeof filter.column === "string" && filter.column
          && ["eq", "ne", "gt", "gte", "lt", "lte", "in", "not_in", "contains"].includes(filter.operator)
          && Object.hasOwn(filter, "value"));
      const uniqueFilters = [...new Map(agentFilters.map((filter) => [JSON.stringify(filter), filter])).values()].slice(0, 8);
      if (uniqueFilters.length) state.dashboardConfig = { ...state.dashboardConfig, filters: uniqueFilters, forceLocalView: true };
    }
    const modelOperations = (response.operations || []).filter((operation) => operation.status === "succeeded");
    const modelKpiCount = new Set(modelOperations.flatMap((operation) => operation.kpis || [])
      .filter((kpi) => kpi && typeof kpi.label === "string" && kpi.label.trim()
        && kpi.value != null && Number.isFinite(Number(kpi.value)))
      .map(kpiIdentity)).size;
    const modelChartCount = usableChartCount(modelOperations);
    if (state.dashboardConfig.filters?.length || state.dashboardConfig.excludeSuspects
        || modelKpiCount < 4 || modelChartCount < 4) {
      try {
        const localOperation = await executeDashboardView(state.dashboardConfig);
        if (!contextIsCurrent()) return;
        response = { ...response, status: response.status === "failed" ? "needs_review" : response.status,
          operations: [...(response.operations || []).filter((operation) => !operation.local_dashboard), localOperation] };
      } catch (failure) {
        response = { ...response, warnings: [...(response.warnings || []), `Complément local indisponible : ${failure.message || "erreur de calcul"}`] };
      }
    }
    state.pending = ""; state.lastRef = JSON.stringify(state.ref);
    state.history.push({ role: "assistant", content: response.answer || "L’agent n’a pas fourni de réponse.",
      model: response.models_used?.join(" · ") || "",
      message_id: response.assistant_message_id || "",
      charts: Array.isArray(response.charts) && response.charts.length ? response.charts : extractMessageCharts(response),
      kpis: Array.isArray(response.kpis) && response.kpis.length ? response.kpis : extractMessageKpis(response),
      operations: (response.operations || []).filter((op) => !op.local_dashboard) });
    syncThreads(); renderDashboard(response, state.inspection);
    if (!isFollowup) showView("dashboard");
  } catch (failure) {
    if (!contextIsCurrent()) return;
    state.pending = "";
    state.history.push({ role: "assistant", content: `L’analyse n’a pas abouti : ${failure.message || "erreur inconnue"}` });
    syncThreads(); error(failure.message || "Une erreur est survenue pendant l’analyse.");
    if (!isFollowup) showView("chat");
  } finally {
    if (contextIsCurrent()) {
      state.busy = false;
      $("home-send").disabled = !state.api; $("drawer-send").disabled = !state.api;
      $("home-form").removeAttribute("aria-busy"); $("drawer-form").removeAttribute("aria-busy");
      emitState();
    }
  }
}
function pickFile() { $("file-input").click(); }
async function setFile(file) {
  if (!file) return;
  if (!/\.(csv|tsv|xlsx|xls|json|pdf)$/i.test(file.name)
      && !["text/csv", "text/tab-separated-values", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "application/vnd.ms-excel", "application/json", "application/pdf"].includes(file.type)) {
    state.file = null; state.sheetName = ""; state.headerRow = 1;
    $("file-input").value = ""; $("attachment").hidden = true;
    $("sheet-picker").hidden = true; $("header-row-picker").hidden = true;
    error("Sélectionne un fichier CSV, TSV, XLSX, XLS, JSON tabulaire ou PDF."); return;
  }
  if (file.size > 50 * 1024 * 1024) {
    state.file = null; state.sheetName = ""; state.headerRow = 1;
    $("file-input").value = ""; $("attachment").hidden = true;
    $("sheet-picker").hidden = true; $("header-row-picker").hidden = true;
    error("Le fichier dépasse la limite de 50 Mo. Choisis un fichier plus petit."); return;
  }
  if (root.dataset.view === "dashboard") resetSourceView();
  if (root.dataset.stitchActive !== "import") emitDc("dc:navigate", { nav: "import" });
  try {
    state.sheetName = "";
    state.headerRow = 1; $("header-row").value = "1";
    const isExcel = /\.(xlsx|xls)$/i.test(file.name);
    const picker = $("sheet-picker"); picker.hidden = true;
    $("header-row-picker").hidden = !isExcel;
    if (isExcel) {
      const projectId = await ensureProject();
      const preview = await state.api.previewWorkbook(projectId, file);
      const select = $("sheet-name"); select.replaceChildren();
      for (const sheet of preview.sheets || []) select.add(new Option(sheet, sheet));
      if (!select.options.length) throw new Error("Aucune feuille n’est présente dans ce classeur.");
      state.sheetName = select.value;
      picker.hidden = select.options.length < 2;
    }
    state.file = file;
    text("attachment-name", file.name);
    text("attachment-type", getDatasetType(file.name));
    text("attachment-info", `${(file.size / 1024 / 1024).toFixed(2)} Mo · importé au lancement de l’analyse`);
    $("attachment").hidden = false; error(""); workspaceStatus("");
    emitDc("dc:file", { file, name: file.name, type: getDatasetType(file.name) });
    if (root.dataset.stitchActive !== "import") $("home-input").focus();
  } catch (failure) {
    state.file = null; state.sheetName = ""; state.headerRow = 1;
    $("file-input").value = ""; $("attachment").hidden = true;
    $("sheet-picker").hidden = true; $("header-row-picker").hidden = true;
    error(failure.message || "Impossible de lire ce fichier.");
  }
}

$("theme-button").addEventListener("click", () => setTheme(root.dataset.theme === "dark" ? "light" : "dark"));
$("logout-button").addEventListener("click", () => {
  void fetch("/api/auth/logout", { method: "POST", credentials: "same-origin", cache: "no-store" }).catch(() => {});
  try { localStorage.removeItem("dc-access-token"); } catch { /* ancienne session facultative */ }
  try { sessionStorage.removeItem("dc-access-token"); } catch { /* ancienne session facultative */ }
  state.runtime?.close(); state.runtime = null; state.api = null; state.token = ""; state.user = null; state.ref = null; state.history = []; state.file = null;
  if ($("st-avatar-btn")) { $("st-avatar-btn").textContent = "DC"; $("st-avatar-btn").title = "Paramètres du projet"; }
  showAuthCard("Session fermée. Reconnecte-toi pour reprendre l’analyse.");
  $("attachment").hidden = true; syncThreads(); showView("chat");
});
$("new-analysis").addEventListener("click", resetSourceView);
$("new-project").addEventListener("click", () => $("project-dialog").showModal());
$("cancel-project").addEventListener("click", () => $("project-dialog").close());
$("project-form").addEventListener("submit", async (event) => {
  event.preventDefault(); try { const result = await state.api.createProject($("project-name").value.trim()); $("project-name").value = ""; $("project-dialog").close(); resetSourceView(); await refreshProjects(result.project_id); await restoreSavedDashboard(); } catch (failure) { error(failure.message); }
});
$("project-select").addEventListener("change", async () => {
  resetSourceView();
  const changeEpoch = state.contextEpoch;
  workspaceStatus("Chargement des données du projet…");
  try {
    localStorage.setItem("dc-active-project", $("project-select").value);
    await refreshDatasets();
    if (changeEpoch !== state.contextEpoch) return;
    await restoreSavedDashboard();
  } catch (failure) {
    if (changeEpoch !== state.contextEpoch) return;
    workspaceStatus(""); error(failure.message);
  }
});
$("dataset-select").addEventListener("change", async () => {
  const selected = currentRefFromSelect(); resetSourceView(); state.ref = selected;
  const changeEpoch = state.contextEpoch;
  if (!selected) { workspaceStatus("Sélectionne un dataset pour reprendre ou démarrer une analyse."); return; }
  workspaceStatus("Ouverture du dataset…");
  try {
    localStorage.setItem(activeDatasetKey(selected.project_id), `${selected.dataset_id}:${selected.version_id}`);
    await restoreSavedDashboard();
  } catch (failure) {
    if (changeEpoch !== state.contextEpoch) return;
    workspaceStatus(""); error(failure.message);
  }
});
$("toolbar-attach").addEventListener("click", pickFile); $("attach").addEventListener("click", pickFile); $("import-main").addEventListener("click", pickFile);
$("file-input").addEventListener("change", () => setFile($("file-input").files[0]));
let fileDragDepth = 0;
function isFileDrag(event) { return Array.from(event.dataTransfer?.types || []).includes("Files"); }
document.addEventListener("dragenter", (event) => {
  if (!isFileDrag(event)) return;
  event.preventDefault(); fileDragDepth += 1; $("drop-overlay").hidden = false;
});
document.addEventListener("dragover", (event) => {
  if (!isFileDrag(event)) return;
  event.preventDefault(); if (event.dataTransfer) event.dataTransfer.dropEffect = "copy";
});
document.addEventListener("dragleave", () => {
  if (!fileDragDepth) return;
  fileDragDepth -= 1;
  if (!fileDragDepth) $("drop-overlay").hidden = true;
});
document.addEventListener("drop", (event) => {
  if (!isFileDrag(event)) return;
  event.preventDefault(); fileDragDepth = 0; $("drop-overlay").hidden = true;
  if (!root.contains(event.target)) return;
  const files = Array.from(event.dataTransfer?.files || []);
  if (!state.api) { error("La session locale n’est pas prête. Réessaie après la connexion."); return; }
  if (state.busy) { error("Attends la fin de l’analyse en cours avant d’ajouter un fichier."); return; }
  if (files.length !== 1) { error("Dépose un seul fichier à la fois."); return; }
  void setFile(files[0]);
});
$("sheet-name").addEventListener("change", () => { state.sheetName = $("sheet-name").value; });
$("header-row").addEventListener("change", () => { state.headerRow = Number($("header-row").value) || 1; });
$("remove-file").addEventListener("click", () => {
  state.file = null; state.sheetName = ""; state.headerRow = 1;
  $("file-input").value = ""; $("header-row").value = "1";
  $("attachment").hidden = true; $("sheet-picker").hidden = true;
  $("header-row-picker").hidden = true;
  emitDc("dc:file", { file: null });
});
$("open-sources").addEventListener("click", () => { $("sample-picker").hidden = false; $("project-select").focus(); });
$("use-selected-dataset").addEventListener("click", () => { state.ref = currentRefFromSelect(); if (!state.ref) { error("Sélectionne un dataset dans la barre des sources."); return; } $("sample-picker").hidden = true; $("home-input").focus(); });
$("home-form").addEventListener("submit", (event) => { event.preventDefault(); const question = $("home-input").value; const file = state.file; if (file || state.ref) $("home-input").value = ""; runAnalysis(question, file); });
$("drawer-form").addEventListener("submit", (event) => { event.preventDefault(); const question = $("drawer-input").value; if (state.ref) $("drawer-input").value = ""; runAnalysis(question); });
for (const button of document.querySelectorAll("#starter-questions [data-prompt]")) button.addEventListener("click", () => {
  $("home-input").value = button.dataset.prompt || "";
  if (state.file || state.ref) $("home-form").requestSubmit();
  else { error("Joignez un fichier ou choisissez un dataset pour lancer cette question."); $("attach").focus(); }
});
for (const input of [$("home-input"), $("drawer-input")]) input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    input.form?.requestSubmit();
  }
});
$("open-drawer").addEventListener("click", () => $("drawer").hidden ? openDrawer() : closeDrawer()); $("close-drawer").addEventListener("click", closeDrawer);
$("back-chat").addEventListener("click", () => showView("chat"));
let printReturnTab = "overview";
$("print-report").addEventListener("click", () => {
  if (state.standaloneQuality) return;
  printReturnTab = document.querySelector('.v3-tabs [aria-current="page"]')?.dataset.tab || "overview";
  document.querySelector('.v3-tabs [data-tab="report"]')?.click();
  window.requestAnimationFrame(() => window.print());
});
window.addEventListener("afterprint", () => {
  document.querySelector(`.v3-tabs [data-tab="${printReturnTab}"]`)?.click();
});
$("analyze-prepared-version").addEventListener("click", () => {
  void runAnalysis("Analyse cette version préparée. Décris son profil et ses limites, puis fournis des KPI et graphiques issus de calculs exécutés.");
});
function populateColumnSelect(select, { allowNone = false } = {}) {
  select.replaceChildren();
  if (allowNone) select.add(new Option("Aucun filtre", ""));
  const columns = Array.isArray(state.inspection?.schema) ? state.inspection.schema : [];
  for (const column of columns) select.add(new Option(column.name, column.name));
  if (!select.options.length) select.add(new Option("Aucune colonne disponible", ""));
}
function populateMetricColumnSelect(select, selected = "") {
  select.replaceChildren(new Option("Nombre de lignes", "__rows__"));
  for (const column of inferDashboardColumns(state.inspection).numeric) {
    if (["identifier", "time"].includes(state.inspection?.semantic_map?.[column.name]?.role)) continue;
    select.add(new Option(column.name, column.name));
  }
  select.value = selected || "__rows__";
}
function populateChartGroupSelect(select, { type = "bar", metricColumn = "", selected = "" } = {}) {
  select.replaceChildren(new Option(type === "scatter" ? "Choisir l’axe X" : "Toutes les valeurs", ""));
  const columns = inferDashboardColumns(state.inspection);
  const choices = type === "scatter"
    ? columns.numeric.filter((column) => column.name !== metricColumn)
    : columns.groups;
  for (const column of choices) select.add(new Option(column.name, column.name));
  if (selected && [...select.options].some((option) => option.value === selected)) select.value = selected;
}
function metricConfig(value) {
  return value === "__rows__" ? { metricKey: "count:__rows__", metricColumn: "" }
    : { metricKey: `sum:${value}`, metricColumn: value };
}
function chartValidationMessage({ type, metricColumn, groupColumn, xColumn = "" }) {
  if (type === "histogram" && !metricColumn) return "Un histogramme exige une mesure numérique. Choisis une mesure dans le menu.";
  if (["line", "area"].includes(type) && !groupColumn) return "Choisis une variable de temps ou une catégorie pour tracer cette évolution.";
  if (["pie", "donut"].includes(type) && !groupColumn) return "Choisis une catégorie pour répartir les parts du graphique.";
  if (["pie", "donut"].includes(type) && metricColumn) {
    const minimum = state.inspection?.profile?.[metricColumn]?.min;
    const maximum = state.inspection?.profile?.[metricColumn]?.max;
    if (Number.isFinite(minimum) && minimum < 0) return "Un graphique en parts ne peut pas représenter cette mesure négative. Choisis des barres ou une ligne.";
    if (Number.isFinite(maximum) && maximum <= 0) return "Cette mesure ne contient aucune valeur positive à répartir. Choisis des barres ou une ligne.";
  }
  if (type === "scatter" && (!metricColumn || !xColumn || metricColumn === xColumn)) {
    return "Un nuage de points exige deux mesures numériques différentes, une pour chaque axe.";
  }
  return "";
}
function availableDashboardKpis() {
  const operations = state.response?.operations || [];
  const rows = [...operations].reverse().flatMap((operation) => Array.isArray(operation.kpis) ? operation.kpis : []);
  const seen = new Set();
  return rows.filter((kpi) => kpi && typeof kpi.id === "string" && typeof kpi.label === "string"
      && Number.isFinite(Number(kpi.value)) && !seen.has(kpi.id) && seen.add(kpi.id));
}
function populateMetricSelect(selectedKey = "") {
  const select = $("indicator-metric"); select.replaceChildren();
  for (const kpi of availableDashboardKpis()) select.add(new Option(`${kpi.label} · ${kpi.value}${kpi.unit ? ` ${kpi.unit}` : ""}`, kpi.id));
  if (selectedKey && [...select.options].some((option) => option.value === selectedKey)) select.value = selectedKey;
}
function selectedIndicatorConfig() {
  const kpi = availableDashboardKpis().find((item) => item.id === $("indicator-metric").value);
  const filterColumn = $("indicator-filter-column").value;
  const raw = $("indicator-filter-value").value.trim();
  const filterType = state.inspection?.schema?.find((column) => column.name === filterColumn)?.physical_type;
  const numeric = Number(raw);
  const value = ["integer", "number"].includes(filterType) && raw !== "" && Number.isFinite(numeric)
    ? numeric : filterType === "boolean" ? /^(true|yes|1)$/i.test(raw) : raw;
  return { ...state.dashboardConfig,
    metricKey: kpi?.id || state.dashboardConfig?.metricKey,
    metricColumn: kpi?.metric_column || state.dashboardConfig?.metricColumn || "",
    groupColumn: $("indicator-group").value,
    ...(state.dashboardConfig?.chartType === "scatter" ? { xColumn: $("indicator-group").value } : {}),
    filters: filterColumn && raw !== "" ? [{ column: filterColumn, operator: "eq", value }] : [],
  };
}
function refreshIndicatorPreview() {
  const config = selectedIndicatorConfig();
  const kpi = availableDashboardKpis().find((item) => item.id === config.metricKey);
  text("indicator-preview", `${kpi?.label || "Indicateur"} par ${config.groupColumn || "lignes"}` +
    (config.filters.length ? ` · ${config.filters[0].column} = ${JSON.stringify(config.filters[0].value)}` : " · aucun filtre"));
  $("indicator-preview-code").textContent = buildDashboardCode(state.inspection, config);
}
function openIndicatorDialog(metricKey = "", groupColumn = "") {
  populateMetricSelect(metricKey);
  const chosen = availableDashboardKpis().find((item) => item.id === $("indicator-metric").value);
  text("indicator-title", chosen?.label || "Indicateur");
  const chartType = state.dashboardConfig?.chartType || "bar";
  const groupColumns = chartType === "scatter"
    ? inferDashboardColumns(state.inspection).numeric
    : inferDashboardColumns(state.inspection).groups;
  $("indicator-group").replaceChildren();
  for (const column of groupColumns) $("indicator-group").add(new Option(column.name, column.name));
  if (!groupColumns.length) $("indicator-group").add(new Option("Aucune variable compatible", ""));
  if (groupColumn) $("indicator-group").value = groupColumn;
  else if (state.dashboardConfig?.groupColumn) $("indicator-group").value = state.dashboardConfig.groupColumn;
  populateColumnSelect($("indicator-filter-column"), { allowNone: true });
  const rule = state.dashboardConfig?.filters?.[0];
  if (rule) {
    $("indicator-filter-column").value = rule.column;
    $("indicator-filter-column").dispatchEvent(new Event("change"));
    $("indicator-filter-value").value = String(rule.value);
  } else {
    $("indicator-filter-value").value = "";
    $("indicator-filter-value-select").replaceChildren(new Option("Choisis une colonne d’abord", ""));
    $("indicator-filter-value-select").disabled = true;
  }
  $("indicator-preview-code").hidden = true;
  refreshIndicatorPreview();
  $("indicator-dialog").showModal();
}
function showCodeEvidence(operationId = state.response?.operations?.at(-1)?.operation_id || "") {
  $("indicator-dialog").close(); $("chart-dialog").close();
  $("dashboard-evidence").hidden = false; $("dashboard-evidence").open = true;
  const proof = [...$("dashboard-evidence-content").children]
    .find((item) => item.dataset.operationId === operationId);
  const codeBlock = [...(proof?.querySelectorAll("details[data-operation-code]") || [])][0];
  if (codeBlock) codeBlock.open = true;
  (codeBlock || proof || $("dashboard-evidence")).scrollIntoView({ behavior: "smooth", block: "center" });
}
$("retry-session").addEventListener("click", connectLocalSession);
$("indicator-dialog").addEventListener("click", (event) => { if (event.target === $("indicator-dialog")) $("indicator-dialog").close(); });
$("chart-dialog").addEventListener("click", (event) => { if (event.target === $("chart-dialog")) $("chart-dialog").close(); });
$("close-indicator").addEventListener("click", () => $("indicator-dialog").close());
$("close-chart").addEventListener("click", () => $("chart-dialog").close());
$("indicator-code").addEventListener("click", () => { $("indicator-preview-code").hidden = !$("indicator-preview-code").hidden; });
$("chart-code").addEventListener("click", () => { $("chart-preview-code").hidden = !$("chart-preview-code").hidden; });
$("chart-goal").addEventListener("input", syncChartDialog);
$("dashboard-last-action-code").addEventListener("click", () => {
  const operation = lastAgentOperation();
  if (operation) showCodeEvidence(operation.operation_id || "");
});
$("dashboard-chart-code").addEventListener("click", () => {
  const details = [...document.querySelectorAll("#dashboard-main-chart .official-chart-code, #dashboard-mini-charts .official-chart-code")];
  const open = details.some((item) => !item.open);
  for (const item of details) item.open = open;
  details[0]?.scrollIntoView({ behavior: "smooth", block: "nearest" });
});
function syncChartDialog() {
  const requested = $("chart-kind").value;
  const metricColumn = $("chart-metric").value === "__rows__" ? "" : $("chart-metric").value;
  const scatter = requested === "scatter";
  $("chart-group").hidden = scatter;
  $("chart-group-label").hidden = scatter;
  $("chart-x-column").hidden = !scatter;
  $("chart-x-label").hidden = !scatter;
  $("chart-group-label").textContent = requested === "histogram" ? "Regroupement (facultatif)" : "Variable ou dimension à explorer";
  const groupColumn = scatter ? "" : $("chart-group").value;
  const xColumn = scatter ? $("chart-x-column").value : "";
  const type = requested === "adapté"
    ? (inferDashboardColumns(state.inspection).time.some((column) => column.name === groupColumn) ? "line" : "bar")
    : requested;
  const message = chartValidationMessage({ type, metricColumn, groupColumn, xColumn });
  const feedback = $("chart-feedback");
  feedback.textContent = message;
  feedback.hidden = !message;
  $("chart-form").querySelector('[type="submit"]').disabled = Boolean(message);
  $("chart-preview-code").textContent = buildDashboardCode(state.inspection, chartDialogConfig());
}
function chartDialogConfig() {
  const requested = $("chart-kind").value;
  const scatter = requested === "scatter";
  const group = scatter ? "" : $("chart-group").value;
  const xColumn = scatter ? $("chart-x-column").value : "";
  const measure = metricConfig($("chart-metric").value);
  const kind = requested === "adapté"
    ? (inferDashboardColumns(state.inspection).time.some((column) => column.name === group) ? "line" : "bar") : requested;
  const dimensions = scatter ? `${xColumn} × ${measure.metricColumn}` : group || measure.metricColumn || "dataset";
  const title = $("chart-goal").value.trim() || `${kind === "histogram" ? "Distribution" : "Analyse"} · ${dimensions}`;
  const extraCharts = [...(state.dashboardConfig?.extraCharts || []),
    { groupColumn: scatter ? xColumn : group, xColumn, metricColumn: measure.metricColumn,
      metricKey: measure.metricKey, chartType: kind, title }].slice(-3);
  return { ...state.dashboardConfig, extraCharts };
}
$("chart-kind").addEventListener("change", () => {
  const metricColumn = $("chart-metric").value === "__rows__" ? "" : $("chart-metric").value;
  if ($("chart-kind").value === "scatter") {
    populateChartGroupSelect($("chart-x-column"), { type: "scatter", metricColumn,
      selected: state.dashboardConfig?.xColumn || "" });
  } else {
    populateChartGroupSelect($("chart-group"), { type: $("chart-kind").value,
      metricColumn, selected: state.dashboardConfig?.groupColumn || "" });
  }
  syncChartDialog();
});
$("chart-metric").addEventListener("change", () => {
  const metricColumn = $("chart-metric").value === "__rows__" ? "" : $("chart-metric").value;
  const type = $("chart-kind").value;
  if (type === "scatter") populateChartGroupSelect($("chart-x-column"), { type, metricColumn });
  syncChartDialog();
});
for (const id of ["chart-group", "chart-x-column"]) $(id).addEventListener("change", syncChartDialog);
$("add-chart").addEventListener("click", () => {
  const metricColumn = state.dashboardConfig?.metricColumn || "";
  populateMetricColumnSelect($("chart-metric"), metricColumn || "__rows__");
  populateChartGroupSelect($("chart-group"), { type: $("chart-kind").value,
    metricColumn, selected: state.dashboardConfig?.groupColumn || "" });
  populateChartGroupSelect($("chart-x-column"), { type: "scatter", metricColumn,
    selected: state.dashboardConfig?.xColumn || "" });
  syncChartDialog();
  $("chart-dialog").showModal();
});
$("clear-dashboard-filter").addEventListener("click", () => {
  void updateDashboardView({ ...state.dashboardConfig, filters: [] });
});
$("include-suspects").addEventListener("click", () => {
  void updateDashboardView({ ...state.dashboardConfig, excludeSuspects: false });
});
$("exclude-suspects").addEventListener("click", () => {
  void updateDashboardView({ ...state.dashboardConfig, excludeSuspects: true });
});
$("quality-download-source").addEventListener("click", async () => {
  if (!state.ref || !state.api) return;
  const button = $("quality-download-source"); button.disabled = true;
  try {
    const blob = await state.api.getDatasetSource(state.ref);
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a"); link.href = url; link.download = getDatasetName();
    document.body.append(link); link.click(); link.remove(); URL.revokeObjectURL(url);
  } catch (failure) {
    error(failure.message || "La source originale n’a pas pu être téléchargée.");
  } finally { button.disabled = false; }
});
$("quality-download-current").addEventListener("click", async () => {
  if (!state.ref || !state.api) return;
  const button = $("quality-download-current"); button.disabled = true;
  try {
    const content = await state.api.getDatasetCsv(state.ref);
    const base = getDatasetName().replace(/\.[^.]+$/, "") || "dataset";
    const url = URL.createObjectURL(new Blob([content], { type: "text/csv;charset=utf-8" }));
    const link = document.createElement("a"); link.href = url; link.download = `${base}-version-active.csv`;
    document.body.append(link); link.click(); link.remove(); URL.revokeObjectURL(url);
  } catch (failure) {
    error(failure.message || "La version active n’a pas pu être téléchargée.");
  } finally { button.disabled = false; }
});
$("dashboard-chart-group").addEventListener("change", () => {
  const chartType = $("dashboard-chart-kind").value;
  const groupColumn = $("dashboard-chart-group").value;
  const config = { ...state.dashboardConfig, groupColumn,
    ...(chartType === "scatter" ? { xColumn: groupColumn } : {}) };
  const message = chartValidationMessage({ type: chartType, metricColumn: config.metricColumn, groupColumn,
    xColumn: chartType === "scatter" ? groupColumn : "" });
  if (message) { error(message); $("dashboard-chart-group").value = state.dashboardConfig?.groupColumn || ""; return; }
  void updateDashboardView(config);
});
$("dashboard-chart-kind").addEventListener("change", () => {
  const chartType = $("dashboard-chart-kind").value;
  const metricColumn = state.dashboardConfig?.metricColumn || "";
  const selected = chartType === "scatter"
    ? state.dashboardConfig?.xColumn || state.dashboardConfig?.groupColumn || ""
    : state.dashboardConfig?.groupColumn || "";
  populateChartGroupSelect($("dashboard-chart-group"), { type: chartType, metricColumn, selected });
  if (chartType !== "scatter" && !$("dashboard-chart-group").value) {
    const fallbackGroup = inferDashboardColumns(state.inspection).groups[0]?.name || "";
    if (fallbackGroup) $("dashboard-chart-group").value = fallbackGroup;
  }
  $("dashboard-chart-group-label").textContent = chartType === "scatter" ? "Axe X" : "Découper par";
  const groupColumn = $("dashboard-chart-group").value;
  const message = chartValidationMessage({ type: chartType, metricColumn, groupColumn,
    xColumn: chartType === "scatter" ? groupColumn : "" });
  if (message) {
    $("dashboard-chart-kind").value = state.dashboardConfig?.chartType || "bar";
    const priorType = $("dashboard-chart-kind").value;
    populateChartGroupSelect($("dashboard-chart-group"), { type: priorType,
      metricColumn, selected: state.dashboardConfig?.groupColumn || "" });
    $("dashboard-chart-group-label").textContent = priorType === "scatter" ? "Axe X" : "Découper par";
    error(message); return;
  }
  error("");
  void updateDashboardView({ ...state.dashboardConfig, chartType, groupColumn,
    ...(chartType === "scatter" ? { xColumn: groupColumn } : { xColumn: "" }) });
});
$("dashboard-chart-metric").addEventListener("change", () => {
  const nextMetric = metricConfig($("dashboard-chart-metric").value);
  const type = $("dashboard-chart-kind").value;
  const message = chartValidationMessage({ type, metricColumn: nextMetric.metricColumn,
    groupColumn: $("dashboard-chart-group").value,
    xColumn: type === "scatter" ? $("dashboard-chart-group").value : "" });
  if (message) {
    $("dashboard-chart-metric").value = state.dashboardConfig?.metricColumn || "__rows__";
    error(message); return;
  }
  error("");
  populateChartGroupSelect($("dashboard-chart-group"), { type,
    metricColumn: nextMetric.metricColumn, selected: $("dashboard-chart-group").value });
  void updateDashboardView({ ...state.dashboardConfig, ...nextMetric });
});
document.addEventListener("click", (event) => {
  const prompt = event.target.closest?.("[data-dashboard-prompt]");
  if (prompt && !state.busy) { runAnalysis(prompt.dataset.dashboardPrompt || ""); return; }
  const indicator = event.target.closest?.(".official-kpi");
  if (indicator) { openIndicatorDialog(indicator.dataset.metricKey || "", state.dashboardConfig?.groupColumn || ""); return; }
  const chartAction = event.target.closest?.("[data-chart-explore-group]");
  if (chartAction) openIndicatorDialog(state.dashboardConfig?.metricKey || "", chartAction.dataset.chartExploreGroup || "");
});
$("indicator-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const config = selectedIndicatorConfig();
  $("indicator-dialog").close();
  void updateDashboardView(config);
});
let facetRequestId = 0;
$("indicator-filter-column").addEventListener("change", async () => {
  const select = $("indicator-filter-value-select");
  const column = $("indicator-filter-column").value;
  const requestId = ++facetRequestId;
  $("indicator-filter-value").value = "";
  select.replaceChildren(new Option(column ? "Chargement des valeurs…" : "Choisis une colonne d’abord", ""));
  select.disabled = !column;
  refreshIndicatorPreview();
  if (!column || !state.ref) return;
  try {
    const facets = await state.api.getFacets(state.ref, column);
    if (requestId !== facetRequestId) return;
    select.replaceChildren(new Option("Choisir une valeur…", ""));
    for (const item of facets.values || []) select.add(new Option(`${item.value} · ${item.count}`, String(item.value)));
    select.add(new Option(facets.truncated ? "Saisir une autre valeur…" : "Saisir une valeur…", "__manual__"));
  } catch (failure) {
    if (requestId !== facetRequestId) return;
    select.replaceChildren(new Option("Saisis une valeur ci-dessous", "__manual__"));
    error(failure.message || "Les valeurs de filtre sont indisponibles.");
  }
});
$("indicator-filter-value-select").addEventListener("change", () => {
  const select = $("indicator-filter-value-select");
  if (select.value !== "__manual__") $("indicator-filter-value").value = select.value;
  else $("indicator-filter-value").focus();
  refreshIndicatorPreview();
});
for (const id of ["indicator-metric", "indicator-group", "indicator-filter-value"]) {
  $(id).addEventListener("input", refreshIndicatorPreview);
  $(id).addEventListener("change", () => {
    if (id === "indicator-metric") {
      const selected = availableDashboardKpis().find((item) => item.id === $(id).value);
      text("indicator-title", selected?.label || "Indicateur");
    }
    refreshIndicatorPreview();
  });
}
$("chart-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const requested = $("chart-kind").value;
  const scatter = requested === "scatter";
  const group = scatter ? "" : $("chart-group").value;
  const xColumn = scatter ? $("chart-x-column").value : "";
  const measure = metricConfig($("chart-metric").value);
  const kind = requested === "adapté"
    ? (inferDashboardColumns(state.inspection).time.some((column) => column.name === group) ? "line" : "bar") : requested;
  const message = chartValidationMessage({ type: kind, metricColumn: measure.metricColumn, groupColumn: group, xColumn });
  if (message) { syncChartDialog(); return; }
  const actionConfig = chartDialogConfig();
  $("chart-dialog").close(); $("chart-goal").value = "";
  void updateDashboardView(actionConfig);
});for (const tab of document.querySelectorAll(".v3-tabs [data-tab]")) tab.addEventListener("click", () => {
  applyDashboardTab(tab.dataset.tab); saveDashboardTab(tab.dataset.tab);
});
$("dataset-explorer-search").addEventListener("input", () => { if (state.explorer) state.explorer.page = 0; renderDatasetExplorer(); });
$("dataset-explorer-page-size").addEventListener("change", () => { if (state.explorer) state.explorer.page = 0; renderDatasetExplorer(); });
$("dataset-explorer-prev").addEventListener("click", () => { if (state.explorer) { state.explorer.page--; renderDatasetExplorer(); } });
$("dataset-explorer-next").addEventListener("click", () => { if (state.explorer) { state.explorer.page++; renderDatasetExplorer(); } });
$("open-quality").addEventListener("click", () => openQualityWorkspace());
$("open-version-history").addEventListener("click", () => {
  const body = $("version-history-body"); body.replaceChildren();
  const rows = [...state.datasets].sort((a, b) => String(b.created_at || "").localeCompare(String(a.created_at || "")));
  for (const item of rows) {
    const tr = document.createElement("tr");
    const values = [item.name, item.version_kind === "prepared" ? "Préparée" : "Source",
      item.parent_version_id ? item.parent_version_id.slice(0, 8) : "—", item.created_at || "—"];
    for (const value of values) { const td = document.createElement("td"); td.textContent = String(value); tr.append(td); }
    const actionCell = document.createElement("td"); const open = document.createElement("button");
    open.type = "button"; open.className = "v3-button v3-secondary"; open.textContent = "Ouvrir";
    open.addEventListener("click", () => {
      $("version-history-dialog").close();
      $("dataset-select").value = `${item.ref.dataset_id}:${item.ref.version_id}`;
      $("dataset-select").dispatchEvent(new Event("change"));
    });
    actionCell.append(open); tr.append(actionCell); body.append(tr);
  }
  if (!rows.length) { const tr = document.createElement("tr"); const td = document.createElement("td"); td.colSpan = 5; td.textContent = "Aucune version disponible pour ce projet."; tr.append(td); body.append(tr); }
  $("version-history-dialog").showModal();
});
$("close-version-history").addEventListener("click", () => $("version-history-dialog").close());
$("prepare-trim").addEventListener("click", () => prepareSelectedDataset("trim_text"));
$("prepare-deduplicate").addEventListener("click", () => prepareSelectedDataset("remove_exact_duplicates"));
document.addEventListener("keydown", (event) => { if (event.key === "Escape") closeDrawer(); });
window.addEventListener("beforeunload", () => state.runtime?.close());
async function switchThread(threadId) {
  if (!state.api || !state.ref || !threadId) return;
  const ref = state.ref;
  const refKey = dashboardRefKey(ref);
  const contextEpoch = state.contextEpoch;
  const transitionId = ++threadTransitionId;
  const isCurrent = () => contextEpoch === state.contextEpoch
    && refKey === dashboardRefKey(state.ref) && transitionId === threadTransitionId;
  try {
    const data = await state.api.getThread(ref, threadId);
    if (!isCurrent()) return;
    state.threadId = threadId;
    saveActiveThreadId(ref, threadId);
    state.history = (data.messages || []).map((msg) => ({
      ...msg,
      charts: Array.isArray(msg.charts) ? msg.charts : [],
      kpis: Array.isArray(msg.kpis) ? msg.kpis : [],
      operations: Array.isArray(msg.operations) ? msg.operations : [],
    }));
    const ops = state.history.flatMap((m) => m.operations || []);
    const lastAnswer = [...state.history].reverse().find((m) => m.role === "assistant")?.content || "";
    state.response = lastAnswer ? {
      answer: lastAnswer,
      status: ops.some((o) => o.status === "failed") ? "needs_review" : "succeeded",
      operations: ops,
      warnings: [],
      models_used: [...new Set(state.history.map((m) => m.model).filter(Boolean))],
      model_usage: {},
    } : null;
    state.lastRef = state.response ? JSON.stringify(ref) : "";
    try { state.threads = await state.api.listThreads(ref); } catch { /* facultatif */ }
    if (!isCurrent()) return;
    syncThreads();
    emitState();
  } catch (failure) {
    if (isCurrent()) error(failure.message || "Impossible d’ouvrir cette conversation.");
  }
}

async function createNewThread() {
  if (!state.api || !state.ref) {
    error("Sélectionnez d’abord un dataset pour démarrer une conversation.");
    return;
  }
  const ref = state.ref;
  const refKey = dashboardRefKey(ref);
  const contextEpoch = state.contextEpoch;
  const transitionId = ++threadTransitionId;
  const isCurrent = () => contextEpoch === state.contextEpoch
    && refKey === dashboardRefKey(state.ref) && transitionId === threadTransitionId;
  try {
    const created = await state.api.createThread(ref, "Nouvelle conversation");
    if (!isCurrent()) return;
    state.threadId = created.thread_id;
    saveActiveThreadId(ref, state.threadId);
    state.history = [];
    state.pending = "";
    state.response = null;
    state.lastRef = "";
    try { state.threads = await state.api.listThreads(ref); } catch { state.threads = [created]; }
    if (!isCurrent()) return;
    syncThreads();
    emitDc("dc:thread-reset", { threadId: state.threadId });
    emitState();
    $("home-input")?.focus();
  } catch (failure) {
    if (isCurrent()) error(failure.message || "Impossible de créer une nouvelle conversation.");
  }
}

async function deleteActiveThread() {
  if (!state.api || !state.ref || !state.threadId) return;
  const active = (state.threads || []).find((t) => t.thread_id === state.threadId);
  if (!window.confirm(`Supprimer la conversation « ${active?.title || "active"} » ?`)) return;
  const ref = state.ref;
  const refKey = dashboardRefKey(ref);
  const threadId = state.threadId;
  const contextEpoch = state.contextEpoch;
  const transitionId = ++threadTransitionId;
  const isCurrent = () => contextEpoch === state.contextEpoch
    && refKey === dashboardRefKey(state.ref) && transitionId === threadTransitionId;
  try {
    await state.api.deleteThread(ref, threadId);
    if (!isCurrent()) return;
    const remaining = await state.api.listThreads(ref);
    if (!isCurrent()) return;
    state.threads = remaining;
    if (remaining.length) {
      await switchThread(remaining[0].thread_id);
    } else {
      state.threadId = null;
      saveActiveThreadId(ref, "");
      state.history = [];
      state.pending = "";
      state.response = null;
      state.lastRef = "";
      syncThreads();
      emitDc("dc:thread-reset", { threadId: null });
      emitState();
    }
  } catch (failure) {
    if (isCurrent()) error(failure.message || "Impossible de supprimer la conversation.");
  }
}

window.__dcWorkspace = {
  getState: () => state,
  runAnalysis: (question, file = null) => runAnalysis(question, file),
  runLocalPython: async (code, { parameters = {}, filters = [], timeoutMs = 60_000 } = {}) => {
    if (!state.ref) throw new Error("Aucun dataset actif.");
    await ensureDashboardRuntime();
    return state.runtime.execution.runLocalAnalysis({
      ref: state.ref, code, parameters, filters, timeoutMs,
    });
  },
  saveLocalExecution: async (operation) => {
    if (!state.api || !state.ref || !operation) return null;
    return state.api.saveLocalExecution(state.ref, operation);
  },
  patchBlock: async (payload) => {
    if (!state.api || !state.ref) throw new Error("Aucun dataset actif.");
    return state.api.patchBlock(state.ref, payload);
  },
  getNotebook: async () => {
    if (!state.api || !state.ref) return [];
    return state.api.getNotebook(state.ref);
  },
  saveNotebook: async (blocks) => {
    if (!state.api || !state.ref) throw new Error("Aucun dataset actif.");
    return state.api.saveNotebook(state.ref, blocks);
  },
  applyLocalOperation: (operation) => {
    if (!operation || typeof operation !== "object") return;
    const prevResp = state.response || { answer: "", operations: [], warnings: [] };
    const prevOps = Array.isArray(prevResp.operations) ? prevResp.operations : [];
    const idx = prevOps.findIndex((o) => o?.operation_id && o.operation_id === operation.operation_id);
    const nextOps = idx >= 0
      ? prevOps.map((o, i) => (i === idx ? operation : o))
      : [...prevOps, operation];
    state.response = { ...prevResp, operations: nextOps };
    emitState();
  },
  switchThread: (threadId) => switchThread(threadId),
  createNewThread: () => createNewThread(),
  deleteActiveThread: () => deleteActiveThread(),
  prepareDataset: (kind) => prepareSelectedDataset(kind),
  refreshProjects: async (selected = "") => { await refreshProjects(selected); emitState(); },
  refreshDatasets: async (preferred = "") => { await refreshDatasets(preferred); emitState(); },
  restoreSavedDashboard: () => restoreSavedDashboard(),
  loadDatasetExplorer: () => loadDatasetExplorer(),
  renderDatasetExplorer: () => renderDatasetExplorer(),
  openQualityWorkspace: () => openQualityWorkspace(),
  pickFile: () => pickFile(),
  setFile: (file) => setFile(file),
  resetSourceView: () => resetSourceView(),
  showView: (view) => showView(view),
  error: (message) => error(message),
  workspaceStatus: (message) => workspaceStatus(message),
  renderMarkdown: (el, src) => renderMarkdown(el, src),
  usableChartsFrom: (ops) => usableChartsFrom(ops),
  inferDashboardColumns: (insp) => inferDashboardColumns(insp),
  formatNumber: (v) => formatReadingNumber(v),
  parseCsvText: (src) => parseCsvText(src),
  renderChart: (el, spec) => renderChart(el, spec),
  syncThreads: () => syncThreads(),
  emitState: () => emitState(),
};
try {
  localStorage.removeItem("dc-access-token");
  sessionStorage.removeItem("dc-access-token");
} catch { /* stockage facultatif */ }
if ($("lang-toggle")) {
  $("lang-toggle").addEventListener("click", () => {
    uiLang = uiLang === "fr" ? "en" : "fr";
    try { localStorage.setItem("dc-lang", uiLang); } catch {}
    applyUiLanguage();
    syncThreads();
  });
}
if ($("auth-tab-toggle")) {
  $("auth-tab-toggle").addEventListener("click", () => {
    setAuthFormMode(authMode === "login" ? "register" : "login");
  });
}
if ($("auth-theme-toggle")) {
  $("auth-theme-toggle").addEventListener("click", () => {
    const next = (document.documentElement.dataset.theme || root.dataset.theme) === "dark" ? "light" : "dark";
    setTheme(next);
    document.documentElement.dataset.theme = next;
    syncAuthThemeLabel();
  });
}
if ($("auth-form")) $("auth-form").addEventListener("submit", submitAuthForm);
syncAuthThemeLabel();
applyUiLanguage();
void checkExistingSession();
