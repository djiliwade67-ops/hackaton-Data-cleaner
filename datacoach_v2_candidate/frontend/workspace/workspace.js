import { WorkspaceApiClient } from "./api_client.js";
import { createWorkspaceRuntime } from "./workspace_runtime.js?v=20261224-3";
import { renderChart } from "../visualization/chart_renderer.js";

const $ = (id) => document.getElementById(id);
const state = { api: null, token: "", projects: [], datasets: [], ref: null,
  file: null, runtime: null, inspection: null, response: null, history: [], busy: false,
  standaloneQuality: false, sheetName: "", headerRow: 1 };
const root = $("dc-v3");

function text(id, value) { $(id).textContent = value == null ? "" : String(value); }
function error(message = "") { const node = $("error"); node.textContent = message; node.hidden = !message; }
function setTheme(theme, persist = true) {
  root.dataset.theme = theme;
  $("theme-button").textContent = theme === "dark" ? "Mode clair" : "Mode sombre";
  if (persist) try { localStorage.setItem("dc-theme", theme); } catch { /* facultatif */ }
}
try { setTheme(localStorage.getItem("dc-theme") || "light", false); } catch { setTheme("light", false); }

function showView(view) {
  root.dataset.view = view;
  $("chat-screen").hidden = view !== "chat";
  $("processing").hidden = view !== "processing";
  $("dashboard-screen").hidden = view !== "dashboard";
  if (view !== "dashboard") closeDrawer();
  window.scrollTo({ top: 0, behavior: "instant" });
}
function closeDrawer() { $("drawer").hidden = true; $("open-drawer").setAttribute("aria-expanded", "false"); }
function openDrawer() { $("drawer").hidden = false; $("open-drawer").setAttribute("aria-expanded", "true"); $("drawer-input").focus(); }
function getRef() { return state.ref; }

function appendInline(parent, value) {
  const pattern = /(\*\*[^*]+\*\*|__[^_]+__|`[^`]+`|\*[^*]+\*|_[^_]+_)/g;
  let offset = 0;
  for (const match of String(value).matchAll(pattern)) {
    const index = match.index;
    if (index > offset) parent.append(document.createTextNode(value.slice(offset, index)));
    const token = match[0];
    const node = token.startsWith("**") || token.startsWith("__")
      ? document.createElement("strong")
      : token.startsWith("`") ? document.createElement("code") : document.createElement("em");
    node.textContent = token.slice(token.startsWith("**") || token.startsWith("__") ? 2 : 1,
      token.startsWith("**") || token.startsWith("__") ? -2 : -1);
    parent.append(node); offset = index + token.length;
  }
  if (offset < value.length) parent.append(document.createTextNode(value.slice(offset)));
}
function renderMarkdown(container, source) {
  container.replaceChildren();
  const lines = String(source || "").replace(/\r/g, "").split("\n");
  let paragraph = [], list = null;
  const flushParagraph = () => {
    if (!paragraph.length) return;
    const p = document.createElement("p"); appendInline(p, paragraph.join(" "));
    container.append(p); paragraph = [];
  };
  const closeList = () => { list = null; };
  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index];
    if (!line.trim()) { flushParagraph(); closeList(); continue; }
    if (/^\s*```/.test(line)) {
      flushParagraph(); closeList(); const codeLines = [];
      index += 1;
      while (index < lines.length && !/^\s*```/.test(lines[index])) codeLines.push(lines[index++]);
      const pre = document.createElement("pre"), code = document.createElement("code");
      code.textContent = codeLines.join("\n"); pre.append(code); container.append(pre); continue;
    }
    const heading = line.match(/^\s*(#{1,6})\s+(.+?)\s*#*\s*$/);
    if (heading) {
      flushParagraph(); closeList(); const h = document.createElement(`h${Math.min(heading[1].length, 4)}`);
      appendInline(h, heading[2]); container.append(h); continue;
    }
    if (/^\s*(?:---+|\*\s*\*\s*\*|___+)\s*$/.test(line)) {
      flushParagraph(); closeList(); container.append(document.createElement("hr")); continue;
    }
    const item = line.match(/^\s*(?:([-*+])|(\d+)\.)\s+(.+)$/);
    if (item) {
      flushParagraph(); const kind = item[2] ? "ol" : "ul";
      if (!list || list.tagName.toLowerCase() !== kind) {
        closeList(); list = document.createElement(kind); container.append(list);
      }
      const li = document.createElement("li"); appendInline(li, item[3]); list.append(li); continue;
    }
    closeList(); paragraph.push(line.trim());
  }
  flushParagraph();
}

