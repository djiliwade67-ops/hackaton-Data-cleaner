import test from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";

import { parseCsvText, getDatasetType, formatReadingNumber } from "../frontend/workspace/utils/csv_parse.js";
import {
  dashboardRefKey,
  dashboardCacheKey,
  activeDatasetKey,
  activeThreadKey,
  saveActiveThreadId,
  loadActiveThreadId,
} from "../frontend/workspace/utils/storage_keys.js";
import { normalizeChartSpec } from "../frontend/visualization/chart_renderer.js";
import { BrowserExecutionClient } from "../frontend/execution/execution_channel.js";
import { SqlRunner, validateReadOnlySql } from "../frontend/execution/sql_runner.js";
import { WorkspaceApiClient } from "../frontend/workspace/api_client.js";
import { inferDashboardColumns, createDashboardConfig, buildDashboardCode } from "../frontend/workspace/dashboard_analysis.js";
import { buildStandaloneReportHtml } from "../frontend/workspace/utils/report_export.js";
import { notebookReportHasContent } from "../frontend/workspace/utils/notebook_report_state.js";
import { renderMarkdown } from "../frontend/workspace/utils/markdown.js";
import { notebookSqlResultTable } from "../frontend/workspace/utils/notebook_outputs.js";
import { notebookFileName, uniqueNotebookFileName } from "../frontend/workspace/utils/notebook_files.js";
import { buildAutomaticReportInsights } from "../frontend/workspace/utils/report_insights.js";

test("parseCsvText handles BOM, CRLF, quoted commas, and escaped quotes", () => {
  const raw = '\uFEFFregion,note,ventes\r\n"Nord, Est","Prix ""promo""",120\r\nSud,Normal,80\r\n';
  const parsed = parseCsvText(raw);
  assert.deepEqual(parsed.headers, ["region", "note", "ventes"]);
  assert.equal(parsed.rows.length, 2);
  assert.equal(parsed.rows[0].region, "Nord, Est");
  assert.equal(parsed.rows[0].note, 'Prix "promo"');
  assert.equal(parsed.rows[1].ventes, "80");
});

test("getDatasetType and formatReadingNumber format values cleanly", () => {
  assert.equal(getDatasetType("ventes_2026.xlsx"), "XLSX");
  assert.equal(getDatasetType("rapport.json"), "JSON");
  assert.ok(formatReadingNumber(1234.5).includes("1"));
});

test("notebook report is available only after a cell or conclusion exists", () => {
  assert.equal(notebookReportHasContent([], []), false);
  assert.equal(notebookReportHasContent([{ cell_id: "c1" }], []), true);
  assert.equal(notebookReportHasContent([], [{ claim_id: "q1" }]), true);
});

test("notebook files keep an editor extension and generate unique names", () => {
  const cells = [
    { cell_type: "python", title: "analyse.py" },
    { cell_type: "sql", title: "requete" },
  ];
  assert.equal(notebookFileName(cells[0]), "analyse.py");
  assert.equal(notebookFileName(cells[1]), "requete.sql");
  assert.equal(uniqueNotebookFileName(cells, "python"), "analyse-2.py");
  assert.equal(uniqueNotebookFileName(cells, "text"), "notes.md");
});

