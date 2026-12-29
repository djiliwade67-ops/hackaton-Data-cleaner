import { DuckDbWasmSessionFactory } from "../execution/duckdb_wasm_session.js";
import { PyodideRunner } from "../execution/pyodide_runner.js?v=20261229-agentfix";
import { SqlRunner } from "../execution/sql_runner.js";
import { renderChart } from "../visualization/chart_renderer.js";

const output = document.querySelector("#runtime-status");
const csvText = "region,value\nNorth,10\nSouth,20\n";
const ref = { project_id: "runtime-smoke", dataset_id: "synthetic", version_id: "v1" };

try {
  const python = await new PyodideRunner({ timeoutMs: 60_000 }).run({
    operation_id: "runtime-smoke-python", ref, code: "result = {'mean': float(df['value'].mean())}",
    csvText,
  });
  if (python.status !== "succeeded" || python.results?.mean !== 15) {
    throw new Error(`Pyodide: ${python.error?.message || JSON.stringify(python.results)}`);
  }

  const regression = await new PyodideRunner({ timeoutMs: 60_000 }).run({
    operation_id: "runtime-smoke-correlation-dates", ref,
    code: "import numpy as np\nimport matplotlib.pyplot as plt\nimport seaborn as sns\ncorr = df[[\"value\", \"other\", \"third\"]].corr()\ncorr_small = corr[:8, :8]\nmask = np.triu(np.ones_like(corr_small, dtype=bool))\ndates = pd.to_datetime(df[\"date\"], format=\"mixed\", dayfirst=True, errors=\"coerce\")\nfig, ax = plt.subplots()\nsns.heatmap(corr_small, mask=mask, annot=True, ax=ax)\nax.set_title(\"Corrélations\")\nplt.tight_layout()\nresult = {\"dates\": int(dates.notna().sum()), \"corr_columns\": int(len(corr_small.columns))}",
    csvText: "date,value,other,third\n14/01/2026,10,1,5\n2026-01-15,20,2,4\n15/01/2026,30,3,3\n",
  });
  if (regression.status !== "succeeded" || regression.results?.dates !== 3
      || regression.results?.corr_columns !== 3 || !regression.warnings?.some((warning) => warning.includes("corrélation"))) {
    throw new Error(`Correction corrélation/dates: ${regression.error?.message || JSON.stringify(regression.results)}`);
  }

  const filtered = await new PyodideRunner({ timeoutMs: 60_000 }).run({
    operation_id: "runtime-smoke-structured-filters", ref,
    code: "result = {'rows': int(len(df)), 'mean': float(df['price'].mean()) if len(df) else 0}",
    csvText: "commodity,unit,currency,price\nMillet,KG,XOF,10\nMillet,KG,XOF,20\nRice,KG,XOF,100\nMillet,bag,XOF,40\n",
    filters: [
      { column: "commodity", operator: "contains", value: "Millet" },
      { column: "unit", operator: "eq", value: "KG" },
      { column: "currency", operator: "eq", value: "XOF" },
    ],
  });
  if (filtered.status !== "succeeded" || filtered.results?.rows !== 2 || filtered.results?.mean !== 15) {
    throw new Error(`Filtres structurés: ${filtered.error?.message || JSON.stringify(filtered.results)}`);
  }

  const plot = await new PyodideRunner({ timeoutMs: 60_000 }).run({
    operation_id: "runtime-smoke-matplotlib-seaborn", ref,
    code: "import matplotlib.pyplot as plt\nimport seaborn as sns\nfig, ax = plt.subplots()\nsns.barplot(data=df, x='region', y='value', ax=ax)\nax.set_title('Test Seaborn')\nax.set_xlabel('Région')\nax.set_ylabel('Valeur')\nresult = {'rows': len(df)}",
    csvText,
  });
  const figure = plot.charts?.find((chart) => chart.chart_type === "matplotlib" && chart.figure_svg);
  if (plot.status !== "succeeded" || plot.results?.rows !== 2 || !figure?.figure_svg?.includes("<svg")) {
    throw new Error(`Matplotlib/Seaborn: ${plot.error?.message || "figure SVG absente"}`);
  }
  renderChart(document.querySelector("#plot-smoke"), figure);
  if (!document.querySelector("#plot-smoke svg.dc-chart--matplotlib")) {
    throw new Error("Le renderer SVG n’a pas affiché la figure Matplotlib.");
  }

  const sql = await new SqlRunner({
    timeoutMs: 45_000,
    createSession: () => new DuckDbWasmSessionFactory().createSession(),
  }).run({ operation_id: "runtime-smoke-sql", ref,
    code: "SELECT AVG(value) AS mean FROM dataset", csvText });
  const sqlMean = sql.results?.rows?.[0]?.mean;
  if (sql.status !== "succeeded" || Number(sqlMean) !== 15) {
    throw new Error(`DuckDB-WASM: ${sql.error?.message || JSON.stringify(sql.results)}`);
  }

  const report = { status: "passed", python_mean: python.results.mean, sql_mean: Number(sqlMean),
    matplotlib_seaborn: "passed", correlation_slice_repair: "passed", mixed_dates: regression.results.dates,
    structured_filters: filtered.results.rows, rendered_svg: true };
  output.textContent = JSON.stringify(report, null, 2);
  document.title = "PASS — runtimes WASM locaux";
} catch (error) {
  const report = { status: "failed", error: String(error?.message || error) };
  output.textContent = JSON.stringify(report, null, 2);
  document.title = "FAIL — runtimes WASM locaux";
}
