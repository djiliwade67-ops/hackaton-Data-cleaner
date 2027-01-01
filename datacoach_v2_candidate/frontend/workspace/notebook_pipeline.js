/* Carnet style Hex : topbar (Projet / Notebook / Agent / Run all), sidebar Sources (df & colonnes), cellules Code/SQL/Texte Markdown exécutable, résultats alignés & Rapport visuel avec graphiques */
import { notebookReportHasContent } from "./utils/notebook_report_state.js";
import { notebookSqlResultTable } from "./utils/notebook_outputs.js?v=20270103-notebook-fixes-v1";
import { notebookFileName, uniqueNotebookFileName } from "./utils/notebook_files.js?v=20270103-notebook-files-v1";

const $ = (id) => document.getElementById(id);
const ws = () => window.__dcWorkspace;

const state = {
  refKey: "",
  cells: [],
  dirtyCellIds: new Set(),
  activeCellId: null,
  deps: [],
  plan: null,
  claims: [],
  revisionsByCell: new Map(),
  openRevisions: new Set(),
  editingTextCells: new Set(),
  reportDraft: null,
  reportTab: "visual",
  runningCellId: null,
  runningAll: false,
  lastFocusedTextarea: null,
  lastFocusedCellType: "python",
  cellErrors: new Map(),
  fixingCellId: null,
  fixProposals: new Map(),
  interpretingCellId: null,
  interpretErrors: new Map(),
};

function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value == null || value === false) continue;
    if (key === "text") node.textContent = String(value);
    else if (key === "class") node.className = String(value);
    else if (key.startsWith("on") && typeof value === "function") node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? "" : String(value));
  }
  for (const child of Array.isArray(children) ? children : [children]) {
    if (child == null) continue;
    node.append(typeof child === "string" ? document.createTextNode(child) : child);
  }
  return node;
}

function escapeHtml(raw) {
  return String(raw || "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function formatInlineMd(text) {
  let out = escapeHtml(text);
  out = out.replace(/`([^`]+)`/g, "<code>$1</code>");
  out = out.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  out = out.replace(/\*([^*]+)\*/g, "<em>$1</em>");
  return out;
}

function renderMarkdownSafe(source) {
  const container = el("div", { class: "hex-md-rendered" });
  const lines = String(source || "").replace(/\r\n/g, "\n").split("\n");
  let i = 0;
  let html = "";
  let inCode = false;
  let codeBuf = [];
  let listTag = null;

  const closeList = () => {
    if (listTag) {
      html += `</${listTag}>`;
      listTag = null;
    }
  };

  while (i < lines.length) {
    const line = lines[i];
    if (line.trim().startsWith("```")) {
      closeList();
      if (!inCode) {
        inCode = true;
        codeBuf = [];
      } else {
        html += `<pre><code>${escapeHtml(codeBuf.join("\n"))}</code></pre>`;
        inCode = false;
      }
      i += 1;
      continue;
    }
    if (inCode) {
      codeBuf.push(line);
      i += 1;
      continue;
    }
    const trimmed = line.trim();
    if (!trimmed) {
      closeList();
      i += 1;
      continue;
    }
    if (trimmed.startsWith("### ")) {
      closeList();
      html += `<h3>${formatInlineMd(trimmed.slice(4))}</h3>`;
    } else if (trimmed.startsWith("## ")) {
      closeList();
      html += `<h2>${formatInlineMd(trimmed.slice(3))}</h2>`;
    } else if (trimmed.startsWith("# ")) {
      closeList();
      html += `<h1>${formatInlineMd(trimmed.slice(2))}</h1>`;
    } else if (trimmed.startsWith("> ")) {
      closeList();
      html += `<blockquote>${formatInlineMd(trimmed.slice(2))}</blockquote>`;
    } else if (trimmed.startsWith("|") && trimmed.endsWith("|") && i + 1 < lines.length && /^\|[\s:|-]+\|$/.test(lines[i + 1].trim())) {
      closeList();
      const splitRow = (rowLine) => rowLine.trim().slice(1, -1).split("|").map((cell) => formatInlineMd(cell.trim()));
      const headers = splitRow(trimmed);
      i += 2;
      const bodyRows = [];
      while (i < lines.length && lines[i].trim().startsWith("|") && lines[i].trim().endsWith("|")) {
        bodyRows.push(splitRow(lines[i]));
        i += 1;
      }
      html += `<div class="kr-md-table-wrap"><table class="kr-md-table"><thead><tr>${headers.map((h) => `<th>${h}</th>`).join("")}</tr></thead><tbody>`;
      for (const r of bodyRows) {
        html += `<tr>${r.map((c) => `<td>${c}</td>`).join("")}</tr>`;
      }
      html += "</tbody></table></div>";
      continue;
    } else if (/^[-*]\s+/.test(trimmed)) {
      if (listTag !== "ul") {
        closeList();
        listTag = "ul";
        html += "<ul>";
      }
      html += `<li>${formatInlineMd(trimmed.replace(/^[-*]\s+/, ""))}</li>`;
    } else if (/^\d+\.\s+/.test(trimmed)) {
      if (listTag !== "ol") {
        closeList();
        listTag = "ol";
        html += "<ol>";
      }
      html += `<li>${formatInlineMd(trimmed.replace(/^\d+\.\s+/, ""))}</li>`;
    } else {
      closeList();
      html += `<p>${formatInlineMd(trimmed)}</p>`;
    }
    i += 1;
  }
  closeList();
  if (inCode) {
    html += `<pre><code>${escapeHtml(codeBuf.join("\n"))}</code></pre>`;
  }
  container.innerHTML = html || '<p class="hex-muted">Texte vide.</p>';
  return container;
}

const PY_KEYWORDS = new Set([
  "and", "as", "assert", "async", "await", "break", "class", "continue", "def",
  "del", "elif", "else", "except", "False", "finally", "for", "from", "global",
  "if", "import", "in", "is", "lambda", "None", "nonlocal", "not", "or", "pass",
  "raise", "return", "True", "try", "while", "with", "yield",
]);
const PY_BUILTINS = new Set([
  "print", "len", "range", "sum", "min", "max", "round", "abs", "int", "float",
  "str", "bool", "list", "dict", "set", "tuple", "sorted", "enumerate", "zip",
  "df", "pd", "np", "plt", "sns", "stats", "result", "charts", "kpis", "params",
]);
const SQL_KEYWORDS = new Set([
  "SELECT", "FROM", "WHERE", "GROUP", "BY", "ORDER", "LIMIT", "OFFSET", "JOIN",
  "LEFT", "RIGHT", "INNER", "OUTER", "FULL", "ON", "AS", "COUNT", "SUM", "AVG",
  "MIN", "MAX", "AND", "OR", "NOT", "IS", "NULL", "DESC", "ASC", "DISTINCT",
  "HAVING", "CASE", "WHEN", "THEN", "ELSE", "END", "IN", "LIKE", "BETWEEN",
  "UNION", "ALL", "WITH", "EXISTS", "CAST", "COALESCE",
]);