test("automatic report insights describe observed values and skip identifier columns", () => {
  const insights = buildAutomaticReportInsights({
    sourceRows: 100,
    chartRows: [{ spec: { chart_type: "bar", title: "Chiffre par région", points: [
      { x: "Nord", y: 90 }, { x: "Sud", y: 12 },
    ] } }],
    inspection: {
      schema: [
        { name: "revenue", physical_type: "number" },
        { name: "region", physical_type: "string" },
        { name: "customer_id", physical_type: "integer" },
      ],
      semantic_map: { customer_id: { role: "identifier" }, region: { role: "category" } },
      profile: {
        revenue: { rows: 100, missing: 2, min: 10, max: 90, mean: 42, numeric_count: 98, outlier_count: 3 },
        region: { rows: 100, missing: 0, distinct_count: 4, value_counts: [
          { value: "Nord", count: 40 }, { value: "Sud", count: 30 }, { value: "Est", count: 20 }, { value: "Ouest", count: 10 },
        ] },
        customer_id: { rows: 100, missing: 0, distinct_count: 100, min: 1, max: 100, mean: 50.5 },
      },
    },
  });
  assert.equal(insights.length, 5);
  assert.match(insights.find((item) => item.type === "quality").text, /revenue : 2 \(2 %\)/);
  assert.match(insights.find((item) => item.type === "distribution").text, /revenue : min\. 10, max\. 90, étendue 80, moyenne 42/);
  assert.match(insights.find((item) => item.type === "attention").text, /3 \(3,1 % des valeurs numériques\)/);
  assert.match(insights.find((item) => item.type === "segments").text, /Nord : 40 \(40 %\).*Sud : 30 \(30 %\)/);
  assert.equal(insights.find((item) => item.type === "distribution").title, "Étendue des mesures observées");
  assert.equal(insights.find((item) => item.type === "segments").title, "Répartition observée · region");
  assert.match(insights.find((item) => item.type === "comparison").text, /Nord.*90.*Sud.*12.*n’explique pas la cause/);
  assert.match(insights.find((item) => item.type === "comparison").fact, /Nord.*90.*Sud.*12/);
  assert.match(insights.find((item) => item.type === "comparison").hypothesis, /restent à tester/);
  assert.match(insights.find((item) => item.type === "comparison").takeaway, /effectifs/);
  assert.match(insights.find((item) => item.type === "comparison").certainty, /test statistique non réalisé/);
  assert.ok(insights.every((item) => !item.text.includes("customer_id")));
});

test("automatic report insights omit identifiers, coordinates, constants, and high-cardinality categories", () => {
  const insights = buildAutomaticReportInsights({
    sourceRows: 100,
    inspection: {
      ref: { row_count: 100 },
      schema: [
        { name: "PassengerId", physical_type: "integer" },
        { name: "Latitude", physical_type: "number" },
        { name: "constant", physical_type: "integer" },
        { name: "reference", physical_type: "string" },
        { name: "region", physical_type: "string" },
        { name: "promotion", physical_type: "string" },
        { name: "price", physical_type: "number" },
      ],
      semantic_map: { PassengerId: { role: "numeric_candidate" }, Latitude: { role: "numeric_candidate" },
        constant: { role: "numeric_candidate" }, reference: { role: "category" }, region: { role: "category" },
        promotion: { role: "category" }, price: { role: "measure" } },
      profile: {
        PassengerId: { rows: 100, missing: 0, min: 1, max: 100, mean: 50.5, distinct_count: 100 },
        Latitude: { rows: 100, missing: 0, min: -20, max: 20, mean: 0, distinct_count: 100 },
        constant: { rows: 100, missing: 0, min: 1, max: 1, mean: 1, distinct_count: 1 },
        reference: { rows: 100, missing: 0, distinct_count: 100 },
        region: { rows: 100, missing: 0, distinct_count: 5, value_counts: [
          { value: "A", count: 40 }, { value: "B", count: 30 }, { value: "C", count: 15 }, { value: "D", count: 10 }, { value: "E", count: 5 },
        ] },
        promotion: { rows: 100, missing: 0, distinct_count: 3, value_counts: [
          { value: "non", count: 85 }, { value: "oui", count: 13 }, { value: "Oui", count: 2 },
        ] },
        price: { rows: 100, missing: 0, min: 10, max: 150, mean: 42, distinct_count: 30 },
      },
    },
  });
  const distribution = insights.find((item) => item.type === "distribution");
  assert.match(distribution.fact, /price : min\. 10, max\. 150, étendue 140, moyenne 42/);
  assert.doesNotMatch(distribution.fact, /PassengerId|Latitude|constant/);
  assert.equal(insights.some((item) => item.type === "segments" && /reference/.test(item.fact)), false);
  assert.match(insights.find((item) => item.type === "segments" && item.title.includes("promotion")).fact, /Variantes de casse détectées/);
});

