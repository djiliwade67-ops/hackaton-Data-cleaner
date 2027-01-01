/** Safe Markdown-to-DOM renderer (no innerHTML, no raw HTML parsing). */
export function appendInline(parent, value) {
  const pattern = /(\*\*[^*]+\*\*|__[^_]+__|`[^`]+`|\*[^*]+\*|_[^_]+_)/g;
  let offset = 0;
  for (const match of String(value).matchAll(pattern)) {
    const index = match.index;
    if (index > offset) parent.append(document.createTextNode(value.slice(offset, index)));
    const token = match[0];
    const isStrong = token.startsWith("**") || token.startsWith("__");
    const node = isStrong
      ? document.createElement("strong")
      : token.startsWith("`") ? document.createElement("code") : document.createElement("em");
    node.textContent = token.slice(isStrong ? 2 : 1, isStrong ? -2 : -1);
    parent.append(node);
    offset = index + token.length;
  }
  if (offset < value.length) parent.append(document.createTextNode(value.slice(offset)));
}

function splitTableRow(line) {
  const input = String(line || "").trim().replace(/^\|/, "").replace(/\|$/, "");
  const cells = [];
  let cell = "";
  let escaped = false;
  for (const char of input) {
    if (escaped) {
      cell += char === "|" ? "|" : `\\${char}`;
      escaped = false;
    } else if (char === "\\") {
      escaped = true;
    } else if (char === "|") {
      cells.push(cell.trim());
      cell = "";
    } else {
      cell += char;
    }
  }
  if (escaped) cell += "\\";
  cells.push(cell.trim());
  return cells;
}

function isTableDivider(line) {
  return /^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$/.test(String(line || ""));
}

export function renderMarkdown(container, source) {
  container.replaceChildren();
  const lines = String(source || "").replace(/\r/g, "").split("\n");
  let paragraph = [];
  let list = null;
  const flushParagraph = () => {
    if (!paragraph.length) return;
    const p = document.createElement("p");
    appendInline(p, paragraph.join(" "));
    container.append(p);
    paragraph = [];
  };
  const closeList = () => { list = null; };
  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index];
    if (!line.trim()) { flushParagraph(); closeList(); continue; }
    if (/^\s*```/.test(line)) {
      flushParagraph();
      closeList();
      const codeLines = [];
      index += 1;
      while (index < lines.length && !/^\s*```/.test(lines[index])) codeLines.push(lines[index++]);
      const pre = document.createElement("pre");
      const code = document.createElement("code");
      code.textContent = codeLines.join("\n");
      pre.append(code);
      container.append(pre);
      continue;
    }
    if (line.includes("|") && index + 1 < lines.length && isTableDivider(lines[index + 1])) {
      flushParagraph();
      closeList();
      const headers = splitTableRow(line);
      const alignments = splitTableRow(lines[index + 1]).map((cell) => {
        const left = cell.startsWith(":");
        const right = cell.endsWith(":");
        return left && right ? "center" : right ? "right" : "left";
      });
      const table = document.createElement("table");
      table.className = "dc-markdown-table";
      const thead = document.createElement("thead");
      const headRow = document.createElement("tr");
      headers.forEach((text, cellIndex) => {
        const th = document.createElement("th");
        th.style.textAlign = alignments[cellIndex] || "left";
        appendInline(th, text);
        headRow.append(th);
      });
      thead.append(headRow);
      const tbody = document.createElement("tbody");
      index += 2;
      while (index < lines.length && lines[index].includes("|") && lines[index].trim()) {
        const values = splitTableRow(lines[index]);
        const row = document.createElement("tr");
        headers.forEach((_, cellIndex) => {
          const td = document.createElement("td");
          td.style.textAlign = alignments[cellIndex] || "left";
          appendInline(td, values[cellIndex] || "");
          row.append(td);
        });
        tbody.append(row);
        index += 1;
      }
      table.append(thead, tbody);
      const wrap = document.createElement("div");
      wrap.className = "dc-markdown-table-wrap";
      wrap.append(table);
      container.append(wrap);
      index -= 1;
      continue;
    }
    const heading = line.match(/^\s*(#{1,6})\s+(.+?)\s*#*\s*$/);
    if (heading) {
      flushParagraph();
      closeList();
      const h = document.createElement(`h${Math.min(heading[1].length, 4)}`);
      appendInline(h, heading[2]);
      container.append(h);
      continue;
    }
    if (/^\s*(?:---+|\*\s*\*\s*\*|___+)\s*$/.test(line)) {
      flushParagraph();
      closeList();
      container.append(document.createElement("hr"));
      continue;
    }
    const item = line.match(/^\s*(?:([-*+])|(\d+)\.)\s+(.+)$/);
    if (item) {
      flushParagraph();
      const kind = item[2] ? "ol" : "ul";
      if (!list || list.tagName.toLowerCase() !== kind) {
        closeList();
        list = document.createElement(kind);
        container.append(list);
      }
      const li = document.createElement("li");
      appendInline(li, item[3]);
      list.append(li);
      continue;
    }
    closeList();
    paragraph.push(line.trim());
  }
  flushParagraph();
}
