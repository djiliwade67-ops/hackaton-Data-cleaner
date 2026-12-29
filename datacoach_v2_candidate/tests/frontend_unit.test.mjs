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
import { inferDashboardColumns, createDashboardConfig, buildDashboardCode } from "../frontend/workspace/dashboard_analysis.js";
import { buildStandaloneReportHtml } from "../frontend/workspace/utils/report_export.js";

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
});