test("agent Markdown renders pipe tables as safe, aligned HTML tables", () => {
  class Node {
    constructor(tagName, text = "") {
      this.tagName = tagName.toUpperCase();
      this.children = [];
      this.style = {};
      this.className = "";
      this.value = text;
    }
    append(...nodes) { this.children.push(...nodes); }
    replaceChildren(...nodes) { this.children = nodes; this.value = ""; }
    set textContent(value) { this.value = String(value); this.children = []; }
    get textContent() { return this.value + this.children.map((node) => node.textContent).join(""); }
    querySelectorAll(tagName) {
      const wanted = tagName.toUpperCase();
      return this.children.flatMap((node) => [
        ...(node.tagName === wanted ? [node] : []),
        ...node.querySelectorAll(wanted),
      ]);
    }
  }
  const previousDocument = globalThis.document;
  globalThis.document = {
    createElement: (tag) => new Node(tag),
    createTextNode: (text) => new Node("#text", String(text)),
  };
  try {
    const root = new Node("div");
    renderMarkdown(root, [
      "### Indicateurs clés",
      "",
      "| Indicateur | Valeur |",
      "| :--- | ---: |",
      "| Total passagers | **891** |",
      "| Tarif \u0061vec \u005c\u007c séparateur | 14,5 £ |",
      "",
      "Texte <img src=x onerror=alert(1)> conservé sans interprétation HTML.",
    ].join("\n"));
    const tables = root.querySelectorAll("table");
    assert.equal(tables.length, 1);
    assert.equal(tables[0].querySelectorAll("tr").length, 3);
    assert.equal(tables[0].querySelectorAll("th")[1].style.textAlign, "right");
    assert.equal(tables[0].querySelectorAll("td")[0].textContent, "Total passagers");
    assert.equal(tables[0].querySelectorAll("td")[1].textContent, "891");
    assert.equal(tables[0].querySelectorAll("td")[2].textContent, "Tarif avec | séparateur");
    assert.equal(tables[0].querySelectorAll("td")[3].textContent, "14,5 £");
    assert.match(root.textContent, /Texte <img src=x onerror=alert\(1\)> conservé/);
    assert.equal(root.querySelectorAll("img").length, 0);
  } finally {
    if (previousDocument === undefined) delete globalThis.document;
    else globalThis.document = previousDocument;
  }
});

test("SQL validation explains how to repair a multi-statement request", () => {
  assert.throws(
    () => validateReadOnlySql("SELECT 1; SELECT 2"),
    /Regroupe les étapes dans des CTE.*utilise Python/,
  );
  assert.equal(validateReadOnlySql("WITH x AS (SELECT 1) SELECT * FROM x;"),
    "WITH x AS (SELECT 1) SELECT * FROM x");
});

test("API client announces an expired session on HTTP 401", async () => {
  const previous = {
    location: globalThis.location,
    window: globalThis.window,
    fetch: globalThis.fetch,
  };
  let dispatched = null;
  try {
    globalThis.location = { href: "http://localhost/workspace", origin: "http://localhost" };
    globalThis.window = { dispatchEvent: (event) => { dispatched = event; } };
    globalThis.fetch = async () => ({ ok: false, status: 401,
      json: async () => ({ detail: "Authentification requise." }) });
    const client = new WorkspaceApiClient({ getAccessToken: async () => "" });
    await assert.rejects(client.request("/api/projects"), /Authentification requise/);
    assert.equal(dispatched?.type, "dc:auth-required");
    assert.match(dispatched?.detail?.message || "", /session a expiré/i);
  } finally {
    for (const [key, value] of Object.entries(previous)) {
      if (value === undefined) delete globalThis[key];
      else globalThis[key] = value;
    }
  }
});

