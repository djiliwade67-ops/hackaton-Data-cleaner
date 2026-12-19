import { $, node, icon, set } from "./dom.js";
import { drawMetrics, drawCharts } from "./charts.js";

function messageRow(message) {
  const user = message.role === "user";
  const row = node("div", "v5-message-row " + (user ? "user" : "bot"));
  const avatar = node("span", "v5-message-avatar" + (user ? " user" : ""));
  avatar.append(icon(user ? "message-circle" : "chart-no-axes-combined"));
  const content = node("div", "v5-message-content");
  content.append(node("div", "v5-message-label", (user ? "Vous" : "DataCoach") + (message.source ? " · " + message.source : "")));
  const body = node("div", "v5-message-body");
  for (const paragraph of message.content.split(/\n\s*\n/)) {
    body.append(node("p", "live-message", paragraph));
  }
  if (message.metrics?.length) {
    const kpis=node("div","live-chat-kpis");drawMetrics(kpis,message.metrics,true);body.append(kpis);
  }
  if (message.charts?.length) {
    const graphs=node("div","live-chat-charts");drawCharts(graphs,message.charts);body.append(graphs);
  }
  if (message.mode) body.append(node("small", "live-source",
    message.mode === "ia" ? "Analyse assistée par IA" : "Analyse locale · sans modèle génératif"));
  content.append(body);
  row.append(avatar, content);
  return row;
}

function suggestions(target, questions, onQuestion) {
  target.replaceChildren();
  for (const item of questions) {
    const button = node("button", "v3-button", item.question);
    button.type = "button";
    button.prepend(icon("arrow-up-right"));
    button.title = item.context;
    button.onclick = () => onQuestion(item.question);
    target.append(button);
  }
}

export function renderConversation(state, onQuestion) {
  const hasReport = !!state.report;
  $("welcome").hidden = state.history.length > 0 || hasReport;
  $("full-thread").hidden = !state.history.length;
  $("chat-context").hidden = !hasReport;
  $("history-active").hidden = !state.history.length;
  $("no-history").hidden = state.history.length > 0;
  set("history-name", hasReport ? state.report.filename : "Conversation en cours");
  for (const id of ["full-thread", "drawer-thread"]) {
    const target = $(id);
    target.replaceChildren(...state.history.map(messageRow));
    if (state.busy && state.view !== "processing") target.append(node("p", "live-placeholder", "DataCoach prépare sa réponse…"));
    target.scrollTop = target.scrollHeight;
  }
  const questions = hasReport ? state.report.questions : [];
  $("full-suggestions").hidden = !questions.length;
  suggestions($("full-prompts"), questions, onQuestion);
  suggestions($("drawer-prompts"), questions, onQuestion);
  if (hasReport) {
    const r = state.report;
    set("chat-title", "Analyse · " + r.sector_label);
    set("chat-subtitle", r.filename + " · " + r.period);
    set("drawer-file", r.filename);
    set("drawer-sector", r.sector_label + " · " + (r.scenario === "without" ? "Sans doublons suspects" : "Données observées"));
  }
  set("drawer-mode", state.mode === "ia" ? "Mode IA configuré" : "Mode local");
  $("attachment").hidden = !state.attachment;
  if (state.attachment) {
    set("attachment-name", state.attachment.name);
    set("attachment-info", state.attachment.file
      ? Math.ceil(state.attachment.file.size / 1024) + " Ko · Prêt à analyser"
      : "Jeu de démonstration · Prêt à analyser");
  }
}
