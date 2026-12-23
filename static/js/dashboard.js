import { qualitySummary, renderBrief } from "./brief.js";
import { $, node, set } from "./dom.js";
import { drawCharts } from "./charts.js";
import { renderQuality } from "./quality.js";
import { exploration } from "./explore.js";
import { syncSegments } from "./segments.js";
import { revealDashboard } from "./motion.js";

function facts(target, items, className = "live-fact") {
  target.replaceChildren();
  for (const item of items) {
    const card = node("div", className);
    card.append(node("small", "", item.priority), node("h3", "", item.title), node("p", "", item.detail));
    target.append(card);
  }
}

export function showTab(tab) {
  let changed = false;
  document.querySelectorAll("[data-panel]").forEach(panel => {
    if (panel.dataset.panel === tab && panel.hidden) changed = true;
    panel.hidden = panel.dataset.panel !== tab;
    panel.classList.toggle("on", panel.dataset.panel === tab);
  });
  document.querySelectorAll(".v3-tabs button").forEach(button => {
    button.setAttribute("aria-pressed", String(button.dataset.tab === tab));
    if (button.dataset.tab === tab) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  });
  // La barre d’onglets reste accessible pendant le défilement des longues vues.
  if (changed) window.scrollTo(0, 0);
  syncSegments();
  revealDashboard();
}

export function renderDashboard(state) {
  const r = state.report;
  set("dash-file", r.filename);
  set("dash-title", r.sector_label);
  set("dash-period", r.period + " · " + r.rows + " lignes incluses");
  set("dash-base", r.rows + " lignes prises en compte");
  set("hero-story", r.brief?.[0]?.fact || "");
  set("quality-count", r.quality.length);
  set("quality-state", r.quality.length ? "Points à vérifier · " + r.quality.length : "Aucune anomalie détectée");
  $("quality-state").parentElement?.classList.toggle("dc-clear", !r.quality.length);
  $("sector").replaceChildren();
  $("sector").append(new Option("Automatique · " + ((r.detected_sector === "generique" && r.adaptive_mode ? r.sector_label : r.sectors[r.detected_sector]) || r.sector_label), "auto"));
  for (const [key, label] of Object.entries(r.sectors)) $("sector").append(new Option(label, key));
  $("sector").value = state.sector;
  $("scenario-label").hidden = !r.suspects;
  $("scenario").value = state.scenario;
  $("scenario-segments").hidden = !r.suspects;
  document.querySelectorAll("[data-scenario]").forEach(button => {
    button.setAttribute("aria-pressed", String(button.dataset.scenario === state.scenario));
  });
  syncSegments();
  set("export-clean", state.scenario === "without" ? "Exporter le CSV sans doublons suspects" : "Exporter le CSV nettoyé");
  exploration(state);
  set("dashboard-summary", r.objective || "");
  const first = r.brief[0];
  facts($("actions"), [{title:first.question,detail:first.fact,priority:"Constat"},
    {title:"Prochaine étape",detail:first.action,priority:"Action"}]);
  qualitySummary(r);
  $("journal").replaceChildren();
  for (const entry of r.journal) {
    const row = node("div", "live-journal-row");
    row.append(node("strong", "", entry.colonne), node("span", "", entry.detail));
    $("journal").append(row);
  }

  renderQuality(r);

  set("report-file", r.filename);
  set("report-title", "Analyse · " + r.sector_label);
  set("report-period", r.period);
  $("report-meta").replaceChildren();
  for (const [label, value] of [
    ["Source", r.filename], ["Lignes", r.rows + " / " + r.source_rows],
    ["Scénario", r.scenario === "without" ? "Sans doublons suspects" : "Données observées"],
    ["Objectif", r.objective || "Analyse exploratoire"]
  ]) {
    const item = node("div");
    item.append(node("span", "", label), node("strong", "", value));
    $("report-meta").append(item);
  }
  renderBrief(r);
  const evidence = $("report-evidence");
  evidence.replaceChildren();
  const labels = {contribution:"Contribution cumulative",comparaison_mensuelle:"Comparaison mensuelle",qualite_par_groupe:"Taux pondéré",marge:"Marge appariée",sensibilite:"Sensibilité aux doublons",montant_calcule:"Calcul du montant brut",comparaison_adaptative:"Comparaison des médianes",ratio_adaptatif:"Ratio pondéré conditionnel",contribution_adaptative:"Concentration conditionnelle",association_adaptative:"Association entre mesures"};
  for (const item of [...(r.decision_evidence || []), ...(r.evidence || [])]) {
    const card = node("article","live-fact");
    const details = item.result || item;
    const used = details.used ?? details.total?.used;
    const excluded = details.excluded;
    card.append(node("h3","",labels[item.id] || item.id),node("p","",item.method));
    if (used !== undefined) card.append(node("p","",used + " lignes utilisées" + (excluded !== undefined ? " · " + excluded + " exclues" : "")));
    if (details.note) card.append(node("p","",details.note));
    evidence.append(card);
  }
  drawCharts($("report-charts"), [...(r.decision_charts || []), ...r.charts]);
  facts($("other-actions"), [...r.actions,...r.decision_actions]);
  set("report-method", r.method);
  $("report-limits").replaceChildren(...r.limits.map(limit => node("li", "", limit)));
  revealDashboard();
}