function addMessage(container, role, content) {
  const row = document.createElement("article"); row.className = `v5-message-row ${role === "user" ? "user" : "bot"}`;
  const bubble = document.createElement("div"); bubble.className = "v5-message-body";
  const label = document.createElement("strong"); label.className = "v5-message-label";
  label.textContent = role === "user" ? "Vous" : "DataCoach";
  const contentBox = document.createElement("div"); contentBox.className = "v5-message-content";
  bubble.append(label); renderMarkdown(bubble, content); contentBox.append(bubble); row.append(contentBox); container.append(row);
}
function syncThreads() {
  for (const container of [$("full-thread"), $("drawer-thread")]) {
    container.replaceChildren();
    for (const item of state.history) addMessage(container, item.role, item.content);
    if (state.pending) addMessage(container, "assistant", state.pending);
    container.scrollTop = container.scrollHeight;
  }
  $("full-thread").hidden = !state.history.length;
  $("welcome").hidden = state.history.length > 0;
}

function setProcessingStep(step) {
  const order = ["upload", "inspect", "runtime", "agent"];
  for (const item of $("processing-steps").querySelectorAll("li[data-step]")) {
    const index = order.indexOf(item.dataset.step), target = order.indexOf(step);
    item.classList.toggle("ok1", index < target);
    item.classList.toggle("run", index === target);
  }
}
function getDatasetName() {
  return state.file?.name || state.datasets.find((item) => item.ref.dataset_id === state.ref?.dataset_id
    && item.ref.version_id === state.ref?.version_id)?.name || "Dataset";
}
function getDatasetType(name) { return String(name || "CSV").split(".").pop().slice(0, 4).toUpperCase(); }
function updateSourcePicker() {
  const chosen = state.datasets.find((item) => item.ref.dataset_id === state.ref?.dataset_id && item.ref.version_id === state.ref?.version_id);
  $("dataset-select").value = chosen ? `${chosen.ref.dataset_id}:${chosen.ref.version_id}` : "";
}
function currentRefFromSelect() {
  return state.datasets.find(({ ref }) => `${ref.dataset_id}:${ref.version_id}` === $("dataset-select").value)?.ref || null;
}

async function refreshDatasets(preferred = "") {
  const projectId = $("project-select").value;
  const rows = projectId ? await state.api.listDatasets(projectId) : [];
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
  if (!select.value && state.datasets.length) select.value = `${state.datasets[0].ref.dataset_id}:${state.datasets[0].ref.version_id}`;
  state.ref = currentRefFromSelect();
}
async function refreshProjects(selected = "") {
  state.projects = await state.api.listProjects();
  const select = $("project-select"); select.replaceChildren(new Option("Sélectionner un projet", ""));
  for (const project of state.projects) select.add(new Option(project.name, project.project_id));
  if (selected && state.projects.some((project) => project.project_id === selected)) select.value = selected;
  else if (state.projects.length) select.value = state.projects[0].project_id;
  await refreshDatasets();
}
async function restoreSavedDashboard() {
  let saved;
  try { saved = JSON.parse(sessionStorage.getItem("dc-last-dashboard") || "null"); }
  catch { return false; }
  if (!saved?.ref || !saved?.response || !saved?.inspection
      || !state.projects.some((project) => project.project_id === saved.ref.project_id)) return false;
  $("project-select").value = saved.ref.project_id;
  await refreshDatasets(`${saved.ref.dataset_id}:${saved.ref.version_id}`);
  if (!state.ref || state.ref.version_id !== saved.ref.version_id) return false;
  state.ref = saved.ref;
  state.history = Array.isArray(saved.history) ? saved.history : [];
  state.response = saved.response; state.inspection = saved.inspection;
  renderDashboard(saved.response, saved.inspection); showView("dashboard");
  return true;
}
async function activateSession(token, { persist = true } = {}) {
  const api = new WorkspaceApiClient({ getAccessToken: () => state.token });
  state.token = token; state.api = api;
  try {
    await refreshProjects();
    if (persist) try { localStorage.setItem("dc-access-token", token); } catch { /* stockage facultatif */ }
    $("auth-card").hidden = true; $("starter-actions").hidden = false; $("file-memory").hidden = false;
    $("home-input").disabled = false; $("attach").disabled = false; $("home-send").disabled = false;
    $("login-button").hidden = true; $("logout-button").hidden = false; $("new-analysis").hidden = false;
    $("access-token").value = ""; error(""); await restoreSavedDashboard();
    return true;
  } catch (failure) {
    state.api = null; state.token = "";
    try { localStorage.removeItem("dc-access-token"); } catch { /* stockage indisponible */ }
    error(persist
      ? (failure.message || "Connexion impossible.")
      : "La session précédente a expiré. Colle une fois le jeton local affiché par le serveur.");
    return false;
  }
}