test("API client sends the complete report to its dataset version email route", async () => {
  const previous = { location: globalThis.location, fetch: globalThis.fetch };
  let requestUrl = "";
  let requestBody = null;
  try {
    globalThis.location = { href: "http://localhost/workspace", origin: "http://localhost" };
    globalThis.fetch = async (url, options) => {
      requestUrl = String(url);
      requestBody = JSON.parse(options.body);
      return { ok: true, json: async () => ({ sent: true, recipient: requestBody.recipient }) };
    };
    const client = new WorkspaceApiClient({ getAccessToken: async () => "" });
    const payload = { recipient: "jury@example.com", dataset_name: "data.csv", title: "Rapport",
      html: "<!doctype html><html>complet</html>" };
    const result = await client.sendReportEmail({ project_id: "p", dataset_id: "d", version_id: "v" }, payload);
    assert.match(requestUrl, /\/api\/projects\/p\/datasets\/d\/versions\/v\/report-email$/);
    assert.deepEqual(requestBody, payload);
    assert.equal(result.sent, true);
  } finally {
    for (const [key, value] of Object.entries(previous)) {
      if (value === undefined) delete globalThis[key];
      else globalThis[key] = value;
    }
  }
});

test("storage keys strictly isolate project, dataset, and version", () => {
  const refA = { project_id: "p1", dataset_id: "d1", version_id: "v1" };
  const refB = { project_id: "p1", dataset_id: "d1", version_id: "v2" };
  assert.notEqual(dashboardRefKey(refA), dashboardRefKey(refB));
  assert.notEqual(dashboardCacheKey(refA), dashboardCacheKey(refB));
  assert.notEqual(activeThreadKey(refA), activeThreadKey(refB));
  assert.equal(activeDatasetKey("p1"), "dc-active-dataset:p1");

  const mem = new Map();
  const fakeStorage = {
    getItem: (k) => mem.get(k) ?? null,
    setItem: (k, v) => mem.set(k, String(v)),
    removeItem: (k) => mem.delete(k),
  };
  saveActiveThreadId(refA, "thread-a", fakeStorage);
  saveActiveThreadId(refB, "thread-b", fakeStorage);
  assert.equal(loadActiveThreadId(refA, fakeStorage), "thread-a");
  assert.equal(loadActiveThreadId(refB, fakeStorage), "thread-b");
  saveActiveThreadId(refA, "", fakeStorage);
  assert.equal(loadActiveThreadId(refA, fakeStorage), "");
});

test("follow-up analyses reuse the CSV within one dataset version", async () => {
  let downloads = 0;
  const executions = [];
  const sent = [];
  const client = new BrowserExecutionClient({
    transport: { send: (message) => sent.push(JSON.parse(message)) },
    runner: { run: async (request) => { executions.push(request); return { status: "succeeded" }; } },
    sqlRunner: { run: async () => ({ status: "succeeded" }) },
    getDatasetCsv: async () => { downloads += 1; return "region,value\nNord,12\n"; },
  });
  const ref = { project_id: "p1", dataset_id: "d1", version_id: "v1" };
  await client.runLocalAnalysis({ ref, code: "result = 1" });
  await client.runLocalAnalysis({ ref, code: "result = 2" });
  assert.equal(downloads, 1);
  assert.equal(executions.length, 2);
  assert.equal(executions[0].csvText, executions[1].csvText);

  const followupCode = "result = 4";
  const codeSha = createHash("sha256").update(followupCode).digest("hex");
  await client.onMessage({ data: JSON.stringify({ type: "execution.requested", task: {
    operation_id: "op-followup",
    request: { ref, language: "python", code: followupCode, parameters: {}, filters: [] },
    code_sha256: codeSha,
  } }) });
  assert.equal(downloads, 1, "une question de suivi ne doit pas recharger le CSV");
  assert.equal(executions.length, 3);
  assert.equal(sent.at(-1).type, "execution.completed");

  const nextVersion = { ...ref, version_id: "v2" };
  await client.runLocalAnalysis({ ref: nextVersion, code: "result = 3" });
  assert.equal(downloads, 2, "une nouvelle version doit recharger sa propre source");
});