function highlightPython(code) {
  const re = /("""[\s\S]*?"""|'''[\s\S]*?'''|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|#[^\n]*|\b\d+(?:\.\d+)?\b|[A-Za-z_][A-Za-z0-9_]*)/g;
  let out = "";
  let last = 0;
  let m;
  while ((m = re.exec(code)) !== null) {
    if (m.index > last) out += escapeHtml(code.slice(last, m.index));
    const tok = m[0];
    const safe = escapeHtml(tok);
    if (tok.startsWith("#")) {
      out += `<span class="tok-cmt">${safe}</span>`;
    } else if (tok.startsWith('"') || tok.startsWith("'")) {
      out += `<span class="tok-str">${safe}</span>`;
    } else if (/^\d/.test(tok)) {
      out += `<span class="tok-num">${safe}</span>`;
    } else if (PY_KEYWORDS.has(tok)) {
      out += `<span class="tok-kw">${safe}</span>`;
    } else {
      const prevChar = m.index > 0 ? code[m.index - 1] : "";
      const nextChar = code[re.lastIndex] || "";
      if (nextChar === "(" || prevChar === ".") {
        out += `<span class="tok-fn">${safe}</span>`;
      } else if (PY_BUILTINS.has(tok)) {
        out += `<span class="tok-bi">${safe}</span>`;
      } else {
        out += safe;
      }
    }
    last = re.lastIndex;
  }
  if (last < code.length) out += escapeHtml(code.slice(last));
  return out + (code.endsWith("\n") ? " " : "");
}

function highlightSql(code) {
  const re = /(--[^\n]*|'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|\b\d+(?:\.\d+)?\b|[A-Za-z_][A-Za-z0-9_]*)/g;
  let out = "";
  let last = 0;
  let m;
  while ((m = re.exec(code)) !== null) {
    if (m.index > last) out += escapeHtml(code.slice(last, m.index));
    const tok = m[0];
    const safe = escapeHtml(tok);
    if (tok.startsWith("--")) {
      out += `<span class="tok-cmt">${safe}</span>`;
    } else if (tok.startsWith("'") || tok.startsWith('"')) {
      out += `<span class="tok-str">${safe}</span>`;
    } else if (/^\d/.test(tok)) {
      out += `<span class="tok-num">${safe}</span>`;
    } else if (SQL_KEYWORDS.has(tok.toUpperCase())) {
      out += `<span class="tok-kw">${safe}</span>`;
    } else {
      out += safe;
    }
    last = re.lastIndex;
  }
  if (last < code.length) out += escapeHtml(code.slice(last));
  return out + (code.endsWith("\n") ? " " : "");
}

function highlightMarkdown(code) {
  return String(code || "")
    .split("\n")
    .map((line) => {
      if (/^\s*#{1,6}\s/.test(line)) return `<span class="tok-md-h">${escapeHtml(line)}</span>`;
      if (/^\s*>\s/.test(line)) return `<span class="tok-cmt">${escapeHtml(line)}</span>`;
      let s = escapeHtml(line);
      s = s.replace(/`([^`]+)`/g, '<span class="tok-md-c">`$1`</span>');
      s = s.replace(/\*\*([^*]+)\*\*/g, '<span class="tok-md-b">**$1**</span>');
      return s;
    })
    .join("\n") + (code.endsWith("\n") ? " " : "");
}

function highlightCode(source, cellType) {
  const code = String(source || "");
  if (cellType === "python") return highlightPython(code);
  if (cellType === "sql") return highlightSql(code);
  return highlightMarkdown(code);
}

const PY_MEMBER_COMPLETIONS = {
  df: [
    "head(", "tail(", "shape", "columns", "index", "dtypes", "info()", "describe()",
    "isna()", "isnull()", "notna()", "dropna()", "fillna(", "drop_duplicates()",
    "groupby(", "agg(", "value_counts()", "sort_values(", "sort_index()", "reset_index()",
    "select_dtypes(", "corr()", "pivot_table(", "rename(", "assign(", "copy()",
    "iloc[", "loc[", "nlargest(", "nsmallest(", "nunique()", "mean()", "median()",
    "sum()", "min()", "max()", "count()", "std()", "var()", "quantile(", "empty",
  ],
  plt: [
    "subplots(", "subplot(", "figure(", "title(", "suptitle(", "xlabel(", "ylabel(",
    "xlim(", "ylim(", "xticks(", "yticks(", "legend()", "grid(", "tight_layout()",
    "axhline(", "axvline(", "text(", "annotate(", "show()", "close(",
  ],
  sns: [
    "barplot(", "countplot(", "boxplot(", "violinplot(", "stripplot(", "histplot(",
    "kdeplot(", "scatterplot(", "lineplot(", "heatmap(", "regplot(", "lmplot(",
    "set_theme(", "set_style(", "color_palette(", "despine(",
  ],
  pd: [
    "crosstab(", "pivot_table(", "concat(", "merge(", "to_numeric(", "to_datetime(",
    "date_range(", "cut(", "qcut(", "DataFrame(", "Series(", "isna(",
  ],
  np: [
    "mean(", "median(", "std(", "var(", "sum(", "min(", "max(", "sqrt(", "log(",
    "exp(", "abs(", "round(", "where(", "arange(", "array(", "corrcoef(",
    "percentile(", "isnan(", "isfinite(", "nan", "inf", "pi",
  ],
  stats: [
    "ttest_ind(", "ttest_rel(", "mannwhitneyu(", "chi2_contingency(", "pearsonr(",
    "spearmanr(", "kendalltau(", "normaltest(", "shapiro(", "f_oneway(", "kruskal(",
  ],
  ax: [
    "set_title(", "set_xlabel(", "set_ylabel(", "set_xlim(", "set_ylim(",
    "set_xticks(", "set_yticks(", "bar(", "barh(", "bar_label(", "plot(",
    "scatter(", "hist(", "boxplot(", "pie(", "fill_between(", "legend()",
    "grid(", "axhline(", "axvline(", "annotate(", "text(", "tick_params(",
    "invert_yaxis()",
  ],
};

const PY_TOP_COMPLETIONS = [
  ...Array.from(PY_BUILTINS),
  ...Array.from(PY_KEYWORDS),
  "print(", "len(", "range(", "round(", "sorted(", "enumerate(",
  "fig, ax = plt.subplots(figsize=(7, 4))",
];

function getAutocompleteItems(textarea, cellType) {
  const pos = textarea.selectionStart ?? 0;
  const before = textarea.value.slice(0, pos);
  const ctx = getContext();
  const cols = ctx ? extractDatasetInfo(ctx.state).columns : [];

  if (cellType === "sql") {
    const colMatch = before.match(/([A-Za-z_][A-Za-z0-9_]*)$/);
    const prefix = colMatch ? colMatch[1] : "";
    if (!prefix) return [];
    const low = prefix.toLowerCase();
    const sqlItems = [
      ...Array.from(SQL_KEYWORDS).map((k) => ({ label: k, insert: k, kind: "kw", kindLabel: "SQL" })),
      ...cols.map((c) => ({ label: c.name, insert: c.name, kind: "col", kindLabel: c.dtype })),
    ];
    return sqlItems.filter((it) => it.label.toLowerCase().startsWith(low) && it.label.toLowerCase() !== low).slice(0, 12);
  }

  // 1. Inside quotes -> suggest real dataset column names!
  const quoteMatch = before.match(/['"]([^'"\n]*)$/);
  if (quoteMatch && cols.length) {
    const q = quoteMatch[1].toLowerCase();
    const items = cols
      .filter((c) => c.name.toLowerCase().includes(q))
      .map((c) => ({ label: c.name, insert: c.name, replaceLen: quoteMatch[1].length, kind: "col", kindLabel: c.dtype }));
    if (items.length) return items.slice(0, 12);
  }

  // 2. After an object dot (e.g. df., plt., sns., pd., np., ax., stats.)
  const dotMatch = before.match(/([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z0-9_]*)$/);
  if (dotMatch) {
    const obj = dotMatch[1];
    const memberPrefix = dotMatch[2].toLowerCase();
    const candidates = PY_MEMBER_COMPLETIONS[obj] || PY_MEMBER_COMPLETIONS.df;
    return candidates
      .filter((m) => m.toLowerCase().startsWith(memberPrefix) && m.toLowerCase().replace(/[([]$/, "") !== memberPrefix)
      .map((m) => ({
        label: m,
        insert: m,
        replaceLen: dotMatch[2].length,
        kind: m.endsWith("(") ? "fn" : "attr",
        kindLabel: m.endsWith("(") ? "fn" : "prop",
      }))
      .slice(0, 12);
  }

  // 3. Top-level word
  const wordMatch = before.match(/([A-Za-z_][A-Za-z0-9_]*)$/);
  if (wordMatch) {
    const w = wordMatch[1].toLowerCase();
    const unique = Array.from(new Set(PY_TOP_COMPLETIONS));
    return unique
      .filter((t) => t.toLowerCase().startsWith(w) && t.toLowerCase() !== w)
      .map((t) => ({
        label: t,
        insert: t,
        replaceLen: wordMatch[1].length,
        kind: PY_KEYWORDS.has(t) ? "kw" : (t.includes("(") ? "fn" : "var"),
        kindLabel: PY_KEYWORDS.has(t) ? "kw" : (t.includes("(") ? "fn" : "var"),
      }))
      .slice(0, 12);
  }
  return [];
}

function acIconSvg(kind) {
  if (kind === "fn") {
    return '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"><path d="M8 1.8l5.2 3v6.4L8 14.2l-5.2-3V4.8L8 1.8z"/><path d="M8 8l5.2-3M8 8v6.2M8 8L2.8 5"/></svg>';
  }
  if (kind === "col") {
    return '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4"><rect x="2" y="2.5" width="12" height="11" rx="1.5"/><path d="M2 6h12M6 6v7.5"/></svg>';
  }
  if (kind === "kw") {
    return '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><path d="M2.5 4h11M2.5 8h7M2.5 12h9.5"/></svg>';
  }
  return '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4"><circle cx="8" cy="8" r="4.5"/></svg>';
}

function getCaretCoordsInWrap(textarea, wrap) {
  const pos = textarea.selectionStart ?? 0;
  const style = window.getComputedStyle(textarea);
  const mirror = document.createElement("div");
  mirror.style.position = "absolute";
  mirror.style.visibility = "hidden";
  mirror.style.pointerEvents = "none";
  mirror.style.whiteSpace = "pre";
  mirror.style.top = "0";
  mirror.style.left = "0";
  mirror.style.boxSizing = "border-box";
  mirror.style.fontFamily = style.fontFamily;
  mirror.style.fontSize = style.fontSize;
  mirror.style.fontWeight = style.fontWeight;
  mirror.style.lineHeight = style.lineHeight;
  mirror.style.letterSpacing = style.letterSpacing;
  mirror.style.tabSize = style.tabSize;
  mirror.style.padding = style.padding;
  mirror.style.border = style.border;
  mirror.textContent = textarea.value.slice(0, pos);
  const marker = document.createElement("span");
  marker.textContent = "\u200b";
  mirror.appendChild(marker);
  document.body.appendChild(mirror);
  const lineH = parseFloat(style.lineHeight) || 20;
  const markerLeft = marker.offsetLeft;
  const markerTop = marker.offsetTop;
  document.body.removeChild(mirror);

  const taRect = textarea.getBoundingClientRect();
  const wrapRect = wrap.getBoundingClientRect();
  const rawLeft = (taRect.left - wrapRect.left) + markerLeft - textarea.scrollLeft;
  const rawTop = (taRect.top - wrapRect.top) + markerTop - textarea.scrollTop + lineH + 2;
  const maxLeft = Math.max(8, wrap.clientWidth - 260);
  return {
    left: Math.max(8, Math.min(rawLeft, maxLeft)),
    top: Math.max(8, rawTop),
  };
}

function attachAutocomplete(textarea, wrap, cellType, onUpdate) {
  const popup = el("div", { class: "hex-ac-popup", hidden: true, role: "listbox" });
  wrap.append(popup);
  let items = [];
  let activeIdx = 0;

  const hide = () => {
    popup.hidden = true;
    items = [];
    activeIdx = 0;
  };

  const applyItem = (item) => {
    if (!item) return;
    const pos = textarea.selectionStart ?? textarea.value.length;
    const end = textarea.selectionEnd ?? pos;
    const replaceLen = item.replaceLen ?? 0;
    const start = Math.max(0, pos - replaceLen);
    textarea.value = textarea.value.slice(0, start) + item.insert + textarea.value.slice(end);
    const nextPos = start + item.insert.length;
    textarea.selectionStart = textarea.selectionEnd = nextPos;
    textarea.focus();
    hide();
    onUpdate?.();
  };

  const positionPopup = () => {
    const { left, top } = getCaretCoordsInWrap(textarea, wrap);
    popup.style.left = `${left}px`;
    popup.style.top = `${top}px`;
  };

  const render = () => {
    if (!items.length) {
      hide();
      return;
    }
    popup.replaceChildren();
    items.forEach((item, i) => {
      const iconWrap = el("span", { class: `hex-ac-icon is-${item.kind}` });
      iconWrap.innerHTML = acIconSvg(item.kind);
      const labelSpan = el("span", { class: "hex-ac-label" });
      const matchLen = item.replaceLen ?? 0;
      if (matchLen > 0 && item.label.length >= matchLen) {
        const idx = item.label.toLowerCase().indexOf(
          textarea.value.slice(Math.max(0, (textarea.selectionStart ?? 0) - matchLen), textarea.selectionStart ?? 0).toLowerCase(),
        );
        if (idx >= 0) {
          if (idx > 0) labelSpan.append(document.createTextNode(item.label.slice(0, idx)));
          labelSpan.append(el("span", { class: "hex-ac-match", text: item.label.slice(idx, idx + matchLen) }));
          labelSpan.append(document.createTextNode(item.label.slice(idx + matchLen)));
        } else {
          labelSpan.textContent = item.label;
        }
      } else {
        labelSpan.textContent = item.label;
      }
      const btn = el("button", {
        type: "button",
        class: `hex-ac-item${i === activeIdx ? " is-active" : ""}`,
        onmousedown: (ev) => {
          ev.preventDefault();
          applyItem(item);
        },
      }, [iconWrap, labelSpan]);
      popup.append(btn);
    });
    positionPopup();
    popup.hidden = false;
    const activeEl = popup.querySelector(".hex-ac-item.is-active");
    activeEl?.scrollIntoView({ block: "nearest" });
  };

  const refresh = ({ force = false } = {}) => {
    const pos = textarea.selectionStart ?? 0;
    const before = textarea.value.slice(0, pos);
    const triggerDot = /[A-Za-z_][A-Za-z0-9_]*\.[A-Za-z0-9_]*$/.test(before);
    const triggerQuote = /['"][^'"\n]*$/.test(before);
    const triggerWord = /[A-Za-z_][A-Za-z0-9_]*$/.test(before);
    if (!force && !triggerDot && !triggerQuote && !triggerWord) {
      hide();
      return;
    }
    items = getAutocompleteItems(textarea, cellType);
    if (activeIdx >= items.length) activeIdx = 0;
    render();
  };

  textarea.addEventListener("input", () => refresh());
  textarea.addEventListener("blur", () => setTimeout(hide, 120));
  textarea.addEventListener("keydown", (ev) => {
    if ((ev.ctrlKey || ev.metaKey) && ev.code === "Space") {
      ev.preventDefault();
      ev.stopPropagation();
      refresh({ force: true });
      return;
    }
    if (popup.hidden || !items.length) return;
    if (ev.key === "ArrowDown") {
      ev.preventDefault();
      ev.stopPropagation();
      activeIdx = (activeIdx + 1) % items.length;
      render();
    } else if (ev.key === "ArrowUp") {
      ev.preventDefault();
      ev.stopPropagation();
      activeIdx = (activeIdx - 1 + items.length) % items.length;
      render();
    } else if (ev.key === "Tab" || ev.key === "Enter") {
      ev.preventDefault();
      ev.stopPropagation();
      applyItem(items[activeIdx]);
    } else if (ev.key === "Escape") {
      ev.preventDefault();
      ev.stopPropagation();
      hide();
    }
  }, true);
}

function renderDataTable(tbl) {
  if (!tbl || !Array.isArray(tbl.columns) || !Array.isArray(tbl.rows)) return null;
  const wrap = el("div", { class: "hex-df-wrap" });
  const scroller = el("div", { class: "hex-df-scroll" });
  const table = el("table", { class: "hex-df-table" });
  const showIndex = tbl.show_index !== false;

  const thead = el("thead");
  const headRow = el("tr");
  if (showIndex) headRow.append(el("th", { class: "hex-df-idx-head", text: tbl.index_name || "" }));
  const numFlags = Array.isArray(tbl.numeric_cols) ? tbl.numeric_cols : [];
  tbl.columns.forEach((col, ci) => {
    headRow.append(el("th", {
      class: numFlags[ci] ? "is-num" : "",
      text: String(col),
      title: String(col),
    }));
  });
  thead.append(headRow);
  table.append(thead);

  const tbody = el("tbody");
  const idxVals = Array.isArray(tbl.index) ? tbl.index : [];
  tbl.rows.forEach((row, ri) => {
    const tr = el("tr");
    const idxLabel = ri < idxVals.length ? idxVals[ri] : ri;
    if (showIndex) tr.append(el("td", { class: "hex-df-idx", text: idxLabel == null ? "" : String(idxLabel) }));
    (Array.isArray(row) ? row : []).forEach((cellVal, ci) => {
      if (cellVal === null || cellVal === undefined || cellVal === "") {
        tr.append(el("td", { class: `hex-df-null${numFlags[ci] ? " is-num" : ""}`, text: "NaN" }));
      } else {
        const text = String(cellVal);
        const isLong = text.length > 48;
        tr.append(el("td", {
          class: `${numFlags[ci] ? "is-num" : ""}${isLong ? " is-clip" : ""}`.trim(),
          text,
          title: isLong ? text : undefined,
        }));
      }
    });
    tbody.append(tr);
  });
  table.append(tbody);
  scroller.append(table);
  wrap.append(scroller);

  const totalRows = Number.isFinite(tbl.total_rows) ? tbl.total_rows : tbl.rows.length;
  const totalCols = Number.isFinite(tbl.total_cols) ? tbl.total_cols : tbl.columns.length;
  const metaText = tbl.truncated
    ? (totalRows > tbl.rows.length
      ? `${tbl.rows.length} affichées sur au moins ${totalRows.toLocaleString("fr-FR")} lignes · ${totalCols} colonnes`
      : `${tbl.rows.length} lignes affichées · résultat tronqué · ${totalCols} colonnes`)
    : `${totalRows.toLocaleString("fr-FR")} ligne${totalRows > 1 ? "s" : ""} × ${totalCols} colonne${totalCols > 1 ? "s" : ""}`;
  wrap.append(el("div", { class: "hex-df-meta", text: metaText }));
  return wrap;
}

function getContext() {
  const s = ws()?.getState?.();
  if (!s?.api || !s?.ref?.project_id || !s?.ref?.dataset_id || !s?.ref?.version_id) return null;
  return {
    api: s.api,
    ref: s.ref,
    state: s,
    refKey: `${s.ref.project_id}:${s.ref.dataset_id}:${s.ref.version_id}`,
  };
}

function setStatus(msg, kind = "neutral") {
  const elStatus = $("st-pipe-status");
  if (!elStatus) return;
  elStatus.hidden = !msg;
  elStatus.textContent = msg;
  elStatus.className = `st-pipe-status is-${kind}`;
}

function labelForCell(cellId) {
  const cell = state.cells.find((c) => c.cell_id === cellId);
  if (!cell) return cellId.slice(0, 8);
  const typeFallback = cell.cell_type === "python" ? "Code" : cell.cell_type.toUpperCase();
  return cell.title || `${typeFallback} · ${cellId.slice(0, 6)}`;
}

function renderSvgInto(host, figureSvg, title = "Graphique") {
  host.replaceChildren();
  if (!figureSvg || !ws()?.renderChart) return false;
  try {
    ws().renderChart(host, {
      chart_type: "matplotlib",
      title,
      points: [],
      figure_svg: figureSvg,
    });
    return true;
  } catch {
    return false;
  }
}

function extractDatasetInfo(s) {
  const resp = s?.response || {};
  const project = (s?.projects || []).find((p) => p.project_id === s?.ref?.project_id);
  const projectName = project?.name || resp?.project?.name || s?.ref?.project_id?.slice(0, 12) || "—";
  const topDsText = (
    document.querySelector("#st-dataset-select option:checked")?.textContent ||
    document.querySelector("#dataset-select option:checked")?.textContent ||
    document.getElementById("st-nb-dataset-badge")?.textContent ||
    ""
  ).trim();
  const ds = s?.dataset || resp?.dataset || {};
  const datasetName = (
    (topDsText && !/aucun dataset/i.test(topDsText) ? topDsText.split("·")[0].trim() : "") ||
    ds?.name || ds?.filename || s?.file?.name || s?.ref?.dataset_id?.slice(0, 12) || "Dataset"
  );
  const versionId = s?.ref?.version_id ? String(s.ref.version_id).slice(0, 7) : "";
  const insp = s?.inspection || resp?.inspection || {};
  const rowCount = insp?.ref?.row_count ?? insp?.row_count ?? insp?.rows ?? ds?.row_count ?? null;
  const rawCols = Array.isArray(insp?.schema) && insp.schema.length
    ? insp.schema
    : (Array.isArray(insp?.columns) && insp.columns.length
      ? insp.columns
      : (Array.isArray(insp?.column_profiles) && insp.column_profiles.length
        ? insp.column_profiles
        : (Array.isArray(ds?.columns) ? ds.columns : [])));
  const columns = rawCols.map((c) => {
    if (typeof c === "string") return { name: c, dtype: "col" };
    const name = c?.name || c?.column || "";
    const dtype = String(c?.physical_type || c?.dtype || c?.inferred_type || c?.type || "col").toLowerCase();
    let shortType = "txt";
    if (dtype.includes("int") || dtype.includes("float") || dtype.includes("num")) shortType = "num";
    else if (dtype.includes("date") || dtype.includes("time")) shortType = "date";
    else if (dtype.includes("bool")) shortType = "bool";
    else if (dtype.includes("cat")) shortType = "cat";
    return { name, dtype: shortType };
  }).filter((c) => c.name);
  return { projectName, datasetName, versionId, rowCount, columns };
}

function insertIntoActiveCell(text) {
  const ta = state.lastFocusedTextarea;
  if (!ta || !document.body.contains(ta)) {
    setStatus(`Colonne « ${text} » — cliquez d’abord dans une cellule pour l’insérer.`, "neutral");
    return;
  }
  const start = ta.selectionStart ?? ta.value.length;
  const end = ta.selectionEnd ?? ta.value.length;
  const token = state.lastFocusedCellType === "sql"
    ? `"${String(text).replaceAll('"', '""')}"`
    : `'${String(text).replaceAll("'", "\\'")}'`;
  ta.value = ta.value.slice(0, start) + token + ta.value.slice(end);
  ta.focus();
  ta.selectionStart = ta.selectionEnd = start + token.length;
  ta.dispatchEvent(new Event("input", { bubbles: true }));
}

function renderHexHeaderAndSidebar() {
  const ctx = getContext();
  const projEl = $("hex-project-name");
  const dsPill = $("hex-dataset-pill");
  const srcFile = $("hex-source-file");
  const colsHost = $("hex-df-columns");
  const outlineHost = $("hex-cell-outline");
  const runAllBtn = $("st-pipe-run-all");

  if (runAllBtn) {
    runAllBtn.disabled = state.runningAll || !state.cells.some((c) => c.cell_type === "python" || c.cell_type === "sql");
    runAllBtn.textContent = state.runningAll ? "Exécution…" : "▶ Run all";
  }

  if (!ctx) {
    if (projEl) projEl.textContent = "—";
    if (dsPill) dsPill.textContent = "Aucun dataset";
    if (srcFile) srcFile.textContent = "Aucun fichier actif";
    if (colsHost) colsHost.replaceChildren(el("span", { class: "hex-muted", text: "Ouvrez un projet." }));
  } else {
    const info = extractDatasetInfo(ctx.state);
    if (projEl) projEl.textContent = info.projectName;
    if (dsPill) dsPill.textContent = info.versionId ? `${info.datasetName} · ${info.versionId}` : info.datasetName;
    if (srcFile) {
      srcFile.replaceChildren(
        el("strong", { text: info.datasetName }),
        el("span", {
          class: "hex-source-meta",
          text: `${info.rowCount != null ? info.rowCount.toLocaleString("fr-FR") + " lignes · " : ""}${info.columns.length} colonnes`,
        }),
      );
    }
    if (colsHost) {
      colsHost.replaceChildren();
      if (!info.columns.length) {
        colsHost.append(el("span", { class: "hex-muted", text: "Schéma non chargé." }));
      } else {
        for (const col of info.columns) {
          colsHost.append(el("button", {
            type: "button",
            class: "hex-col-pill",
            title: `Insérer '${col.name}' dans la cellule active`,
            onclick: () => insertIntoActiveCell(col.name),
          }, [
            el("span", { class: "hex-col-name", text: col.name }),
            el("span", { class: `hex-col-type is-${col.dtype}`, text: col.dtype }),
          ]));
        }
      }
    }
  }

  if (outlineHost) {
    outlineHost.replaceChildren();
    const staleSet = new Set(state.plan?.stale_cell_ids || []);
    if (!state.cells.length) {
      outlineHost.append(el("span", { class: "hex-muted", text: "Aucune cellule." }));
    } else {
      for (const cell of state.cells) {
        const isStale = staleSet.has(cell.cell_id);
        const isDirty = state.dirtyCellIds.has(cell.cell_id);
        outlineHost.append(el("button", {
          type: "button",
          class: `hex-outline-item${isStale ? " is-stale" : ""}${state.activeCellId === cell.cell_id ? " is-active" : ""}`,
          onclick: () => {
            state.activeCellId = cell.cell_id;
            renderHexHeaderAndSidebar();
            const node = document.querySelector(`[data-hex-cell-id="${cell.cell_id}"]`);
            node?.scrollIntoView({ behavior: "smooth", block: "center" });
            node?.querySelector(".hex-cell-editor, .hex-cell-title")?.focus({ preventScroll: true });
          },
        }, [
          el("span", { class: `hex-file-type is-${cell.cell_type}`, text: cell.cell_type === "python" ? "PY" : cell.cell_type === "sql" ? "SQL" : cell.cell_type === "text" ? "MD" : "OUT" }),
          el("span", { class: "hex-outline-title", text: notebookFileName(cell) }),
          isDirty ? el("span", { class: "hex-file-dirty", title: "Modifications non enregistrées", text: "●" }) : null,
          isStale ? el("span", { class: "hex-outline-dot", title: "Obsolète" }) : null,
        ]));
      }
    }
  }
  const saveAllBtn = $("st-pipe-save-all");
  if (saveAllBtn) {
    saveAllBtn.disabled = state.dirtyCellIds.size === 0;
    saveAllBtn.textContent = state.dirtyCellIds.size ? `Enregistrer tout · ${state.dirtyCellIds.size}` : "Tout est enregistré";
  }
}

function markCellDirty(cellId) {
  state.dirtyCellIds.add(cellId);
  const card = document.querySelector(`[data-hex-cell-id="${cellId}"]`);
  const saveButton = card?.querySelector(".hex-cell-save-btn");
  if (saveButton) saveButton.disabled = false;
  renderHexHeaderAndSidebar();
}

async function saveCell(cell, card, { refresh = true } = {}) {
  const ctx = getContext();
  if (!ctx || !cell || !card) return false;
  const titleInput = card.querySelector(".hex-cell-title");
  const sourceInput = card.querySelector(".hex-cell-editor");
  try {
    await ctx.api.updateCell(ctx.ref, cell.cell_id, {
      title: titleInput?.value.trim() || notebookFileName(cell),
      source: sourceInput?.value ?? cell.source ?? "",
      summary: "Enregistré depuis le Carnet",
    });
    state.dirtyCellIds.delete(cell.cell_id);
    if (state.openRevisions.has(cell.cell_id)) {
      state.revisionsByCell.set(cell.cell_id, await ctx.api.listCellRevisions(ctx.ref, cell.cell_id));
    }
    if (refresh) await refreshPipeline();
    else renderHexHeaderAndSidebar();
    return true;
  } catch (err) {
    setStatus(err?.message || "Erreur lors de l’enregistrement du fichier.", "error");
    return false;
  }
}

async function saveAllFiles() {
  const pending = [...state.dirtyCellIds];
  if (!pending.length) return setStatus("Tous les fichiers sont déjà enregistrés.", "neutral");
  let saved = 0;
  for (const cellId of pending) {
    const cell = state.cells.find((item) => item.cell_id === cellId);
    const card = document.querySelector(`[data-hex-cell-id="${cellId}"]`);
    if (await saveCell(cell, card, { refresh: false })) saved += 1;
  }
  await refreshPipeline();
  setStatus(saved === pending.length
    ? `${saved} fichier(s) enregistré(s).`
    : `${saved} fichier(s) enregistré(s) sur ${pending.length}. Vérifiez les erreurs restantes.`,
  saved === pending.length ? "ok" : "error");
}

async function refreshPipeline() {
  const ctx = getContext();
  const root = $("st-nb-pipeline");
  if (!root) return;
  if (!ctx) {
    state.cells = []; state.deps = []; state.plan = null; state.claims = [];
    renderPipeline();
    setStatus("Sélectionnez un projet et un dataset pour utiliser le Carnet.", "neutral");
    return;
  }
  if (ctx.refKey !== state.refKey) {
    state.refKey = ctx.refKey;
    state.dirtyCellIds.clear();
    state.activeCellId = null;
    state.openRevisions.clear();
    state.revisionsByCell.clear();
    state.editingTextCells.clear();
    state.reportDraft = null;
  }
  try {
    const safeFetch = async (label, fn) => {
      try {
        return { ok: true, data: await fn() };
      } catch (e) {
        return { ok: false, label, error: e?.message || "Erreur inconnue" };
      }
    };
    const [rCells, rDeps, rPlan, rClaims] = await Promise.all([
      safeFetch("cells", () => ctx.api.listCells(ctx.ref)),
      safeFetch("dependencies", () => ctx.api.listCellDependencies(ctx.ref)),
      safeFetch("reproducibility-plan", () => ctx.api.getReproducibilityPlan(ctx.ref)),
      safeFetch("claims", () => ctx.api.listClaims(ctx.ref)),
    ]);
    state.cells = rCells.ok && Array.isArray(rCells.data) ? rCells.data : [];
    if (!state.cells.some((cell) => cell.cell_id === state.activeCellId)) state.activeCellId = state.cells[0]?.cell_id || null;
    state.deps = rDeps.ok && Array.isArray(rDeps.data) ? rDeps.data : [];
    state.plan = rPlan.ok ? (rPlan.data || null) : null;
    state.claims = rClaims.ok && Array.isArray(rClaims.data) ? rClaims.data : [];
    const failed = [rCells, rDeps, rPlan, rClaims].filter((r) => !r.ok);
    if (failed.length) {
      const isAuthError = failed.some((f) => /authentification|401/i.test(f.error));
      setStatus(
        isAuthError
          ? "Session expirée ou non connectée : cliquez sur « Déconnexion » puis reconnectez-vous pour charger le Carnet."
          : failed.map((f) => `${f.label}: ${f.error}`).join(" · ") +
            " — Vérifiez que le serveur FastAPI a bien été redémarré.",
        "error",
      );
    } else if (!state.runningAll) {
      setStatus("");
    }
    renderPipeline();
  } catch (err) {
    setStatus(err?.message || "Impossible de charger le Carnet.", "error");
    renderPipeline();
  }
}

async function importActiveChartsIntoCells() {
  const btn = $("st-pipe-import-charts");
  const origHtml = btn ? btn.innerHTML : "";
  const ctx = getContext();
  if (!ctx) {
    setStatus("Chargez d’abord un dataset.", "error");
    return;
  }
  const ops = Array.isArray(ctx.state?.response?.operations) ? ctx.state.response.operations : [];
  const usable = ws()?.usableChartsFrom?.(ops) || [];
  const mplCharts = usable.filter((row) => row?.spec?.chart_type === "matplotlib" && row?.spec?.figure_svg);
  const chosen = (mplCharts.length ? mplCharts : usable).slice(0, 12);
  if (!chosen.length) {
    setStatus("Aucun graphique trouvé dans le Workspace actif. Ouvrez d’abord le Workspace pour générer les graphiques.", "error");
    $("st-pipe-status")?.scrollIntoView?.({ behavior: "smooth", block: "nearest" });
    return;
  }
  const existingTitles = new Set(state.cells.map((c) => (c.title || "").trim().toLowerCase()));
  let added = 0;
  let failed = 0;
  let lastErr = "";
  if (btn) {
    btn.disabled = true;
    btn.textContent = "Importation…";
  }
  setStatus("Importation des graphiques et de leur code individuel…", "neutral");
  for (const row of chosen) {
    const spec = row.spec || {};
    const title = String(spec.title || "Graphique").trim();
    if (existingTitles.has(title.toLowerCase())) continue;
    const op = row.operation || {};
    const chartCode = spec.code || op.code || "";
    try {
      await ctx.api.createCell(ctx.ref, {
        cell_type: "python",
        title,
        source: chartCode,
        source_operation_id: op.operation_id || null,
        metadata: {
          figure_svg: spec.figure_svg || "",
          chart_type: spec.chart_type || "matplotlib",
        },
        summary: "Importé depuis le Workspace",
      });
      existingTitles.add(title.toLowerCase());
      added += 1;
    } catch (err) {
      failed += 1;
      lastErr = err?.message || String(err);
    }
  }
  if (btn) {
    btn.disabled = false;
    btn.textContent = added ? `✓ ${added} importé(s)` : (failed ? "Erreur import" : "Déjà à jour");
    setTimeout(() => { if (btn) btn.innerHTML = origHtml; }, 2400);
  }
  if (failed > 0 && added === 0) {
    setStatus(`Échec de l’importation (${failed}) : ${lastErr || "erreur inconnue"}.`, "error");
  } else if (added > 0) {
    setStatus(`${added} graphique(s) importé(s) avec leur code individuel${failed ? ` (${failed} ignoré(s))` : ""}.`, "ok");
  } else {
    setStatus(`Tous les graphiques actifs (${chosen.length}) sont déjà dans le Carnet.`, "neutral");
  }
  $("st-pipe-status")?.scrollIntoView?.({ behavior: "smooth", block: "nearest" });
  await refreshPipeline();
}

async function runSingleCell(cell, sourceCode, titleVal, { silent = false } = {}) {
  const ctx = getContext();
  const run = cell.cell_type === "sql" ? ws()?.runLocalSql : ws()?.runLocalPython;
  if (!ctx || typeof run !== "function") return false;
  state.runningCellId = cell.cell_id;
  renderCellsSection();
  try {
    const result = await run(sourceCode, { timeoutMs: 60_000 });
    if (!result || result.status !== "succeeded") {
      const errMsg = result?.error?.message || "Erreur d’exécution du code.";
      state.cellErrors.set(cell.cell_id, { message: errMsg, code: sourceCode });
      state.fixProposals.delete(cell.cell_id);
      if (!silent) setStatus(errMsg, "error");
      return false;
    }
    state.cellErrors.delete(cell.cell_id);
    state.fixProposals.delete(cell.cell_id);
    const usable = ws()?.usableChartsFrom?.([result]) || [];
    const firstSvg = usable.find((r) => r?.spec?.figure_svg)?.spec?.figure_svg || "";
    const stdout = typeof result?.results?.output === "string" ? result.results.output : "";
    let tables = Array.isArray(result?.results?.tables) ? result.results.tables : [];
    const sqlTable = cell.cell_type === "sql" ? notebookSqlResultTable(result?.results) : null;
    if (sqlTable) tables = [sqlTable];
    await ctx.api.updateCell(ctx.ref, cell.cell_id, {
      title: titleVal,
      source: sourceCode,
      metadata: {
        ...(cell.metadata || {}),
        figure_svg: firstSvg,
        output: stdout,
        tables,
      },
      summary: cell.cell_type === "sql" ? "Exécution locale SQL (DuckDB-WASM)" : "Exécution locale Pyodide",
    });
    state.dirtyCellIds.delete(cell.cell_id);
    if (!silent) {
      const msg = firstSvg
        ? `Graphique généré pour « ${titleVal || "cellule"} ».`
      : tables.length
          ? `Tableau affiché pour « ${titleVal || "cellule"} ».`
          : "Cellule exécutée avec succès.";
      setStatus(msg, "ok");
    }
    return true;
  } catch (err) {
    const errMsg = err?.message || "Impossible d’exécuter le code.";
    state.cellErrors.set(cell.cell_id, { message: errMsg, code: sourceCode });
    state.fixProposals.delete(cell.cell_id);
    if (!silent) setStatus(errMsg, "error");
    return false;
  } finally {
    state.runningCellId = null;
  }
}

async function fixCellWithAgent(cell, sourceCode) {
  const ctx = getContext();
  const errEntry = state.cellErrors.get(cell.cell_id);
  if (!ctx || !errEntry) return;
  if (!ctx.api?.patchBlock) {
    setStatus("API de correction indisponible.", "error");
    return;
  }
  state.fixingCellId = cell.cell_id;
  setStatus("L’agent analyse l’erreur et prépare une correction…", "neutral");
  renderCellsSection();
  try {
    const wsState = ws()?.getState?.() || {};
    const info = extractDatasetInfo(wsState);
    const insp = wsState?.inspection || wsState?.response?.inspection || {};
    const schemaCols = Array.isArray(insp?.schema) && insp.schema.length
      ? insp.schema.map((c) => ({ name: c.name, physical_type: c.physical_type }))
      : info.columns.map((c) => ({ name: c.name, physical_type: c.dtype }));
    const payload = {
      block_id: String(cell.cell_id || "cell"),
      block_kind: "block",
      instruction: "Corrige exactement l’erreur d’exécution Python ci-dessous tout en conservant l’intention de la cellule et en respectant strictement les règles du sandbox AST Pyodide.",
      current_code: sourceCode || errEntry.code || "# empty",
      previous_error: String(errEntry.message || "").slice(0, 1500),
      schema_context: {
        dataset: info.datasetName,
        row_count: info.rowCount,
        columns: schemaCols.slice(0, 40),
      },
    };
    const res = await ctx.api.patchBlock(ctx.ref, payload);
    const patchedCode = typeof res?.patched_code === "string" ? res.patched_code.trim() : "";
    if (!patchedCode) throw new Error("L’agent n’a renvoyé aucun code corrigé.");
    state.fixProposals.set(cell.cell_id, {
      patchedCode,
      summary: res?.summary || "Correction proposée par l’agent.",
    });
    setStatus("Correction proposée : vérifiez et appliquez-la.", "ok");
  } catch (err) {
    setStatus(err?.message || "Impossible de corriger la cellule avec l’agent.", "error");
  } finally {
    state.fixingCellId = null;
    renderCellsSection();
  }
}

/* ---------- Feature 3 : Interprétation dédiée d'une sortie -> Cellule Markdown ---------- */
function summarizeTablesForPrompt(tables) {
  if (!Array.isArray(tables) || !tables.length) return "";
  return tables.slice(0, 3).map((t, i) => {
    const cols = Array.isArray(t?.columns) ? t.columns.slice(0, 20) : [];
    const rows = Array.isArray(t?.rows) ? t.rows.slice(0, 20) : [];
    const head = cols.join(" | ");
    const body = rows.map((r) => (Array.isArray(r) ? r : cols.map((c) => r?.[c])).slice(0, 20).join(" | ")).join("\n");
    return `Tableau ${i + 1} (${t?.row_count ?? rows.length} lignes):\n${head}\n${body}`;
  }).join("\n\n");
}

function extractChartSummaryFromCell(cell) {
  const code = String(cell?.source || "");
  const svg = String(cell?.metadata?.figure_svg || "");
  if (!svg && !/(plt\.|sns\.|\.plot\()/i.test(code)) return null;

  const fnMatch = code.match(/(?:sns|plt)\.([a-z_]+)\s*\(/i) || code.match(/\.plot\.([a-z_]+)\s*\(/i);
  const titleMatch = code.match(/set_title\s*\(\s*['"]([^'"]+)['"]|title\s*=\s*['"]([^'"]+)['"]|plt\.title\s*\(\s*['"]([^'"]+)['"]/i);
  const xMatch = code.match(/(?:^|[,\s(])x\s*=\s*['"]([^'"]+)['"]|set_xlabel\s*\(\s*['"]([^'"]+)['"]|plt\.xlabel\s*\(\s*['"]([^'"]+)['"]/i);
  const yMatch = code.match(/(?:^|[,\s(])y\s*=\s*['"]([^'"]+)['"]|set_ylabel\s*\(\s*['"]([^'"]+)['"]|plt\.ylabel\s*\(\s*['"]([^'"]+)['"]/i);
  const hueMatch = code.match(/(?:^|[,\s(])hue\s*=\s*['"]([^'"]+)['"]/i);

  const filters = [];
  if (/dropna\s*\(/i.test(code)) filters.push("dropna()");
  if (/\.query\s*\(/i.test(code)) filters.push("query()");
  if (/\.head\s*\((\d+)\)/i.test(code)) filters.push(`head(${code.match(/\.head\s*\((\d+)\)/i)[1]})`);
  if (/\.nlargest\s*\(/i.test(code)) filters.push("nlargest()");

  const aggs = [];
  for (const name of ["groupby", "value_counts", "mean", "median", "sum", "count", "corr", "describe"]) {
    if (new RegExp(`\\.${name}\\s*\\(`, "i").test(code)) aggs.push(name);
  }

  let elementCount = null;
  const tickValues = [];
  const labels = [];
  if (svg) {
    const rects = (svg.match(/<rect\b/gi) || []).length;
    const circles = (svg.match(/<circle\b/gi) || []).length;
    const paths = (svg.match(/<path\b/gi) || []).length;
    elementCount = Math.max(rects, circles, paths);
    for (const m of svg.matchAll(/<text[^>]*>([^<]{1,48})<\/text>/gi)) {
      const txt = m[1].trim();
      if (!txt) continue;
      if (/^[-+]?\d[\d\s\u00a0]*(?:[.,]\d+)?%?$/.test(txt)) {
        const n = Number(txt.replace(/[\s\u00a0%]/g, "").replace(",", "."));
        if (Number.isFinite(n) && tickValues.length < 30) tickValues.push(n);
      } else if (labels.length < 20 && !labels.includes(txt)) {
        labels.push(txt);
      }
    }
  }

  return {
    chart_type: fnMatch ? fnMatch[1].toLowerCase() : (svg ? "svg" : ""),
    title: String(titleMatch?.[1] || titleMatch?.[2] || titleMatch?.[3] || cell?.title || "").slice(0, 120),
    x_label: String(xMatch?.[1] || xMatch?.[2] || xMatch?.[3] || "").slice(0, 80),
    y_label: String(yMatch?.[1] || yMatch?.[2] || yMatch?.[3] || "").slice(0, 80),
    hue: String(hueMatch?.[1] || "").slice(0, 80),
    filters_detected: filters,
    aggregations_detected: aggs,
    element_count: elementCount,
    tick_values: tickValues,
    labels_detected: labels,
  };
}

function compactTablesForPayload(tables) {
  if (!Array.isArray(tables) || !tables.length) return [];
  return tables.slice(0, 4).map((t) => {
    const cols = Array.isArray(t?.columns) ? t.columns.slice(0, 20) : [];
    const rows = Array.isArray(t?.rows) ? t.rows.slice(0, 20) : [];
    return {
      columns: cols,
      row_count: t?.row_count ?? rows.length,
      rows: rows.map((r) => {
        if (Array.isArray(r)) return r.slice(0, 20);
        if (r && typeof r === "object") {
          const out = {};
          for (const k of cols.slice(0, 20)) out[k] = r[k];
          return out;
        }
        return r;
      }),
    };
  });
}

async function interpretCellOutput(cell, cellIdx, existingInterpCellId = null) {
  const ctx = getContext();
  if (!ctx) {
    const msg = "Chargez d’abord un dataset.";
    state.interpretErrors.set(cell.cell_id, msg);
    setStatus(msg, "error");
    renderCellsSection();
    return;
  }
  if (!ctx.api?.interpretCell) {
    const msg = "API d’interprétation indisponible. Rechargez la page (Ctrl + F5).";
    state.interpretErrors.set(cell.cell_id, msg);
    setStatus(msg, "error");
    renderCellsSection();
    return;
  }
  const savedOut = String(cell.metadata?.output || "").trim();
  const savedTables = summarizeTablesForPrompt(cell.metadata?.tables);
  const compactTables = compactTablesForPayload(cell.metadata?.tables);
  const hasSvg = Boolean(cell.metadata?.figure_svg);
  const chartSummary = extractChartSummaryFromCell(cell);
  const warnings = [];
  if (/warning|deprecated|futurewarning|userwarning|nan/i.test(savedOut)) {
    savedOut.split("\n").filter((l) => /warning|deprecated/i.test(l)).slice(0, 6).forEach((l) => warnings.push(l.trim().slice(0, 240)));
  }
  const rawExecutedAt = cell.metadata?.executed_at || cell.updated_at || null;
  const executedAt = rawExecutedAt ? String(rawExecutedAt).slice(0, 64) : null;
  const outline = state.cells.slice(0, 30).map((c) => ({
    title: String(c.title || (c.cell_type === "python" ? "Code" : c.cell_type)).slice(0, 80),
    type: String(c.cell_type || "python").slice(0, 20),
  }));

  state.interpretErrors.delete(cell.cell_id);
  state.interpretingCellId = cell.cell_id;
  setStatus(
    `${existingInterpCellId ? "Régénération" : "Interprétation analytique"} de « ${cell.title || "cellule"} » (dataset + sorties + vérification)…`,
    "neutral",
  );
  renderCellsSection();
  try {
    const wsState = ws()?.getState?.() || {};
    const info = extractDatasetInfo(wsState);
    const safeRowCount = Number.isInteger(info.rowCount) && info.rowCount >= 0 ? info.rowCount : null;
    const res = await ctx.api.interpretCell(ctx.ref, cell.cell_id, {
      title: String(cell.title || "Code").slice(0, 200),
      code: String(cell.source || "").slice(0, 50000),
      output_text: savedOut.slice(0, 12000),
      tables_summary: savedTables.slice(0, 12000),
      tables: compactTables,
      has_chart: hasSvg,
      chart_summary: chartSummary,
      warnings: warnings.slice(0, 12),
      executed_at: executedAt,
      dataset_name: String(info.datasetName || "").slice(0, 240),
      row_count: safeRowCount,
      notebook_outline: outline,
    });
    const mdText = String(res?.markdown || "").trim();
    if (!mdText) throw new Error("L’agent n’a renvoyé aucune interprétation.");

    const grounding = res?.grounding || {};
    const meta = {
      rendered_md: true,
      auto_interpreted: true,
      evidence_level: res?.evidence_level || "outputs_only",
      evidence_badge: res?.evidence_badge || "Basé sur sorties",
      grounding_status: grounding.status || "verified",
      flagged_numbers: Array.isArray(grounding.flagged_numbers) ? grounding.flagged_numbers : [],
      verification_snippet: String(res?.verification_snippet || "").trim(),
      dataset_version_id: res?.dataset_version_id || ctx.ref.version_id,
      source_cell_id: cell.cell_id,
      source_cell_updated_at: cell.updated_at || null,
      executed_at: res?.executed_at || executedAt,
      generated_at: res?.generated_at || new Date().toISOString(),
      model: res?.model || "",
    };

    if (existingInterpCellId) {
      await ctx.api.updateCell(ctx.ref, existingInterpCellId, {
        title: String(res?.title || `Interprétation · ${cell.title || "Cellule"}`).slice(0, 120),
        source: mdText,
        metadata: meta,
        summary: "Interprétation IA régénérée et vérifiée",
      });
      setStatus("Interprétation régénérée et mise à jour.", "ok");
    } else {
      const basePos = (cell.position ?? cellIdx) + 1;
      const toShift = state.cells.slice(cellIdx + 1);
      for (const c of toShift) {
        const nextPos = (c.position ?? state.cells.indexOf(c)) + 1;
        await ctx.api.updateCell(ctx.ref, c.cell_id, { position: nextPos, summary: "Décalage pour interprétation" }).catch(() => {});
      }
      await ctx.api.createCell(ctx.ref, {
        cell_type: "text",
        title: String(res?.title || `Interprétation · ${cell.title || "Cellule"}`).slice(0, 120),
        source: mdText,
        position: basePos,
        parent_cell_id: cell.cell_id,
        metadata: meta,
        summary: "Interprétation IA senior vérifiée depuis dataset + sorties",
      });
      setStatus(
        grounding.flagged_numbers?.length
          ? `Interprétation ajoutée (${grounding.flagged_numbers.length} chiffre(s) à vérifier).`
          : "Interprétation vérifiée ajoutée juste en dessous et incluse dans le rapport.",
        "ok",
      );
    }
    await refreshPipeline();
  } catch (err) {
    const rawMsg = String(err?.message || "Impossible d’interpréter la sortie.");
    const msg = /404|not found/i.test(rawMsg)
      ? "Endpoint /interpret introuvable — redémarrez le serveur FastAPI pour activer l’interprétation."
      : rawMsg;
    state.interpretErrors.set(cell.cell_id, msg);
    setStatus(msg, "error");
    const statusEl = $("st-pipe-status");
    if (statusEl && typeof statusEl.scrollIntoView === "function") {
      statusEl.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  } finally {
    state.interpretingCellId = null;
    renderCellsSection();
  }
}

async function insertHypothesisCell(afterCell, afterIdx, snippet) {
  const ctx = getContext();
  if (!ctx || !snippet) return;
  try {
    const basePos = (afterCell.position ?? afterIdx) + 1;
    for (const c of state.cells.slice(afterIdx + 1)) {
      const nextPos = (c.position ?? state.cells.indexOf(c)) + 1;
      await ctx.api.updateCell(ctx.ref, c.cell_id, { position: nextPos, summary: "Décalage pour test d’hypothèse" }).catch(() => {});
    }
    await ctx.api.createCell(ctx.ref, {
      cell_type: "python",
      title: `Vérification · ${String(afterCell.title || "Hypothèse").replace(/^Interprétation\s*·\s*/i, "")}`.slice(0, 120),
      source: snippet,
      position: basePos,
      parent_cell_id: afterCell.metadata?.source_cell_id || afterCell.parent_cell_id || afterCell.cell_id,
      metadata: { hypothesis_check: true },
      summary: "Snippet de vérification généré depuis l’interprétation IA",
    });
    setStatus("Cellule de vérification insérée juste en dessous. Cliquez sur ▶ pour l’exécuter.", "ok");
    await refreshPipeline();
  } catch (err) {
    setStatus(err?.message || "Impossible d’insérer la cellule de vérification.", "error");
  }
}

async function runAllCells() {
  const ctx = getContext();
  if (!ctx) return setStatus("Chargez d’abord un dataset.", "error");
  const orderIds = state.plan?.execution_order || [];
  const codeCells = state.cells.filter((c) => c.cell_type === "python" || c.cell_type === "sql");
  if (!codeCells.length) return setStatus("Aucune cellule Code ou SQL à exécuter.", "neutral");
  const ordered = orderIds.length
    ? [
        ...orderIds.map((id) => codeCells.find((c) => c.cell_id === id)).filter(Boolean),
        ...codeCells.filter((c) => !orderIds.includes(c.cell_id)),
      ]
    : codeCells;

  state.runningAll = true;
  renderHexHeaderAndSidebar();
  let okCount = 0;
  let failCount = 0;
  for (let i = 0; i < ordered.length; i += 1) {
    const cell = ordered[i];
    setStatus(`Exécution ${i + 1}/${ordered.length} : ${cell.title || "Code"}…`, "neutral");
    const ok = await runSingleCell(cell, cell.source || "", cell.title || "", { silent: true });
    if (ok) okCount += 1;
    else failCount += 1;
  }
  state.runningAll = false;
  setStatus(
    failCount
      ? `Run all terminé : ${okCount} réussie(s), ${failCount} en erreur.`
      : `Run all terminé : ${okCount} cellule(s) exécutée(s).`,
    failCount ? "error" : "ok",
  );
  await refreshPipeline();
}

async function moveCell(cellIndex, delta) {
  const ctx = getContext();
  if (!ctx) return;
  const targetIndex = cellIndex + delta;
  if (targetIndex < 0 || targetIndex >= state.cells.length) return;
  const a = state.cells[cellIndex];
  const b = state.cells[targetIndex];
  const posA = a.position ?? cellIndex;
  const posB = b.position ?? targetIndex;
  try {
    await Promise.all([
      ctx.api.updateCell(ctx.ref, a.cell_id, { position: posB === posA ? targetIndex : posB, summary: "Réorganisation" }),
      ctx.api.updateCell(ctx.ref, b.cell_id, { position: posA === posB ? cellIndex : posA, summary: "Réorganisation" }),
    ]);
    await refreshPipeline();
  } catch (err) {
    setStatus(err?.message || "Impossible de déplacer la cellule.", "error");
  }
}

function updateSummaryCounts() {
  const depsBadge = $("st-pipe-deps-count");
  if (depsBadge) depsBadge.textContent = String(state.deps.length);
  const claimsBadge = $("st-pipe-claims-count");
  if (claimsBadge) claimsBadge.textContent = String(state.claims.length);
  const cellsBadge = $("st-pipe-cells-count");
  if (cellsBadge) cellsBadge.textContent = String(state.cells.length);
}

function renderCellsSection() {
  const host = $("st-pipe-cells");
  if (!host) return;
  host.replaceChildren();
  const staleSet = new Set(state.plan?.stale_cell_ids || []);
  if (!state.cells.length) {
    host.append(el("div", { class: "st-pipe-empty-box" }, [
      el("strong", { text: "Votre Carnet est prêt." }),
      el("span", { text: "Cliquez sur « Importer » en haut pour charger vos graphiques du Workspace avec leur code séparé, ou ajoutez une cellule ci-dessous." }),
    ]));
    return;
  }
  const typeLabels = { python: "Code", sql: "SQL", text: "Markdown", result: "Résultat" };
  state.cells.forEach((cell, idx) => {
    const isStale = staleSet.has(cell.cell_id);
    const isRunning = state.runningCellId === cell.cell_id;
    const isText = cell.cell_type === "text";
    const isTextRendered = isText && Boolean(cell.metadata?.rendered_md) && !state.editingTextCells.has(cell.cell_id);

    const titleInput = el("input", {
      type: "text",
      class: "hex-cell-title",
      value: cell.title || "",
      placeholder: "Titre de la cellule",
      onfocus: () => { state.activeCellId = cell.cell_id; },
      oninput: () => markCellDirty(cell.cell_id),
    });
    const sourceInput = el("textarea", {
      class: "hex-cell-editor",
      rows: isText ? "4" : "5",
      placeholder: cell.cell_type === "sql"
        ? "SELECT * FROM data LIMIT 20"
        : cell.cell_type === "python"
          ? ""
          : "# Titre\n\nÉcrivez votre analyse en **Markdown**…",
      onfocus: () => {
        state.lastFocusedTextarea = sourceInput;
        state.lastFocusedCellType = cell.cell_type;
        state.activeCellId = cell.cell_id;
      },
    });
    sourceInput.value = cell.source || "";

    const outputHost = el("div", { class: "hex-cell-output" });
    const savedSvg = cell.metadata?.figure_svg || "";
    const savedOut = cell.metadata?.output || "";
    const savedTables = Array.isArray(cell.metadata?.tables) ? cell.metadata.tables : [];
    let hasOutput = false;
    if (savedSvg) {
      const figWrap = el("div", { class: "st-pipe-output-chart" });
      if (renderSvgInto(figWrap, savedSvg, cell.title || "Graphique")) {
        outputHost.append(figWrap);
        hasOutput = true;
      }
    }
    for (const tbl of savedTables) {
      const tableEl = renderDataTable(tbl);
      if (tableEl) {
        outputHost.append(tableEl);
        hasOutput = true;
      }
    }
    if (savedOut) {
      outputHost.append(el("pre", { class: "st-pipe-output-text", text: savedOut }));
      hasOutput = true;
    }
    if (hasOutput && cell.cell_type === "python") {
      const isInterpreting = state.interpretingCellId === cell.cell_id;
      const interpretErr = state.interpretErrors.get(cell.cell_id) || "";
      const interpretBtn = el("button", {
        type: "button",
        class: "st-btn st-btn-secondary st-btn-sm",
        disabled: isInterpreting || isRunning || state.runningAll,
        text: isInterpreting ? "Interprétation…" : "Interpréter",
        title: "Générer une cellule Markdown factuelle juste en dessous à partir de cette sortie réelle",
        onclick: () => void interpretCellOutput(cell, idx),
      });
      const actionChildren = [interpretBtn];
      if (interpretErr) {
        actionChildren.push(el("span", {
          class: "hex-interpret-error",
          role: "alert",
          style: "color:#b91c1c;font-size:12px;line-height:1.35;margin-left:8px;max-width:460px;",
          text: interpretErr,
        }));
      }
      outputHost.append(el("div", { class: "hex-output-actions" }, actionChildren));
    }
    outputHost.hidden = !hasOutput;

    const upBtn = el("button", {
      type: "button",
      class: "st-btn st-btn-ghost st-btn-sm hex-move-btn",
      text: "↑",
      title: "Monter la cellule",
      disabled: idx === 0,
      onclick: () => void moveCell(idx, -1),
    });
    const downBtn = el("button", {
      type: "button",
      class: "st-btn st-btn-ghost st-btn-sm hex-move-btn",
      text: "↓",
      title: "Descendre la cellule",
      disabled: idx === state.cells.length - 1,
      onclick: () => void moveCell(idx, 1),
    });

    const runBtn = cell.cell_type === "python" || cell.cell_type === "sql"
      ? el("button", {
          type: "button",
          class: "st-btn st-btn-primary st-btn-sm",
          disabled: isRunning || state.runningAll,
        text: isRunning ? "Exécution…" : "▶ Exécuter",
          onclick: async () => {
            await runSingleCell(cell, sourceInput.value, titleInput.value.trim());
            await refreshPipeline();
          },
        })
      : isText
        ? el("button", {
            type: "button",
            class: isTextRendered ? "st-btn st-btn-secondary st-btn-sm" : "st-btn st-btn-primary st-btn-sm",
            text: isTextRendered ? "Modifier" : "▶ Exécuter",
            onclick: async () => {
              if (isTextRendered) {
                state.editingTextCells.add(cell.cell_id);
                renderCellsSection();
                return;
              }
              const ctx = getContext();
              if (!ctx) return;
              try {
                await ctx.api.updateCell(ctx.ref, cell.cell_id, {
                  title: titleInput.value.trim(),
                  source: sourceInput.value,
                  metadata: { ...(cell.metadata || {}), rendered_md: true },
                  summary: "Rendu Markdown",
                });
                state.dirtyCellIds.delete(cell.cell_id);
                state.editingTextCells.delete(cell.cell_id);
                setStatus(`Markdown rendu pour « ${titleInput.value.trim() || "Texte"} ».`, "ok");
                await refreshPipeline();
              } catch (err) {
                setStatus(err?.message || "Erreur lors du rendu Markdown.", "error");
              }
            },
          })
        : null;

    const saveBtn = el("button", {
      type: "button",
      class: "st-btn st-btn-secondary st-btn-sm hex-cell-save-btn",
      text: "Enregistrer",
      disabled: !state.dirtyCellIds.has(cell.cell_id),
      onclick: async () => {
        saveBtn.disabled = true;
        if (await saveCell(cell, document.querySelector(`[data-hex-cell-id="${cell.cell_id}"]`))) {
          setStatus(`Fichier « ${titleInput.value.trim() || notebookFileName(cell)} » enregistré.`, "ok");
        } else saveBtn.disabled = false;
      },
    });

    const revBtn = el("button", {
      type: "button",
      class: "st-btn st-btn-ghost st-btn-sm",
      text: state.openRevisions.has(cell.cell_id) ? "Masquer rév." : "Révisions",
      onclick: async () => {
        const ctx = getContext();
        if (!ctx) return;
        if (state.openRevisions.has(cell.cell_id)) {
          state.openRevisions.delete(cell.cell_id);
        } else {
          state.openRevisions.add(cell.cell_id);
          try {
            state.revisionsByCell.set(cell.cell_id, await ctx.api.listCellRevisions(ctx.ref, cell.cell_id));
          } catch (err) {
            setStatus(err?.message || "Impossible de lire les révisions.", "error");
          }
        }
        renderCellsSection();
      },
    });

    const delBtn = el("button", {
      type: "button",
      class: "st-btn st-btn-ghost st-btn-sm",
      text: "✕",
      title: "Supprimer la cellule",
      onclick: async () => {
        const ctx = getContext();
        if (!ctx) return;
        try {
          await ctx.api.deleteCell(ctx.ref, cell.cell_id);
          state.dirtyCellIds.delete(cell.cell_id);
          if (state.activeCellId === cell.cell_id) state.activeCellId = null;
          state.openRevisions.delete(cell.cell_id);
          state.editingTextCells.delete(cell.cell_id);
          state.cellErrors.delete(cell.cell_id);
          state.fixProposals.delete(cell.cell_id);
          setStatus("Cellule supprimée.", "ok");
          await refreshPipeline();
        } catch (err) {
          setStatus(err?.message || "Erreur lors de la suppression.", "error");
        }
      },
    });

    const cardChildren = [
      el("div", { class: "hex-cell-head" }, [
        el("div", { class: "hex-cell-head-left" }, [
          el("span", { class: `st-badge st-badge-${cell.cell_type === "python" ? "primary" : cell.cell_type === "sql" ? "cyan" : "neutral"}`, text: typeLabels[cell.cell_type] || cell.cell_type }),
          titleInput,
          isStale ? el("span", { class: "st-badge st-badge-solar", text: "Obsolète" }) : null,
        ]),
        el("div", { class: "hex-cell-head-right" }, [upBtn, downBtn, runBtn, isTextRendered ? null : saveBtn, revBtn, delBtn].filter(Boolean)),
      ]),
    ];

    if (isTextRendered) {
      if (cell.metadata?.auto_interpreted) {
        const meta = cell.metadata || {};
        const badges = [];
        if (meta.evidence_badge) {
          const evCls = meta.evidence_level === "full_dataset_and_outputs" ? "st-badge-cyan" : "st-badge-neutral";
          badges.push(el("span", { class: `st-badge ${evCls}`, text: meta.evidence_badge }));
        }
        const flagged = Array.isArray(meta.flagged_numbers) ? meta.flagged_numbers : [];
        if (meta.grounding_status === "verified" && !flagged.length) {
          badges.push(el("span", { class: "st-badge st-badge-primary", text: "Chiffres vérifiés" }));
        } else if (flagged.length) {
          badges.push(el("span", {
            class: "st-badge st-badge-solar",
            title: `Chiffres absents du payload : ${flagged.join(", ")}`,
            text: `${flagged.length} chiffre(s) à vérifier`,
          }));
        }
        const srcCellId = meta.source_cell_id || cell.parent_cell_id;
        const srcCell = srcCellId ? state.cells.find((c) => c.cell_id === srcCellId) : null;
        const activeVer = getContext()?.ref?.version_id || "";
        const isOutdated = Boolean(
          (meta.dataset_version_id && activeVer && meta.dataset_version_id !== activeVer) ||
          (srcCell && meta.source_cell_updated_at && srcCell.updated_at && srcCell.updated_at !== meta.source_cell_updated_at),
        );
        if (isOutdated) {
          badges.push(el("span", {
            class: "st-badge st-badge-danger",
            text: "Périmée",
            title: "La cellule source ou la version du dataset a changé depuis cette interprétation.",
          }));
        }

        const actions = [];
        if (srcCell) {
          const srcIdx = state.cells.indexOf(srcCell);
          actions.push(el("button", {
            type: "button",
            class: "st-btn st-btn-secondary st-btn-sm",
            disabled: state.interpretingCellId === srcCell.cell_id || state.runningAll,
            text: state.interpretingCellId === srcCell.cell_id ? "Régénération…" : "Régénérer",
            onclick: () => void interpretCellOutput(srcCell, srcIdx, cell.cell_id),
          }));
        }
        if (meta.verification_snippet) {
          actions.push(el("button", {
            type: "button",
            class: "st-btn st-btn-secondary st-btn-sm",
            text: "Tester l’hypothèse",
            title: "Insère un snippet Python de vérification juste en dessous",
            onclick: () => void insertHypothesisCell(cell, idx, meta.verification_snippet),
          }));
        }
        actions.push(el("button", {
          type: "button",
          class: "st-btn st-btn-ghost st-btn-sm",
          text: "Copier Markdown",
          onclick: async () => {
            try {
              await navigator.clipboard.writeText(cell.source || "");
              setStatus("Interprétation copiée en Markdown.", "ok");
            } catch {
              setStatus("Impossible d’accéder au presse-papiers.", "error");
            }
          },
        }));

        cardChildren.push(el("div", { class: "hex-interp-meta" }, [
          el("div", { class: "hex-interp-badges" }, badges),
          el("div", { class: "hex-interp-actions" }, actions),
        ]));
      }
      cardChildren.push(renderMarkdownSafe(cell.source || ""));
    } else {
      const hlCode = el("code");
      const hlPre = el("pre", { class: "hex-code-highlight", "aria-hidden": "true" }, [hlCode]);
      const syncHighlight = () => {
        hlCode.innerHTML = highlightCode(sourceInput.value, cell.cell_type);
        hlPre.scrollTop = sourceInput.scrollTop;
        hlPre.scrollLeft = sourceInput.scrollLeft;
      };
      const autoHeight = () => {
        const lines = Math.max(isText ? 3 : 2, sourceInput.value.split("\n").length);
        const minH = Math.min(460, Math.max(isText ? 84 : 64, lines * 20 + 28));
        sourceInput.style.minHeight = `${minH}px`;
      };
      sourceInput.classList.add("has-highlight");
      sourceInput.setAttribute("spellcheck", "false");
      sourceInput.setAttribute("autocomplete", "off");
      sourceInput.addEventListener("input", () => {
        markCellDirty(cell.cell_id);
        autoHeight();
        syncHighlight();
      });
      sourceInput.addEventListener("scroll", () => {
        hlPre.scrollTop = sourceInput.scrollTop;
        hlPre.scrollLeft = sourceInput.scrollLeft;
      });
      sourceInput.addEventListener("keydown", (ev) => {
        if (ev.key === "Tab" && cell.cell_type !== "text") {
          ev.preventDefault();
          const s = sourceInput.selectionStart;
          const e = sourceInput.selectionEnd;
          sourceInput.value = sourceInput.value.slice(0, s) + "    " + sourceInput.value.slice(e);
          sourceInput.selectionStart = sourceInput.selectionEnd = s + 4;
          syncHighlight();
        }
      });
      autoHeight();
      syncHighlight();
      const langLabel = cell.cell_type === "python" ? "Python" : cell.cell_type === "sql" ? "SQL" : "Markdown";
      const shell = el("div", { class: "hex-code-editor-shell" }, [
        hlPre,
        sourceInput,
        el("span", { class: "hex-code-lang", text: langLabel }),
      ]);
      const wrap = el("div", { class: "hex-cell-code-wrap" }, [shell]);
      if (cell.cell_type === "python" || cell.cell_type === "sql") {
        attachAutocomplete(sourceInput, wrap, cell.cell_type, () => {
          autoHeight();
          syncHighlight();
        });
      }
      cardChildren.push(wrap);
    }
    cardChildren.push(outputHost);

    const cellErr = cell.cell_type === "python" || cell.cell_type === "sql"
      ? state.cellErrors.get(cell.cell_id)
      : null;
    if (cellErr) {
      const isFixing = state.fixingCellId === cell.cell_id;
      const fixIcon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      fixIcon.setAttribute("width", "13");
      fixIcon.setAttribute("height", "13");
      fixIcon.setAttribute("viewBox", "0 0 24 24");
      fixIcon.setAttribute("fill", "none");
      fixIcon.setAttribute("stroke", "currentColor");
      fixIcon.setAttribute("stroke-width", "2");
      fixIcon.setAttribute("stroke-linecap", "round");
      fixIcon.setAttribute("stroke-linejoin", "round");
      fixIcon.setAttribute("aria-hidden", "true");
      fixIcon.style.verticalAlign = "-2px";
      fixIcon.style.marginRight = "5px";
      fixIcon.innerHTML = '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/>';
      const fixBtn = cell.cell_type === "python" ? el("button", {
        type: "button",
        class: "st-btn st-btn-primary st-btn-sm hex-fix-btn",
        disabled: isFixing || isRunning || state.runningAll,
        onclick: () => void fixCellWithAgent(cell, sourceInput.value),
      }, isFixing ? ["Correction…"] : [fixIcon, document.createTextNode("Corriger avec l’agent")]) : null;
      const dismissErrBtn = el("button", {
        type: "button",
        class: "st-btn st-btn-ghost st-btn-sm",
        text: "✕",
        title: "Masquer l’erreur",
        onclick: () => {
          state.cellErrors.delete(cell.cell_id);
          state.fixProposals.delete(cell.cell_id);
          renderCellsSection();
        },
      });
      cardChildren.push(
        el("div", { class: "hex-cell-error" }, [
          el("div", { class: "hex-cell-error-head" }, [
            el("span", { class: "hex-cell-error-title", text: cell.cell_type === "sql" ? "Erreur d’exécution SQL" : "Erreur d’exécution Python" }),
            el("div", { class: "hex-cell-error-actions" }, [fixBtn, dismissErrBtn].filter(Boolean)),
          ]),
          el("pre", { class: "hex-cell-error-msg", text: cellErr.message }),
        ]),
      );
    }

    const fixProp = cell.cell_type === "python" ? state.fixProposals.get(cell.cell_id) : null;
    if (fixProp) {
      const applyAndRunBtn = el("button", {
        type: "button",
        class: "st-btn st-btn-primary st-btn-sm",
        disabled: isRunning || state.runningAll,
        text: "Appliquer et exécuter",
        onclick: async () => {
          sourceInput.value = fixProp.patchedCode;
          state.fixProposals.delete(cell.cell_id);
          await runSingleCell(cell, fixProp.patchedCode, titleInput.value.trim());
          await refreshPipeline();
        },
      });
      const applyOnlyBtn = el("button", {
        type: "button",
        class: "st-btn st-btn-secondary st-btn-sm",
        text: "Appliquer seulement",
        onclick: async () => {
          const ctx = getContext();
          if (!ctx) return;
          try {
            sourceInput.value = fixProp.patchedCode;
            await ctx.api.updateCell(ctx.ref, cell.cell_id, {
              title: titleInput.value.trim(),
              source: fixProp.patchedCode,
              summary: "Correction proposée par l’agent",
            });
            state.fixProposals.delete(cell.cell_id);
            setStatus("Code corrigé enregistré.", "ok");
            await refreshPipeline();
          } catch (err) {
            setStatus(err?.message || "Impossible d’enregistrer la correction.", "error");
          }
        },
      });
      const ignoreBtn = el("button", {
        type: "button",
        class: "st-btn st-btn-ghost st-btn-sm",
        text: "Ignorer",
        onclick: () => {
          state.fixProposals.delete(cell.cell_id);
          renderCellsSection();
        },
      });
      cardChildren.push(
        el("div", { class: "hex-cell-fix-proposal" }, [
          el("div", { class: "hex-cell-fix-head" }, [
            el("span", { class: "hex-cell-fix-title", text: `Proposition de l’agent : ${fixProp.summary}` }),
          ]),
          el("pre", { class: "hex-cell-fix-code", text: fixProp.patchedCode }),
          el("div", { class: "hex-cell-fix-actions" }, [applyAndRunBtn, applyOnlyBtn, ignoreBtn]),
        ]),
      );
    }

    if (state.openRevisions.has(cell.cell_id)) {
      const revs = state.revisionsByCell.get(cell.cell_id) || [];
      const revList = el("ul", { class: "st-pipe-rev-list" });
      if (!revs.length) revList.append(el("li", { text: "Aucune révision." }));
      else {
        for (const r of revs) {
          revList.append(el("li", {}, [
            el("strong", { text: `r${r.revision_number}` }),
            document.createTextNode(` · ${r.summary || "Mise à jour"} · ${String(r.created_at || "").slice(0, 19).replace("T", " ")}`),
          ]));
        }
      }
      cardChildren.push(revList);
    }

    host.append(el("article", {
      class: `hex-cell${isStale ? " is-stale" : ""}${isRunning ? " is-running" : ""}`,
      "data-hex-cell-id": cell.cell_id,
    }, cardChildren));
  });
}

function renderDepsSection() {
  const upSel = $("st-pipe-dep-up");
  const downSel = $("st-pipe-dep-down");
  const listHost = $("st-pipe-deps-list");
  const orderHost = $("st-pipe-exec-order");
  if (!upSel || !downSel || !listHost || !orderHost) return;

  const populate = (sel) => {
    const prev = sel.value;
    sel.replaceChildren(el("option", { value: "", text: "Choisir une cellule…" }));
    for (const c of state.cells) sel.append(el("option", { value: c.cell_id, text: labelForCell(c.cell_id) }));
    if (state.cells.some((c) => c.cell_id === prev)) sel.value = prev;
  };
  populate(upSel);
  populate(downSel);

  listHost.replaceChildren();
  if (!state.deps.length) {
    listHost.append(el("p", { class: "st-pipe-empty", text: "Aucun lien entre cellules." }));
  } else {
    for (const dep of state.deps) {
      listHost.append(el("div", { class: "st-pipe-dep-row" }, [
        el("span", { text: `${labelForCell(dep.upstream_cell_id)}  →  ${labelForCell(dep.downstream_cell_id)} (${dep.link_kind})` }),
        el("button", {
          type: "button",
          class: "st-btn st-btn-ghost st-btn-sm",
          text: "✕",
          onclick: async () => {
            const ctx = getContext();
            if (!ctx) return;
            try {
              await ctx.api.removeCellDependency(ctx.ref, dep);
              await refreshPipeline();
            } catch (err) {
              setStatus(err?.message || "Erreur lors de la suppression du lien.", "error");
            }
          },
        }),
      ]));
    }
  }

  const order = state.plan?.execution_order || [];
  orderHost.replaceChildren();
  if (order.length) {
    orderHost.append(el("strong", { text: "Ordre d’exécution : " }));
    orderHost.append(document.createTextNode(order.map((id) => labelForCell(id)).join("  →  ")));
  } else {
    orderHost.textContent = "Ajoutez des cellules pour calculer l’ordre d’exécution.";
  }
}

function renderClaimsSection() {
  const cellSel = $("st-pipe-claim-cell");
  const host = $("st-pipe-claims-list");
  if (!cellSel || !host) return;
  const prev = cellSel.value;
  cellSel.replaceChildren(el("option", { value: "", text: "Sans cellule source (non vérifiée)" }));
  for (const c of state.cells) cellSel.append(el("option", { value: c.cell_id, text: labelForCell(c.cell_id) }));
  if (state.cells.some((c) => c.cell_id === prev)) cellSel.value = prev;

  host.replaceChildren();
  if (!state.claims.length) {
    host.append(el("p", { class: "st-pipe-empty", text: "Aucune conclusion enregistrée." }));
    return;
  }
  const badgeMap = {
    verified: { cls: "st-badge-lime", text: "Vérifiée" },
    needs_review: { cls: "st-badge-solar", text: "À vérifier" },
    unsupported: { cls: "st-badge-danger", text: "Sans preuve" },
  };
  for (const cl of state.claims) {
    const b = badgeMap[cl.status] || badgeMap.unsupported;
    host.append(el("div", { class: "st-pipe-claim-row" }, [
      el("div", { class: "st-pipe-claim-body" }, [
        el("span", { class: `st-badge ${b.cls}`, text: b.text }),
        el("span", { text: cl.statement }),
        cl.source_cell_id ? el("small", { class: "st-pipe-claim-src", text: `Source : ${labelForCell(cl.source_cell_id)}` }) : null,
      ]),
      el("button", {
        type: "button",
        class: "st-btn st-btn-ghost st-btn-sm",
        text: "✕",
        onclick: async () => {
          const ctx = getContext();
          if (!ctx) return;
          try {
            await ctx.api.deleteClaim(ctx.ref, cl.claim_id);
            await refreshPipeline();
          } catch (err) {
            setStatus(err?.message || "Erreur lors de la suppression.", "error");
          }
        },
      }),
    ]));
  }
}

function getOrderedCellsForReport() {
  const orderIds = state.plan?.execution_order || [];
  if (!orderIds.length) return [...state.cells];
  return [
    ...orderIds.map((id) => state.cells.find((c) => c.cell_id === id)).filter(Boolean),
    ...state.cells.filter((c) => !orderIds.includes(c.cell_id)),
  ];
}

function renderReportPreview() {
  const pre = $("st-pipe-report-pre");
  const visual = $("st-pipe-report-visual");
  const tabVisual = $("st-pipe-report-tab-visual");
  const tabMd = $("st-pipe-report-tab-md");
  if (!pre || !visual) return;

  updateReportAvailability();

  if (!state.reportDraft) {
    pre.hidden = true;
    visual.hidden = true;
    if (tabVisual) tabVisual.hidden = true;
    if (tabMd) tabMd.hidden = true;
    pre.textContent = "";
    visual.replaceChildren();
    return;
  }

  if (tabVisual) {
    tabVisual.hidden = false;
    tabVisual.className = `st-btn st-btn-sm ${state.reportTab === "visual" ? "st-btn-secondary" : "st-btn-ghost"}`;
  }
  if (tabMd) {
    tabMd.hidden = false;
    tabMd.className = `st-btn st-btn-sm ${state.reportTab === "md" ? "st-btn-secondary" : "st-btn-ghost"}`;
  }

  pre.textContent = state.reportDraft.markdown || "";
  pre.hidden = state.reportTab !== "md";
  visual.hidden = state.reportTab !== "visual";

  if (state.reportTab === "visual") {
    visual.replaceChildren();
    const ordered = getOrderedCellsForReport();
    if (!ordered.length && !state.claims.length) {
      visual.append(el("p", { class: "st-pipe-empty", text: "Aucune cellule à inclure dans le rapport." }));
      return;
    }

    const ctx = getContext();
    const info = ctx ? extractDatasetInfo(ctx.state) : { projectName: "Rapport", datasetName: "Dataset", versionId: "", rowCount: null, columns: [] };
    const staleSet = new Set(state.plan?.stale_cell_ids || []);
    const figureCount = ordered.filter((c) => Boolean(c.metadata?.figure_svg)).length;
    const tableCount = ordered.reduce((acc, c) => acc + (Array.isArray(c.metadata?.tables) ? c.metadata.tables.length : 0), 0);
    const verifiedClaimsCount = state.claims.filter((cl) => cl.status === "verified").length;

    const article = el("article", { class: "kr-report" });

    // En-tête éditorial (style notebook Kaggle)
    const todayLabel = new Date().toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" });
    article.append(el("header", { class: "kr-header" }, [
      el("div", { class: "kr-kicker", text: `Rapport d’analyse · ${info.datasetName}${info.versionId ? " · v" + info.versionId : ""}` }),
      el("h1", { class: "kr-title", text: info.projectName || "Rapport Data Cleaner AI" }),
      el("p", {
        class: "kr-subtitle",
        text: `Analyse générée le ${todayLabel}${info.rowCount != null ? ` sur ${info.rowCount.toLocaleString("fr-FR")} lignes et ${info.columns.length} colonnes` : ""}. Chaque figure et tableau est directement issu des cellules exécutées localement.`,
      }),
      el("div", { class: "kr-stats" }, [
        el("span", { class: "kr-stat", text: `${ordered.length} section${ordered.length > 1 ? "s" : ""}` }),
        el("span", { class: "kr-stat", text: `${figureCount} figure${figureCount > 1 ? "s" : ""}` }),
        el("span", { class: "kr-stat", text: `${tableCount} tableau${tableCount > 1 ? "x" : ""}` }),
        el("span", { class: "kr-stat", text: `${verifiedClaimsCount} conclusion${verifiedClaimsCount > 1 ? "s" : ""} vérifiée${verifiedClaimsCount > 1 ? "s" : ""}` }),
      ]),
    ]));

    // Sommaire cliquable
    const tocItems = ordered.map((cell, idx) => ({
      id: `kr-sec-${cell.cell_id}`,
      label: `${idx + 1}. ${cell.title || (cell.cell_type === "python" ? "Analyse" : cell.cell_type)}`,
    }));
    if (state.claims.length) {
      tocItems.push({ id: "kr-sec-claims", label: `${ordered.length + 1}. Conclusions vérifiables` });
    }
    if (tocItems.length >= 2) {
      article.append(el("nav", { class: "kr-toc", "aria-label": "Sommaire du rapport" }, [
        el("span", { class: "kr-toc-label", text: "Sommaire" }),
        el("ol", { class: "kr-toc-list" }, tocItems.map((item) =>
          el("li", {}, [
            el("a", {
              href: `#${item.id}`,
              text: item.label,
              onclick: (ev) => {
                ev.preventDefault();
                visual.querySelector(`#${item.id}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
              },
            }),
          ]),
        )),
      ]));
    }

    // Sections numérotées dans l'ordre du DAG
    let figIndex = 0;
    ordered.forEach((cell, idx) => {
      const isStale = staleSet.has(cell.cell_id);
      const secTitle = cell.title || (cell.cell_type === "python" ? "Analyse" : cell.cell_type === "text" ? "Note" : cell.cell_type);
      const sec = el("section", { class: `kr-section${isStale ? " is-stale" : ""}`, id: `kr-sec-${cell.cell_id}` });

      sec.append(el("div", { class: "kr-section-head" }, [
        el("h2", { class: "kr-h2" }, [
          el("span", { class: "kr-sec-num", text: `${idx + 1}.` }),
          document.createTextNode(` ${secTitle}`),
        ]),
        isStale ? el("span", { class: "st-badge st-badge-solar", text: "Obsolète" }) : null,
      ].filter(Boolean)));

      if (cell.cell_type === "text") {
        sec.append(renderMarkdownSafe(cell.source || ""));
      } else {
        const svg = cell.metadata?.figure_svg || "";
        const out = cell.metadata?.output || "";
        const tables = Array.isArray(cell.metadata?.tables) ? cell.metadata.tables : [];

        if (svg) {
          figIndex += 1;
          const fig = el("figure", { class: "kr-figure" });
          const chartWrap = el("div", { class: "st-pipe-output-chart" });
          if (renderSvgInto(chartWrap, svg, secTitle)) {
            fig.append(chartWrap);
            fig.append(el("figcaption", { class: "kr-caption" }, [
              el("strong", { text: `Figure ${figIndex}. ` }),
              document.createTextNode(secTitle),
            ]));
            sec.append(fig);
          }
        }
        for (const tbl of tables) {
          const tableEl = renderDataTable(tbl);
          if (tableEl) sec.append(tableEl);
        }
        if (out) {
          sec.append(el("pre", { class: "st-pipe-output-text kr-stdout", text: out }));
        }
        if (cell.source && cell.source.trim()) {
          const codeLabel = cell.cell_type === "sql" ? "Voir la requête SQL" : "Voir le code Python";
          const codeEl = el("code");
          codeEl.innerHTML = highlightCode(cell.source, cell.cell_type);
          const fold = el("details", { class: "kr-code-fold" }, [
            el("summary", { text: codeLabel }),
            el("pre", { class: "kr-code-block" }, [codeEl]),
          ]);
          sec.append(fold);
        }
      }
      article.append(sec);
    });

    // Conclusions vérifiables
    if (state.claims.length) {
      const claimsSec = el("section", { class: "kr-section", id: "kr-sec-claims" });
      claimsSec.append(el("div", { class: "kr-section-head" }, [
        el("h2", { class: "kr-h2" }, [
          el("span", { class: "kr-sec-num", text: `${ordered.length + 1}.` }),
          document.createTextNode(" Conclusions vérifiables"),
        ]),
      ]));
      const list = el("div", { class: "kr-claims" });
      const badgeMap = {
        verified: { cls: "st-badge-lime", text: "Vérifiée" },
        needs_review: { cls: "st-badge-solar", text: "À vérifier" },
        unsupported: { cls: "st-badge-danger", text: "Sans preuve" },
      };
      for (const cl of state.claims) {
        const b = badgeMap[cl.status] || badgeMap.unsupported;
        list.append(el("div", { class: "kr-claim-item" }, [
          el("span", { class: `st-badge ${b.cls}`, text: b.text }),
          el("div", { class: "kr-claim-text" }, [
            el("p", { text: cl.statement }),
            cl.source_cell_id ? el("small", { class: "kr-claim-src", text: `Source : ${labelForCell(cl.source_cell_id)}` }) : null,
          ].filter(Boolean)),
        ]));
      }
      claimsSec.append(list);
      article.append(claimsSec);
    }

    visual.append(article);
  }
}

function updateReportAvailability() {
  const available = notebookReportHasContent(state.cells, state.claims);
  const emptyState = $("st-pipe-report-empty");
  if (emptyState) emptyState.hidden = available;
  for (const id of ["st-pipe-report-btn", "st-pipe-report-dl-html", "st-pipe-report-dl-ipynb", "st-pipe-report-dl"]) {
    const button = $(id);
    if (button) button.disabled = !available;
  }
  if (!available) state.reportDraft = null;
}

function buildIpynbObject() {
  const ctx = getContext();
  const info = ctx ? extractDatasetInfo(ctx.state) : { projectName: "Rapport", datasetName: "Dataset", versionId: "" };
  const ordered = getOrderedCellsForReport();
  const splitLines = (txt) => {
    const raw = String(txt || "");
    if (!raw) return [];
    const lines = raw.split("\n");
    return lines.map((line, i) => (i < lines.length - 1 ? `${line}\n` : line));
  };

  const nbCells = [
    {
      cell_type: "markdown",
      metadata: {},
      source: splitLines(`# ${info.projectName || "Rapport Data Cleaner AI"}\n\n**Dataset :** \`${info.datasetName}\`${info.versionId ? ` (version \`${info.versionId}\`)` : ""}\n`),
    },
  ];

  ordered.forEach((cell, idx) => {
    const title = cell.title || (cell.cell_type === "python" ? "Analyse" : cell.cell_type);
    if (cell.cell_type === "text") {
      nbCells.push({
        cell_type: "markdown",
        metadata: {},
        source: splitLines(`## ${idx + 1}. ${title}\n\n${cell.source || ""}`),
      });
    } else {
      nbCells.push({
        cell_type: "markdown",
        metadata: {},
        source: splitLines(`## ${idx + 1}. ${title}`),
      });
      const outputs = [];
      if (cell.metadata?.output) {
        outputs.push({
          output_type: "stream",
          name: "stdout",
          text: splitLines(cell.metadata.output),
        });
      }
      if (Array.isArray(cell.metadata?.tables)) {
        for (const tbl of cell.metadata.tables) {
          const tableNode = renderDataTable(tbl);
          if (tableNode) {
            outputs.push({
              output_type: "display_data",
              data: { "text/html": [tableNode.outerHTML] },
              metadata: {},
            });
          }
        }
      }
      if (cell.metadata?.figure_svg) {
        outputs.push({
          output_type: "display_data",
          data: { "image/svg+xml": splitLines(cell.metadata.figure_svg) },
          metadata: {},
        });
      }
      nbCells.push({
        cell_type: "code",
        execution_count: idx + 1,
        metadata: { collapsed: false },
        outputs,
        source: splitLines(cell.source || ""),
      });
    }
  });

  if (state.claims.length) {
    const lines = [`## ${ordered.length + 1}. Conclusions vérifiables`, ""];
    for (const cl of state.claims) {
      const label = cl.status === "verified" ? "Vérifiée" : cl.status === "needs_review" ? "À vérifier" : "Sans preuve";
      lines.push(`- **[${label}]** ${cl.statement}`);
    }
    nbCells.push({ cell_type: "markdown", metadata: {}, source: splitLines(lines.join("\n")) });
  }

  return {
    nbformat: 4,
    nbformat_minor: 5,
    metadata: {
      kernelspec: { display_name: "Python 3", language: "python", name: "python3" },
      language_info: { name: "python", version: "3.11" },
    },
    cells: nbCells,
  };
}

function downloadBlob(content, mime, filename) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function exportStandaloneHtmlReport() {
  const ctx = getContext();
  if (!ctx) return setStatus("Chargez d’abord un dataset.", "error");
  if (!state.reportDraft) {
    state.reportDraft = { markdown: "" };
  }
  state.reportTab = "visual";
  renderReportPreview();
  const reportNode = $("st-pipe-report-visual")?.querySelector(".kr-report");
  if (!reportNode) return setStatus("Aucune section à exporter.", "error");
  const info = extractDatasetInfo(ctx.state);
  const standaloneCss = `
    body { margin: 0; padding: 36px 20px; background: #f8fafc; color: #0f172a; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; line-height: 1.6; }
    .kr-report { max-width: 880px; margin: 0 auto; background: #fff; border: 1px solid #e2e8f0; border-radius: 14px; padding: 40px 44px; box-shadow: 0 4px 20px rgba(15,23,42,0.04); }
    .kr-kicker { font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: .06em; color: #5b46e8; margin-bottom: 8px; }
    .kr-title { margin: 0 0 10px; font-size: 30px; line-height: 1.2; letter-spacing: -.02em; }
    .kr-subtitle { margin: 0 0 16px; color: #475569; font-size: 15px; }
    .kr-stats { display: flex; flex-wrap: wrap; gap: 8px; padding-bottom: 20px; border-bottom: 1px solid #e2e8f0; }
    .kr-stat { font-size: 12px; font-weight: 600; background: #f1f5f9; color: #334155; padding: 4px 10px; border-radius: 999px; }
    .kr-toc { margin: 22px 0; padding: 14px 18px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; }
    .kr-toc-label { font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: .06em; color: #64748b; }
    .kr-toc-list { margin: 8px 0 0; padding: 0; display: flex; flex-wrap: wrap; gap: 6px 22px; list-style: none; }
    .kr-toc-list a { color: #334155; text-decoration: none; font-size: 13.5px; }
    .kr-toc-list a:hover { color: #5b46e8; text-decoration: underline; }
    .kr-section { margin: 28px 0; }
    .kr-h2 { font-size: 20px; margin: 0 0 12px; padding-bottom: 6px; border-bottom: 1px solid #e2e8f0; }
    .kr-sec-num { color: #5b46e8; }
    .kr-figure { margin: 16px 0; padding: 14px; border: 1px solid #e2e8f0; border-radius: 10px; background: #fff; }
    .kr-figure svg { max-width: 100%; height: auto; display: block; margin: 0 auto; }
    .kr-caption { margin-top: 10px; font-size: 12.5px; color: #475569; text-align: center; }
    .kr-code-fold { margin-top: 12px; border: 1px solid #e2e8f0; border-radius: 8px; background: #f8fafc; }
    .kr-code-fold summary { cursor: pointer; padding: 7px 12px; font-size: 12.5px; font-weight: 600; color: #475569; }
    .kr-code-block { margin: 0; padding: 12px; overflow-x: auto; font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 12.5px; border-top: 1px solid #e2e8f0; }
    .tok-kw { color: #0369a1; font-weight: 600; } .tok-fn { color: #6d28d9; } .tok-num { color: #b45309; } .tok-str { color: #15803d; } .tok-cmt { color: #94a3b8; font-style: italic; }
    .hex-df-scroll { overflow-x: auto; border: 1px solid #e2e8f0; border-radius: 8px; margin-top: 12px; }
    .hex-df-table, .kr-md-table { border-collapse: collapse; width: 100%; font-size: 12.5px; }
    .hex-df-table th, .kr-md-table th { background: #f1f5f9; padding: 7px 11px; text-align: left; border-bottom: 1px solid #cbd5e1; white-space: nowrap; }
    .hex-df-table td, .kr-md-table td { padding: 6px 11px; border-bottom: 1px solid #f1f5f9; white-space: nowrap; }
    .hex-df-table tr:nth-child(even) td { background: #f8fafc; }
    .is-num { text-align: right !important; font-variant-numeric: tabular-nums; }
    .hex-df-idx { color: #64748b; text-align: right; }
    .hex-df-meta { font-size: 11.5px; color: #64748b; margin-top: 4px; }
    .st-pipe-output-text { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 10px 12px; overflow-x: auto; font-size: 12px; }
    .kr-claims { display: flex; flex-direction: column; gap: 10px; }
    .kr-claim-item { display: flex; gap: 10px; align-items: flex-start; padding: 10px 14px; border: 1px solid #e2e8f0; border-radius: 9px; background: #f8fafc; }
    .kr-claim-text p { margin: 0; font-size: 14px; }
    .kr-claim-src { color: #64748b; font-size: 12px; }
    .st-badge { font-size: 11px; font-weight: 700; padding: 3px 8px; border-radius: 999px; white-space: nowrap; }
    .st-badge-lime { background: #dcfce7; color: #166534; }
    .st-badge-solar { background: #fef3c7; color: #92400e; }
    .st-badge-danger { background: #fee2e2; color: #991b1b; }
    @media print { body { background: #fff; padding: 0; } .kr-report { border: 0; box-shadow: none; padding: 0; } .kr-code-fold { break-inside: avoid; } }
  `;
  const htmlDoc = `<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${escapeHtml(info.projectName || "Rapport Data Cleaner AI")}</title><style>${standaloneCss}</style></head><body>${reportNode.outerHTML}</body></html>`;
  downloadBlob(htmlDoc, "text/html;charset=utf-8", `rapport-${ctx.ref.dataset_id}.html`);
  setStatus("Rapport HTML téléchargé (prêt à ouvrir ou imprimer en PDF).", "ok");
}

function renderPipeline() {
  updateSummaryCounts();
  renderHexHeaderAndSidebar();
  renderCellsSection();
  renderDepsSection();
  renderClaimsSection();
  renderReportPreview();
}

function bindEvents() {
  $("st-pipe-import-charts")?.addEventListener("click", () => void importActiveChartsIntoCells());
  $("st-pipe-save-all")?.addEventListener("click", () => void saveAllFiles());
  $("st-pipe-run-all")?.addEventListener("click", () => void runAllCells());
  $("st-pipe-refresh")?.addEventListener("click", () => void refreshPipeline());

  $("st-pipe-report-tab-visual")?.addEventListener("click", () => {
    state.reportTab = "visual";
    renderReportPreview();
  });
  $("st-pipe-report-tab-md")?.addEventListener("click", () => {
    state.reportTab = "md";
    renderReportPreview();
  });
  $("st-pipe-report-dl-html")?.addEventListener("click", () => exportStandaloneHtmlReport());
  $("st-pipe-report-dl-ipynb")?.addEventListener("click", () => {
    const ctx = getContext();
    if (!ctx) return setStatus("Chargez d’abord un dataset.", "error");
    const ipynb = buildIpynbObject();
    downloadBlob(JSON.stringify(ipynb, null, 2), "application/x-ipynb+json;charset=utf-8", `rapport-${ctx.ref.dataset_id}.ipynb`);
    setStatus("Notebook Jupyter (.ipynb) exporté.", "ok");
  });

  document.addEventListener("keydown", (event) => {
    if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== "s") return;
    const card = event.target?.closest?.("[data-hex-cell-id]")
      || state.lastFocusedTextarea?.closest?.("[data-hex-cell-id]");
    if (!card) return;
    const cell = state.cells.find((item) => item.cell_id === card.getAttribute("data-hex-cell-id"));
    if (!cell) return;
    event.preventDefault();
    void saveCell(cell, card);
  });
  window.addEventListener("beforeunload", (event) => {
    if (!state.dirtyCellIds.size) return;
    event.preventDefault();
    event.returnValue = "";
  });

  document.querySelectorAll("[data-pipe-add]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const ctx = getContext();
      if (!ctx) return setStatus("Chargez d’abord un dataset.", "error");
      const cellType = btn.getAttribute("data-pipe-add");
      const defaultSources = {
        python: "",
        sql: "SELECT * FROM dataset LIMIT 20",
        text: "# Titre\n\nÉcrivez votre analyse en **Markdown**…",
        result: "",
      };
      try {
        const fileName = uniqueNotebookFileName(state.cells, cellType);
        const created = await ctx.api.createCell(ctx.ref, {
          cell_type: cellType,
          title: fileName,
          source: defaultSources[cellType] ?? "",
        });
        state.activeCellId = created?.cell_id || null;
        setStatus(`Fichier « ${fileName} » créé et enregistré.`, "ok");
        await refreshPipeline();
      } catch (err) {
        setStatus(err?.message || "Erreur lors de l’ajout de la cellule.", "error");
      }
    });
  });

  $("st-pipe-add-ai")?.addEventListener("click", () => {
    const panel = $("hex-ai-cell-panel");
    if (!panel) return;
    const willOpen = panel.hidden;
    panel.hidden = !willOpen;
    if (willOpen) $("hex-ai-cell-input")?.focus();
  });

  $("hex-ai-cell-cancel")?.addEventListener("click", () => {
    const panel = $("hex-ai-cell-panel");
    if (panel) panel.hidden = true;
  });

  $("hex-ai-cell-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const ctx = getContext();
    if (!ctx) return setStatus("Chargez d’abord un dataset.", "error");
    const input = $("hex-ai-cell-input");
    const submitBtn = $("hex-ai-cell-submit");
    const prompt = (input?.value || "").trim();
    if (!prompt) return;
    if (!ctx.api?.patchBlock) return setStatus("API de génération indisponible.", "error");
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = "Génération…";
    }
    setStatus("L’agent prépare la nouvelle cellule Python…", "neutral");
    try {
      const wsState = ws()?.getState?.() || {};
      const info = extractDatasetInfo(wsState);
      const insp = wsState?.inspection || wsState?.response?.inspection || {};
      const schemaCols = Array.isArray(insp?.schema) && insp.schema.length
        ? insp.schema.map((c) => ({ name: c.name, physical_type: c.physical_type }))
        : info.columns.map((c) => ({ name: c.name, physical_type: c.dtype }));
      const res = await ctx.api.patchBlock(ctx.ref, {
        block_id: `ai-cell-${Date.now()}`,
        block_kind: "block",
        instruction: `Crée une nouvelle cellule Python autonome style Jupyter/Hex pour répondre à cette demande : « ${prompt} ». Règles importantes : (1) Si la demande porte sur un aperçu, un tableau, des lignes, un filtre ou un résumé tabulaire (ex. les 10 premières lignes, describe, value_counts, groupby), termine la cellule par l'expression DataFrame ou Series nue à afficher (ex. df.head(10)), SANS écrire result = ... ni charts = [] ni kpis = []. (2) Ne fais jamais df.dropna() sauf si l'utilisateur le demande explicitement. (3) Si la demande est visuelle, choisis le graphique Matplotlib/Seaborn le plus pertinent et termine par plt.tight_layout(). (4) Ne modifie pas df de manière destructrice et respecte strictement les règles du sandbox AST Pyodide.`,
        current_code: "# Nouvelle cellule Python d'analyse\n# Utilise df (DataFrame pandas déjà chargé).",
        schema_context: {
          dataset: info.datasetName,
          row_count: info.rowCount,
          columns: schemaCols.slice(0, 40),
          existing_cells: state.cells.map((c) => c.title).filter(Boolean).slice(0, 15),
        },
      });
      let generatedCode = typeof res?.patched_code === "string" ? res.patched_code.trim() : "";
      if (!generatedCode) throw new Error("L’agent n’a renvoyé aucun code.");
      // Filet de sécurité Carnet : si l'agent a écrit `result = ...` sans graphique ni expression finale,
      // retire `charts = []` / `kpis = []` et évalue `result` en dernière ligne pour afficher le DataFrame.
      if (!/\bplt\.|\bsns\./.test(generatedCode) && /^\s*result\s*=/m.test(generatedCode)) {
        const cleanedLines = generatedCode
          .split("\n")
          .filter((line) => !/^\s*(charts|kpis)\s*=\s*\[\s*\]\s*$/.test(line));
        const lastNonEmpty = [...cleanedLines].reverse().find((line) => line.trim() && !line.trim().startsWith("#")) || "";
        if (/^\s*result\s*=/.test(lastNonEmpty) || !/^\s*result\s*$/.test(lastNonEmpty)) {
          cleanedLines.push("result");
        }
        generatedCode = cleanedLines.join("\n").trim();
      }
      const cellTitle = (prompt.length > 52 ? `${prompt.slice(0, 49)}…` : prompt);
      const created = await ctx.api.createCell(ctx.ref, {
        cell_type: "python",
        title: cellTitle,
        source: generatedCode,
        summary: res?.summary || "Cellule générée par l’agent",
      });
      if (input) input.value = "";
      const panel = $("hex-ai-cell-panel");
      if (panel) panel.hidden = true;
      await refreshPipeline();
      let executionSucceeded = true;
      if (created?.cell_id) {
        executionSucceeded = await runSingleCell(created, generatedCode, cellTitle);
        await refreshPipeline();
      }
      if (executionSucceeded) {
        setStatus(res?.summary || "Cellule générée et exécutée.", "ok");
      } else {
        setStatus("La cellule IA a été créée, mais son exécution a échoué. Vérifiez le code et le message d’erreur.", "error");
      }
    } catch (err) {
      setStatus(err?.message || "Impossible de générer la cellule IA.", "error");
    } finally {
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.textContent = "Générer et exécuter";
      }
    }
  });

  $("st-pipe-dep-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const ctx = getContext();
    if (!ctx) return;
    const up = $("st-pipe-dep-up")?.value;
    const down = $("st-pipe-dep-down")?.value;
    const kind = $("st-pipe-dep-kind")?.value || "data";
    if (!up || !down) return setStatus("Sélectionnez une cellule amont et une cellule aval.", "error");
    try {
      await ctx.api.addCellDependency(ctx.ref, { upstream_cell_id: up, downstream_cell_id: down, link_kind: kind });
      setStatus("Lien ajouté.", "ok");
      await refreshPipeline();
    } catch (err) {
      setStatus(err?.message || "Lien refusé (cycle ou invalide).", "error");
    }
  });

  $("st-pipe-report-btn")?.addEventListener("click", async () => {
    const ctx = getContext();
    if (!ctx) return;
    if (!notebookReportHasContent(state.cells, state.claims)) {
      setStatus("Ajoutez une cellule ou une conclusion avant de générer le rapport.", "neutral");
      return;
    }
    try {
      state.reportDraft = await ctx.api.getReportDraft(ctx.ref, "json");
      state.reportTab = "visual";
      renderReportPreview();
      setStatus(`Rapport assemblé (${state.cells.length} cellule(s), ${state.claims.length} conclusion(s)).`, "ok");
    } catch (err) {
      setStatus(err?.message || "Impossible de générer le rapport.", "error");
    }
  });

  $("st-pipe-report-dl")?.addEventListener("click", async () => {
    const ctx = getContext();
    if (!ctx) return;
    try {
      const md = await ctx.api.getReportDraft(ctx.ref, "markdown");
      downloadBlob(md, "text/markdown;charset=utf-8", `rapport-${ctx.ref.dataset_id}.md`);
    } catch (err) {
      setStatus(err?.message || "Impossible de télécharger le Markdown.", "error");
    }
  });

  $("st-pipe-claim-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const ctx = getContext();
    if (!ctx) return;
    const textInput = $("st-pipe-claim-text");
    const cellSel = $("st-pipe-claim-cell");
    const statement = (textInput?.value || "").trim();
    if (!statement) return;
    try {
      const created = await ctx.api.createClaim(ctx.ref, {
        statement,
        source_cell_id: cellSel?.value || null,
        status: "verified",
      });
      if (textInput) textInput.value = "";
      setStatus(
        created?.status === "verified" ? "Conclusion vérifiée enregistrée." : "Conclusion enregistrée comme « Sans preuve ».",
        created?.status === "verified" ? "ok" : "neutral",
      );
      await refreshPipeline();
    } catch (err) {
      setStatus(err?.message || "Erreur lors de l’ajout de la conclusion.", "error");
    }
  });

  document.querySelectorAll('.st-nav-item[data-nav="notebook"]').forEach((btn) => {
    btn.addEventListener("click", () => setTimeout(() => void refreshPipeline(), 120));
  });
  window.addEventListener("dc:state", () => {
    const view = $("st-view-notebook");
    if (view && !view.hidden) {
      const ctx = getContext();
      if (ctx && ctx.refKey !== state.refKey) void refreshPipeline();
      else renderHexHeaderAndSidebar();
    }
  });
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", bindEvents);
} else {
  bindEvents();
}
