// Lecture rédigée du dataset, répartitions et diagrammes du chat.
const $ = (id) => document.getElementById(id);
const el = (tag, text, cls) => { const n = document.createElement(tag); if (text) n.textContent = text; if (cls) n.className = cls; return n; };
const nf = (v) => v.toLocaleString("fr-FR", { maximumFractionDigits: 1 });
const COLORS = ["#2f55d4", "#0f8a78", "#d08a1e", "#8a4fbf", "#c2456b", "#4a90c2", "#6b7a3a", "#7a7f8c"];

function parseCsv(text) {
  const first = text.slice(0, text.indexOf("\n"));
  const sep = [";", "\t", ","].sort((a, b) => first.split(b).length - first.split(a).length)[0];
  const rows = []; let row = [], cell = "", quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) { if (c !== '"') cell += c; else if (text[i + 1] === '"') { cell += c; i++; } else quoted = false; }
    else if (c === '"' && !cell) quoted = true;
    else if (c === sep) { row.push(cell); cell = ""; }
    else if (c === "\n") { row.push(cell.replace(/\r$/, "")); rows.push(row); row = []; cell = ""; }
    else cell += c;
  }
  if (cell || row.length) rows.push([...row, cell]);
  return rows;
}

function profile(rows) {
  const [head, ...body] = rows;
  const columns = head.map((name, i) => {
    const raw = body.map((r) => r[i] ?? ""), values = raw.map((v) => v.trim()).filter(Boolean);
    const counts = new Map(); values.forEach((v) => counts.set(v, (counts.get(v) || 0) + 1));
    const top = [...counts].sort((a, b) => b[1] - a[1]);
    const isDate = values.length && values.slice(0, 50).every((v) => /^(\d{4}-\d\d-\d\d|\d\d\/\d\d\/\d{4})/.test(v));
    const isNumber = !isDate && values.length && values.every((v) => Number.isFinite(Number(v.replace(",", "."))));
    const isCode = /(^|[ _])(id|code|numéro|numero)([ _]|$)/i.test(name);
    return { name, values, top, isDate, isNumber: isNumber && !isCode, isCode,
      missing: raw.length - values.length, spaces: raw.filter((v) => v && v !== v.trim()).length,
      variants: counts.size - new Set([...counts.keys()].map((v) => v.toLowerCase())).size };
  });
  return { rows: body.length, columns, duplicates: body.length - new Set(body.map((r) => JSON.stringify(r))).size };
}

function findings(data) {
  const out = [];
  const birth = data.columns.find((c) => c.isDate && /naiss/i.test(c.name));
  let ages;
  if (birth) {
    ages = birth.values.map((v) => new Date().getFullYear() - Number(v.match(/\d{4}/)[0])).sort((a, b) => a - b);
    out.push(`Âge : la moitié des personnes ont moins de ${ages[ages.length >> 1]} ans, l’autre moitié plus. Les âges vont d’environ ${ages[0]} à ${ages.at(-1)} ans (calcul à partir de l’année de naissance).`);
  }
  const cats = data.columns.filter((c) => !c.isDate && !c.isNumber && !c.isCode && c.top.length > 1
    && c.top.length <= Math.max(50, data.rows * 0.1) && !/^(nom|prénom|prenom)/i.test(c.name)).slice(0, 4);
  for (const c of cats) {
    const [label, n] = c.top[0], share = n / c.values.length;
    const three = c.top.slice(0, 3).reduce((s, x) => s + x[1], 0) / c.values.length;
    out.push(`${c.name} : « ${label} » arrive en tête (${nf(share * 100)} % des valeurs renseignées). ` +
      (c.top.length === 2 ? (share < 0.55 ? "Les deux groupes sont presque à égalité." : "Un groupe domine nettement l’autre.")
        : three > 0.6 ? "Trois catégories concentrent l’essentiel des cas." : `Les cas sont dispersés entre ${c.top.length} catégories.`));
  }
  for (const c of data.columns.filter((c) => c.isNumber).slice(0, 2)) {
    const v = c.values.map((x) => Number(x.replace(",", "."))).sort((a, b) => a - b);
    out.push(`${c.name} : valeur centrale ${nf(v[v.length >> 1])}, de ${nf(v[0])} à ${nf(v.at(-1))}.`);
  }
  return { out, cats, ages };
}

function cleaning(data) {
  const out = [];
  for (const c of data.columns) {
    if (c.missing) out.push(`« ${c.name} » est vide sur ${c.missing} ligne(s) (${nf(c.missing / data.rows * 100)} %). Ces lignes sont conservées ; les analyses de cette colonne ne portent que sur les valeurs renseignées.`);
    if (c.spaces) out.push(`« ${c.name} » contient ${c.spaces} valeur(s) entourées d’espaces inutiles. Je les ignore dans cette lecture.`);
    if (c.variants) out.push(`« ${c.name} » écrit ${c.variants} valeur(s) avec des majuscules différentes : elles risquent d’être comptées à part.`);
  }
  if (data.duplicates) out.push(`${data.duplicates} ligne(s) sont des doublons exacts.`);
  return out.length ? out : ["Je n’ai trouvé ni cellule vide, ni doublon exact, ni espace parasite."];
}