test("notebook SQL execution uses the read-only runner and cached dataset", async () => {
  let downloads = 0;
  const calls = [];
  const client = new BrowserExecutionClient({
    transport: { send: () => {} },
    runner: { run: async () => ({ status: "succeeded" }) },
    sqlRunner: { run: async (request) => { calls.push(request); return { status: "succeeded", results: { columns: ["n"], rows: [{ n: 2 }] } }; } },
    getDatasetCsv: async () => { downloads += 1; return "value\n1\n2\n"; },
  });
  const ref = { project_id: "p1", dataset_id: "d1", version_id: "v1" };
  await client.runLocalSql({ ref, code: "SELECT COUNT(*) AS n FROM dataset" });
  await client.runLocalAnalysis({ ref, code: "len(df)" });
  assert.equal(downloads, 1);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].language, "sql");
  assert.equal(calls[0].code, "SELECT COUNT(*) AS n FROM dataset");
  assert.equal(calls[0].csvText, "value\n1\n2\n");
});

test("notebook SQL results become bounded display tables without a fake index", () => {
  const table = notebookSqlResultTable({
    columns: ["category", "total"],
    rows: [{ category: "A", total: 6 }, { category: "B", total: null }],
    truncated: true,
  });
  assert.deepEqual(table.columns, ["category", "total"]);
  assert.deepEqual(table.rows, [["A", 6], ["B", null]]);
  assert.deepEqual(table.numeric_cols, [false, true]);
  assert.equal(table.show_index, false);
  assert.equal(table.truncated, true);
  assert.equal(notebookSqlResultTable({ rows: [] }), null);
});

test("read-only SQL runner imports the dataset, returns typed rows, and closes DuckDB", async () => {
  const queries = [];
  let registered = null;
  let terminated = false;
  const session = {
    registerText: async (name, csv) => { registered = { name, csv }; },
    query: async (sql) => {
      queries.push(sql);
      if (sql.includes("SELECT COUNT(*) AS n FROM _source")) return { toArray: () => [{ n: 2 }] };
      if (sql.includes("SELECT COUNT(*) AS n FROM dataset")) return { toArray: () => [{ n: 2 }] };
      if (sql.includes("AS _dc_result")) return {
        toArray: () => [{ category: "A", total: 6 }],
        schema: { fields: [{ name: "category" }, { name: "total" }] },
      };
      return {};
    },
    terminate: async () => { terminated = true; },
  };
  const runner = new SqlRunner({ createSession: async () => session });
  const result = await runner.run({
    ref: { project_id: "p1", dataset_id: "d1", version_id: "v1" },
    code: "SELECT category, SUM(value) AS total FROM dataset GROUP BY category",
    csvText: "category,value\nA,6\nB,3\n",
  });
  assert.equal(registered.name, "source.csv");
  assert.match(registered.csv, /A,6/);
  assert.equal(result.status, "succeeded");
  assert.deepEqual(result.results.rows, [{ category: "A", total: 6 }]);
  assert.deepEqual(result.results.columns, ["category", "total"]);
  assert.ok(queries.some((sql) => sql.includes("enable_external_access=false")));
  assert.equal(terminated, true);
});

test("normalizeChartSpec normalizes aliases and arrays", () => {
  const bar = normalizeChartSpec({
    type: "horizontal_bar",
    title: "Top genres",
    labels: ["Doc", "Drama"],
    values: [334, 320],
    unit: "titres",
  });
  assert.equal(bar.chart_type, "hbar");
  assert.equal(bar.points.length, 2);
  assert.equal(bar.points[0].x, "Doc");
  assert.equal(bar.points[0].y, 334);
  assert.equal(bar.unit, "titres");

  const donut = normalizeChartSpec({
    chart_type: "doughnut",
    data: [{ label: "A", value: 10 }, { label: "B", value: 20 }],
  });
  assert.equal(donut.chart_type, "donut");
  assert.equal(donut.points[1].y, 20);

  const mpl = normalizeChartSpec({
    chart_type: "seaborn",
    title: "Corrélation",
    figure_svg: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><rect width="10" height="10"/></svg>',
  });
  assert.equal(mpl.chart_type, "matplotlib");
  assert.ok(mpl.figure_svg.includes("<svg"));
});