function addKpi(label, value, note = "") {
  const card = document.createElement("article"); card.className = "v4-score";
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
    const tr = document.createElement("tr");
    for (const value of [column.name, column.physical_type || column.type || "—",
      data.distinct_count ?? data.distinct ?? "—", data.missing ?? data.null_count ?? data.missing_count ?? "—"]) {
      const td = document.createElement("td"); td.textContent = String(value); tr.append(td);
    }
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
  const selected = state.datasets.find((item) => item.ref.dataset_id === state.ref?.dataset_id
    && item.ref.version_id === state.ref?.version_id);
  text("quality-version", selected
    ? `${selected.version_kind === "prepared" ? "Version préparée" : "Version source"} · ${selected.ref.version_id.slice(0, 8)}`
    : "Version active");
  const project = state.projects.find((item) => item.project_id === state.ref?.project_id);
  const readOnly = project?.role === "viewer";
  $("prepare-trim").disabled = readOnly || !state.ref;
  $("prepare-deduplicate").disabled = readOnly || !state.ref;
}

async function openQualityWorkspace() {
  if (!state.ref) { error("Sélectionne d’abord un dataset."); return; }
  try {
    state.inspection = await state.api.getProfile(state.ref);
    state.standaloneQuality = true;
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
    try { sessionStorage.removeItem("dc-last-dashboard"); } catch { /* cache facultatif */ }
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
    const changed = result.operations.reduce((sum, operation) => sum + operation.affected_cells
      + Math.max(0, operation.rows_before - operation.rows_after), 0);
    text("quality-feedback", `Nouvelle version créée (${state.ref.version_id.slice(0, 8)}). ${changed} changement(s) enregistré(s).`);
  } catch (failure) {
    text("quality-feedback", failure.message || "La préparation a échoué.");
  } finally { renderQuality(state.inspection); }
}
function renderEvidence(response) {
  const host = $("dashboard-evidence-content"); host.replaceChildren();
  for (const [index, operation] of (response.operations || []).entries()) {
    const section = document.createElement("section"); section.className = "evidence-item";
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
    if (operation.code) { const code = document.createElement("details"); const cs = document.createElement("summary"); cs.textContent = "Code exécuté"; const cp = document.createElement("pre"); cp.textContent = operation.code; code.append(cs, cp); section.append(code); }
    host.append(section);
  }
  $("dashboard-evidence").hidden = !(response.operations || []).length;
  $("dashboard-evidence").open = (response.operations || []).some((operation) => operation.status === "failed");
}
function renderDashboard(response, inspection) {
  state.standaloneQuality = false;
  $("print-report").hidden = false;
  for (const tab of document.querySelectorAll('.v3-tabs [data-tab]')) tab.hidden = false;
  state.response = response; state.inspection = inspection;
  const name = getDatasetName(); text("dash-file", name); text("drawer-file", name);
  text("dash-title", "Votre analyse"); text("dash-period", "Résultats vérifiés à partir du dataset sélectionné");
  text("quality-state", response.status === "succeeded" ? "Analyse terminée" : response.status === "needs_review" ? "Analyse à vérifier" : "Analyse échouée");
  text("dashboard-meta", `${(response.operations || []).length} calcul(s) · ${response.models_used?.join(", ") || "Agent"}`);
  const summary = $("dashboard-summary"); summary.replaceChildren();
  const h = document.createElement("h2"); h.textContent = "Votre question";
  const question = document.createElement("p"); question.textContent = state.history.findLast?.((item) => item.role === "user")?.content || "Analyse des données";
  const answer = document.createElement("div"); answer.className = "markdown-content";
  renderMarkdown(answer, response.answer || "Aucune synthèse disponible.");
  summary.append(h, question, answer);
  $("dashboard-kpis").replaceChildren();
  const operations = response.operations || [];
  addKpi("Calculs exécutés", String(operations.filter((op) => op.status === "succeeded").length), `${operations.length} au total`);
  addKpi("Colonnes inspectées", String(inspection?.schema?.length ?? 0), "profil synthétique");
  addKpi("État", response.status === "succeeded" ? "Vérifié" : response.status === "needs_review" ? "À revoir" : "Échec");
  $("dashboard-charts").replaceChildren();
  for (const operation of operations) for (const spec of operation.charts || []) {
    const card = document.createElement("figure"); card.className = "official-chart";
    try { renderChart(card, spec); $("dashboard-charts").append(card); } catch { /* graphique invalide omis */ }
  }
  renderQuality(inspection); renderEvidence(response);
  text("report-title", "Rapport d’analyse"); text("report-file", name);
  renderMarkdown($("report-summary"), response.answer || "Aucune synthèse disponible.");
  const reportEvidence = $("report-evidence"); reportEvidence.replaceChildren();
  for (const op of operations) {
    const p = document.createElement("p"); p.textContent = `${op.language || "Calcul"} · ${op.status || "inconnu"} · ${op.code_sha256 || "empreinte indisponible"}${op.error?.message ? ` · Erreur : ${op.error.message}` : ""}`; reportEvidence.append(p);
  }
  const warnings = [...(response.warnings || []), ...operations.flatMap((op) => op.warnings || [])];
  const list = $("report-warnings"); list.replaceChildren();
  for (const warning of warnings) { const li = document.createElement("li"); li.textContent = warning; list.append(li); }
  if (!warnings.length) { const li = document.createElement("li"); li.textContent = "Aucun avertissement signalé."; list.append(li); }
  const overviewTab = document.querySelector('.v3-tabs [data-tab="overview"]');
  for (const tab of document.querySelectorAll(".v3-tabs [data-tab]")) tab.removeAttribute("aria-current");
  overviewTab?.setAttribute("aria-current", "page");
  for (const panel of document.querySelectorAll("[data-panel]")) panel.hidden = panel.dataset.panel !== "overview";
  try {
    sessionStorage.setItem("dc-last-dashboard", JSON.stringify({
      ref: state.ref, response, inspection, history: state.history,
    }));
  } catch { /* le dashboard reste consultable même si le cache de session est plein */ }
}

