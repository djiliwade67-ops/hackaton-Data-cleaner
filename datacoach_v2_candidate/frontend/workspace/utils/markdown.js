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