test("dashboard_analysis infers columns and generates executable Python code", () => {
  const inspection = {
    schema: [
      { name: "region", physical_type: "string" },
      { name: "date", physical_type: "datetime" },
      { name: "montant", physical_type: "number" },
    ],
    semantic_map: {
      region: { role: "category", confidence: 0.9 },
      date: { role: "time", confidence: 0.95 },
      montant: { role: "measure", confidence: 0.95 },
    },
    profile: {
      region: { distinct_count: 4 },
      date: { distinct_count: 12 },
      montant: { distinct_count: 100 },
    },
  };
  const cols = inferDashboardColumns(inspection);
  assert.equal(cols.measure?.name, "montant");
  const config = createDashboardConfig(inspection);
  assert.equal(config.metricColumn, "montant");
  const code = buildDashboardCode(inspection, config);
  assert.ok(code.includes("kpis.append"));
  assert.ok(code.includes("plt.subplots") || code.includes("charts.append"));
  assert.ok(code.includes('"graphiques": len(plt.get_fignums())'));
  assert.ok(code.includes("montant"));
  const temporalCode = buildDashboardCode(inspection, { ...config, chartType: "line", groupColumn: "date" });
  assert.ok(temporalCode.includes("tail(28)"), "la courbe conserve plusieurs périodes récentes");
});

test("dashboard treats PassengerId as an identifier and Survived as a category", () => {
  const inspection = {
    ref: { row_count: 418 },
    schema: [
      { name: "PassengerId", physical_type: "integer" },
      { name: "Survived", physical_type: "boolean" },
    ],
    semantic_map: {
      PassengerId: { role: "identifier" },
      Survived: { role: "candidate" },
    },
    profile: {
      PassengerId: { rows: 418, missing: 0, distinct_count: 418 },
      Survived: { rows: 418, missing: 0, distinct_count: 2 },
    },
  };
  const columns = inferDashboardColumns(inspection);
  assert.equal(columns.measure, null);
  assert.deepEqual(columns.groups.map((column) => column.name), ["Survived"]);
  const config = createDashboardConfig(inspection);
  assert.equal(config.groupColumn, "Survived");
  assert.equal(config.metricKey, "count:__rows__");
});

test("buildStandaloneReportHtml escapes user text and embeds SVG, audit, and SHA-256", () => {
  const html = buildStandaloneReportHtml({
    title: "Rapport <script>alert(1)</script>",
    projectName: "Ventes",
    datasetName: "ventes.csv",
    versionId: "abcdef123456",
    sha256: "deadbeef".repeat(8),
    kpis: [{ label: "Total", value: "1 200 FCFA" }],
    automaticInsights: [{ kind: "Comparaison", title: "Écart par région",
      fact: "Nord : 90; Sud : 12", hypothesis: "L’écart reste à tester.",
      takeaway: "Contrôler les effectifs.", certainty: "Descriptif; aucun test réalisé." }],
    chartSvgs: [{ svg: '<svg viewBox="0 0 10 10"><rect width="5" height="5"/></svg>', caption: "Par région" }],
    warnings: ["3 valeurs manquantes"],
    cleaningOperations: [{ kind: "remove_exact_duplicates", rows_before: 100, rows_after: 97, detail: "3 doublons retirés" }],
    evidenceOperations: [{ language: "python", status: "succeeded", duration_ms: 42, code_sha256: "1234567890abcdef", code: "x = 1" }],
  });
  assert.ok(html.includes("&lt;script&gt;alert(1)&lt;/script&gt;"));
  assert.ok(!html.includes("<script>alert(1)</script>"));
  assert.ok(html.includes('<svg viewBox="0 0 10 10">'));
  assert.ok(html.includes("deadbeef".repeat(8)));
  assert.ok(html.includes("Suppression doublons"));
  assert.ok(html.includes("1 200 FCFA"));
  assert.ok(html.includes("Conclusions principales"));
  assert.ok(html.includes("Fait mesuré"));
  assert.ok(html.includes("Explication possible · hypothèse"));
  assert.ok(html.includes("Niveau de certitude"));
  assert.ok(html.includes("Nord : 90; Sud : 12"));
});