async function ensureProject() {
  if ($("project-select").value) return $("project-select").value;
  const name = (state.file?.name || "Mon premier projet").replace(/\.(csv|tsv)$/i, "").slice(0, 120) || "Mon premier projet";
  const result = await state.api.createProject(name);
  await refreshProjects(result.project_id);
  return result.project_id;
}
async function runAnalysis(question, file = null) {
  if (state.busy) return;
  state.busy = true; error("");
  const isFollowup = Boolean(state.response && !file && state.lastRef === JSON.stringify(state.ref));
  const ask = question.trim() || "Présente les principales caractéristiques de ce dataset et propose une première analyse utile.";
  state.history.push({ role: "user", content: ask });
  state.pending = "Analyse de votre question…"; syncThreads();
  if (isFollowup) openDrawer();
  else { showView("processing"); text("processing-file", file?.name || getDatasetName()); setProcessingStep("upload"); }
  try {
    if (file) {
      if (file.size > 50 * 1024 * 1024) throw new Error("Le fichier dépasse la limite de 50 Mo.");
      const projectId = await ensureProject();
      const result = await state.api.uploadDataset(projectId, file,
        { sheetName: state.sheetName, headerRow: state.headerRow });
      await refreshDatasets(`${result.ref.dataset_id}:${result.ref.version_id}`);
      state.ref = result.ref; state.file = file;
    }
    if (!state.ref) throw new Error("Choisis un dataset ou joins un fichier CSV ou TSV avant d’envoyer ta question.");
    if (!isFollowup) { setProcessingStep("inspect"); state.inspection = await state.api.inspectDataset(state.ref); }
    if (!isFollowup) setProcessingStep("runtime");
    if (state.runtime && state.runtime.refKey !== JSON.stringify(state.ref)) state.runtime.close();
    if (!state.runtime || state.runtime.socket.readyState > 1) {
      state.runtime = await createWorkspaceRuntime({ api: state.api, ref: state.ref });
      state.runtime.refKey = JSON.stringify(state.ref);
    }
    await state.runtime.ready;
    if (!isFollowup) setProcessingStep("agent");
    const response = await state.api.ask(state.ref, ask);
    state.pending = ""; state.lastRef = JSON.stringify(state.ref);
    state.history.push({ role: "assistant", content: response.answer || "L’agent n’a pas fourni de réponse." });
    syncThreads(); renderDashboard(response, state.inspection);
    if (!isFollowup) showView("dashboard");
  } catch (failure) {
    state.pending = "";
    state.history.push({ role: "assistant", content: `L’analyse n’a pas abouti : ${failure.message || "erreur inconnue"}` });
    syncThreads(); error(failure.message || "Une erreur est survenue pendant l’analyse.");
    if (!isFollowup) showView("chat");
  } finally { state.busy = false; $("home-send").disabled = !state.api; $("drawer-send").disabled = false; }
}
function pickFile() { $("file-input").click(); }
async function setFile(file) {
  if (!file) return;
  if (!/\.(csv|tsv|xlsx|xls)$/i.test(file.name)
      && !["text/csv", "text/tab-separated-values", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "application/vnd.ms-excel"].includes(file.type)) {
    state.file = null; state.sheetName = ""; state.headerRow = 1;
    $("file-input").value = ""; $("attachment").hidden = true;
    $("sheet-picker").hidden = true; $("header-row-picker").hidden = true;
    error("Sélectionne un fichier CSV, TSV, XLSX ou XLS."); return;
  }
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
    $("attachment").hidden = false; error(""); $("home-input").focus();
  } catch (failure) {
    state.file = null; state.sheetName = ""; state.headerRow = 1;
    $("file-input").value = ""; $("attachment").hidden = true;
    $("sheet-picker").hidden = true; $("header-row-picker").hidden = true;
    error(failure.message || "Impossible de lire ce fichier.");
  }
}

