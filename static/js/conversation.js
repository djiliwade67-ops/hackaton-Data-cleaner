import { $, node, icon, set } from "./dom.js";
import { drawMetrics, drawCharts } from "./charts.js";
import { t } from "./i18n.js";

function messageRow(message, lang, animate) {
  const user = message.role === "user";
  const row = node("div", "gpt-row " + (user ? "user" : "assistant") + (animate ? " gpt-in" : ""));
  const bubble = node("div", user ? "gpt-user-bubble" : "gpt-assistant");
  for (const paragraph of message.content.split(/\n\s*\n/)) {
    bubble.append(node("p", "live-message", paragraph));
  }
  if (message.metrics?.length) {
    const kpis = node("div", "live-chat-kpis");
    drawMetrics(kpis, message.metrics, true);
    bubble.append(kpis);
  }
  if (message.charts?.length) {
    const graphs = node("div", "live-chat-charts");
    drawCharts(graphs, message.charts);
    bubble.append(graphs);
  }
  if (message.mode) bubble.append(node("small", "live-source",
    message.mode === "ia" ? t(lang, "sourceIA") : t(lang, "sourceLocal")));
  row.append(bubble);
  if (!user) {
    const actions = node("div", "gpt-actions");
    const copy = node("button", "gpt-action");
    copy.type = "button";
    copy.title = t(lang, "copy");
    copy.setAttribute("aria-label", t(lang, "copy"));
    copy.append(icon("copy"));
    copy.onclick = async () => {
      try {
        await navigator.clipboard.writeText(message.content);
        copy.title = t(lang, "copied");
      } catch { /* presse-papiers indisponible */ }
    };
    actions.append(copy);
    row.append(actions);
  }
  return row;
}

function suggestions(target, questions, onQuestion) {
  target.replaceChildren();
  for (const item of questions) {
    const button = node("button", "v3-button gpt-suggest", item.question);
    button.type = "button";
    button.prepend(icon("arrow-up-right"));
    button.title = item.context;
    button.onclick = () => onQuestion(item.question);
    target.append(button);
  }
}

export function renderConversation(state, onQuestion) {
  const lang = state.lang || "fr";
  const hasReport = !!state.report;
  $("welcome").hidden = state.history.length > 0 || hasReport;
  $("full-thread").hidden = !state.history.length;
  $("chat-context").hidden = !hasReport;
  $("history-active").hidden = !state.history.length;
  $("no-history").hidden = state.history.length > 0;
  set("history-name", hasReport ? state.report.filename : t(lang, "convCurrent"));
  const thread = $("full-thread");
  const rows = state.history.map((message, index) => messageRow(message, lang, index === state.history.length - 1));
  thread.replaceChildren(...rows);
  if (state.busy && state.view !== "processing") {
    thread.append(node("p", "gpt-thinking", t(lang, "thinking")));
    thread.hidden = false;
  }
  thread.scrollTop = thread.scrollHeight;
  const questions = hasReport ? state.report.questions : [];
  $("full-suggestions").hidden = !questions.length;
  suggestions($("full-prompts"), questions, onQuestion);
  if (hasReport) {
    const r = state.report;
    set("chat-title", t(lang, "analysisPrefix") + r.sector_label);
    set("chat-subtitle", r.filename + " · " + r.period);
  }
  $("attachment").hidden = !state.attachment;
  if (state.attachment) {
    set("attachment-name", state.attachment.name);
    set("attachment-info", state.attachment.file
      ? t(lang, "sheet") + " · " + Math.ceil(state.attachment.file.size / 1024) + " Ko"
      : t(lang, "demoSet"));
  }
}