function graph(title, entries, pie) {
  const box = el("figure", "", "v3-panel dc-graph"); box.append(el("figcaption", title));
  const total = entries.reduce((s, e) => s + e[1], 0), max = Math.max(...entries.map((e) => e[1]));
  if (pie) {
    let at = 0;
    const disc = el("div", "", "dc-pie");
    disc.style.background = `conic-gradient(${entries.map((e, i) => `${COLORS[i % 8]} ${at / total * 100}% ${(at += e[1]) / total * 100}%`).join(",")})`;
    disc.setAttribute("aria-hidden", "true"); box.append(disc);
  }
  entries.forEach(([label, n], i) => {
    const line = el("div", "", "dc-bar"); line.append(el("span", label), el("b", pie ? `${n} · ${nf(n / total * 100)} %` : String(n)));
    const bar = el("i"); bar.style.width = `${pie ? 10 : n / max * 100}%`; bar.style.background = COLORS[pie ? i % 8 : 0];
    line.append(bar); box.append(line);
  });
  return box;
}

function block(id, parent, title, paragraphs) {
  $(id)?.remove();
  const s = el("section", "", "v3-panel dc-text"); s.id = id; s.append(el("h2", title), ...paragraphs.map((p) => el("p", p)));
  const cover = id !== "dc-clean" && id !== "dc-reading" && parent.querySelector(":scope > :not(.dc-text)");
  if (cover) cover.after(s); else parent.prepend(s);
  return s;
}

let run = 0;
document.addEventListener("dc:dashboard", async ({ detail: { api, ref, name } }) => {
  const current = ++run, key = `dc-report-${ref.version_id}`;
  if (document.body.dataset.dcVersion === ref.version_id) return;
  const data = profile(parseCsv(await api.getDatasetCsv(ref)));
  if (current !== run) return;
  document.body.dataset.dcVersion = ref.version_id;
  const { out, cats, ages } = findings(data), dirty = cleaning(data);
  const about = `Le fichier « ${name} » contient ${nf(data.rows)} lignes et ${data.columns.length} colonnes : ${data.columns.map((c) => c.name).join(", ")}.`;

  block("dc-reading", document.querySelector(".dashboard-side-stack"), "Ce qu’il faut retenir", out.slice(0, 4));
  $("dashboard-summary").hidden = true;

  block("dc-clean", document.querySelector("[data-panel='quality']"), "État du fichier et traitements",
    [...dirty, "Votre fichier source n’est pas modifié. Un nettoyage crée une nouvelle version, décrite dans l’historique ci-dessous."]);

  let box = $("dc-graphs");
  if (!box) { box = el("div", "", "dc-graphs"); box.id = "dc-graphs"; $("dashboard-mini-charts").after(box); }
  box.replaceChildren(...cats.map((c) => c.top.length <= 5 ? graph(c.name, c.top, true) : graph(`${c.name} (8 premières)`, c.top.slice(0, 8))));
  if (ages) box.append(graph("Âge par tranche", [[0, 39, "Moins de 40 ans"], [40, 49, "40 à 49 ans"], [50, 59, "50 à 59 ans"], [60, 69, "60 à 69 ans"], [70, 200, "70 ans et plus"]]
    .map(([a, b, label]) => [label, ages.filter((x) => x >= a && x <= b).length])));

  const report = document.querySelector("[data-panel='report']");
  const limits = ["Ces résultats décrivent uniquement ce fichier. Ils montrent des répartitions, pas des causes.", ...dirty];
  block("dc-limits", report, "Limites à garder en tête", limits);
  block("dc-findings", report, "Ce qu’on en retient", out);
  const story = block("dc-story", report, "De quoi parle ce dataset", [about]);
  let text = null;
  try { text = sessionStorage.getItem(key); } catch { /* cache indisponible */ }
  if (!text) {
    const wait = el("p", "Rédaction de l’analyse par l’agent…"); story.append(wait);
    try {
      const reply = await api.ask(ref, "Rédige en français simple, en 3 courts paragraphes sans liste, tableau, code ni titre : de quoi traite ce dataset, les idées importantes qu’on en retient, et les questions à approfondir. Explique le sens des résultats, n’invente aucun chiffre.");
      text = reply.answer;
      if (text) sessionStorage.setItem(key, text);
    } catch { /* la lecture locale reste affichée */ }
    wait.remove();
  }
  if (text && current === run) story.append(...text.replace(/[*#`]/g, "").split(/\n\s*\n/).map((p) => el("p", p)));
});

// Remplace les blocs JSON de graphique du chat par un vrai diagramme.
function drawChatCharts() {
  document.querySelectorAll("#full-thread pre, #drawer-thread pre").forEach((pre) => {
    try {
      const spec = JSON.parse(pre.textContent);
      if (!["pie", "donut", "bar"].includes(spec.type)) return;
      const entries = spec.data.map((row) => { const v = Object.values(row); return [String(v[0]), Number(v[1])]; });
      if (!entries.length || entries.some((e) => !(e[1] >= 0))) return;
      pre.replaceWith(graph(spec.title || "Graphique", entries, spec.type !== "bar"));
    } catch { /* bloc de code ordinaire */ }
  });
}
for (const id of ["full-thread", "drawer-thread"]) new MutationObserver(drawChatCharts).observe($(id), { childList: true, subtree: true });
