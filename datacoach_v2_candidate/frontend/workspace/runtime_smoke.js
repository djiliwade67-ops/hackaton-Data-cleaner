import { DuckDbWasmSessionFactory } from "../execution/duckdb_wasm_session.js";
import { PyodideRunner } from "../execution/pyodide_runner.js?v=20261226-1";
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
    matplotlib_seaborn: "passed", rendered_svg: true };
  output.textContent = JSON.stringify(report, null, 2);
  document.title = "PASS — runtimes WASM locaux";
} catch (error) {
  const report = { status: "failed", error: String(error?.message || error) };
  output.textContent = JSON.stringify(report, null, 2);
  document.title = "FAIL — runtimes WASM locaux";
}