$("theme-button").addEventListener("click", () => setTheme(root.dataset.theme === "dark" ? "light" : "dark"));
$("login-button").addEventListener("click", () => $("access-token").focus());
$("auth-form").addEventListener("submit", async (event) => {
  event.preventDefault(); const token = $("access-token").value.trim();
  const button = event.submitter; button.disabled = true; button.textContent = "Connexion…"; error("");
  try {
    if (await activateSession(token)) $("home-input").focus();
  }
  finally { button.disabled = false; button.textContent = "Ouvrir le workspace"; }
});
$("logout-button").addEventListener("click", () => {
  try { localStorage.removeItem("dc-access-token"); } catch { /* stockage indisponible */ }
  try { sessionStorage.removeItem("dc-access-token"); } catch { /* ancienne session facultative */ }
  try { sessionStorage.removeItem("dc-last-dashboard"); } catch { /* cache facultatif */ }
  state.runtime?.close(); state.runtime = null; state.api = null; state.token = ""; state.ref = null; state.history = []; state.file = null;
  $("auth-card").hidden = false; $("starter-actions").hidden = true; $("file-memory").hidden = true;
  $("home-input").disabled = true; $("attach").disabled = true; $("home-send").disabled = true;
  $("login-button").hidden = false; $("logout-button").hidden = true; $("new-analysis").hidden = true;
  $("attachment").hidden = true; syncThreads(); showView("chat");
});
$("new-analysis").addEventListener("click", () => { state.history = []; state.pending = ""; state.response = null; state.inspection = null; state.lastRef = ""; state.file = null; state.sheetName = ""; state.headerRow = 1; $("file-input").value = ""; $("header-row").value = "1"; $("header-row-picker").hidden = true; $("sheet-picker").hidden = true; try { sessionStorage.removeItem("dc-last-dashboard"); } catch { /* cache facultatif */ } $("attachment").hidden = true; $("home-input").value = ""; syncThreads(); showView("chat"); });
$("new-project").addEventListener("click", () => $("project-dialog").showModal());
$("cancel-project").addEventListener("click", () => $("project-dialog").close());
$("project-form").addEventListener("submit", async (event) => {
  event.preventDefault(); try { const result = await state.api.createProject($("project-name").value.trim()); $("project-name").value = ""; $("project-dialog").close(); await refreshProjects(result.project_id); } catch (failure) { error(failure.message); }
});
$("project-select").addEventListener("change", async () => { try { await refreshDatasets(); } catch (failure) { error(failure.message); } });
$("dataset-select").addEventListener("change", () => { state.ref = currentRefFromSelect(); state.file = null; $("attachment").hidden = true; });
$("toolbar-attach").addEventListener("click", pickFile); $("attach").addEventListener("click", pickFile); $("import-main").addEventListener("click", pickFile);
$("file-input").addEventListener("change", () => setFile($("file-input").files[0]));
$("sheet-name").addEventListener("change", () => { state.sheetName = $("sheet-name").value; });
$("header-row").addEventListener("change", () => { state.headerRow = Number($("header-row").value) || 1; });
$("remove-file").addEventListener("click", () => {
  state.file = null; state.sheetName = ""; state.headerRow = 1;
  $("file-input").value = ""; $("header-row").value = "1";
  $("attachment").hidden = true; $("sheet-picker").hidden = true;
  $("header-row-picker").hidden = true;
});
$("open-sources").addEventListener("click", () => { $("sample-picker").hidden = false; $("project-select").focus(); });
$("use-selected-dataset").addEventListener("click", () => { state.ref = currentRefFromSelect(); if (!state.ref) { error("Sélectionne un dataset dans la barre des sources."); return; } $("sample-picker").hidden = true; $("home-input").focus(); });
$("home-form").addEventListener("submit", (event) => { event.preventDefault(); const question = $("home-input").value; const file = state.file; $("home-input").value = ""; runAnalysis(question, file); });
$("drawer-form").addEventListener("submit", (event) => { event.preventDefault(); const question = $("drawer-input").value; $("drawer-input").value = ""; runAnalysis(question); });
$("open-drawer").addEventListener("click", () => $("drawer").hidden ? openDrawer() : closeDrawer()); $("close-drawer").addEventListener("click", closeDrawer);
$("back-chat").addEventListener("click", () => showView("chat")); $("print-report").addEventListener("click", () => window.print());
for (const tab of document.querySelectorAll(".v3-tabs [data-tab]")) tab.addEventListener("click", () => {
  for (const other of document.querySelectorAll(".v3-tabs [data-tab]")) other.removeAttribute("aria-current");
  tab.setAttribute("aria-current", "page");
  for (const panel of document.querySelectorAll("[data-panel]")) panel.hidden = panel.dataset.panel !== tab.dataset.tab;
});
$("open-quality").addEventListener("click", () => openQualityWorkspace());
$("prepare-trim").addEventListener("click", () => prepareSelectedDataset("trim_text"));
$("prepare-deduplicate").addEventListener("click", () => prepareSelectedDataset("remove_exact_duplicates"));
document.addEventListener("keydown", (event) => { if (event.key === "Escape") closeDrawer(); });
window.addEventListener("beforeunload", () => state.runtime?.close());
try {
  let savedToken = localStorage.getItem("dc-access-token");
  if (!savedToken) {
    savedToken = sessionStorage.getItem("dc-access-token");
    if (savedToken) localStorage.setItem("dc-access-token", savedToken);
  }
  if (savedToken) void activateSession(savedToken, { persist: false });
} catch { /* session indisponible : saisie manuelle */ }
