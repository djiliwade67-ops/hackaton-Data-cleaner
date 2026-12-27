/* Worker Pyodide local; seules des bibliothèques numériques connues sont importables. */
let pyodide;

const SAFE_BUILTINS = [
  "abs", "all", "any", "bool", "dict", "enumerate", "float", "int", "len",
  "list", "max", "min", "range", "round", "set", "sorted", "str", "sum",
  "tuple", "zip", "print", "map", "filter", "Exception", "ValueError", "TypeError", "__import__",
];

const POLICY = String.raw`
import ast
import builtins
import contextlib
import io
import json
import math
import pandas as pd
import numpy as np
from scipy import stats
import matplotlib
matplotlib.use("svg")
import matplotlib.pyplot as plt
import seaborn as sns

SAFE_NAMES = ${JSON.stringify(SAFE_BUILTINS)}
SAFE_ATTRS = set("DataFrame Series columns index shape dtype dtypes name dt str year month day iloc loc copy to_string to_numeric drop_duplicates select_dtypes apply groupby agg aggregate mean median sum min max count std var quantile describe info value_counts sort_values sort_index reset_index rename drop dropna fillna astype nunique isna isnull notna notnull corr rank head tail pivot_table crosstab tolist to_dict to_frame round abs clip between isin contains duplicated unique first last size items keys values append extend update set_index to_datetime date_range concat merge assign replace strip lower upper cut qcut nan inf pi sqrt log exp array arange where corrcoef percentile isnan isfinite ttest_ind ttest_rel mannwhitneyu chi2_contingency pearsonr spearmanr kendalltau normaltest shapiro f_oneway kruskal sem".split())
BLOCKED_ATTRS = {"read_csv", "read_table", "read_json", "read_parquet", "read_pickle", "read_excel",
                 "read_sql", "read_html", "read_fwf", "to_csv", "to_json", "to_parquet",
                 "to_pickle", "to_excel", "to_sql", "to_hdf", "to_feather", "to_stata",
                 "eval", "query", "pipe", "savefig", "show", "connect", "urlopen"}
PLOT_MODULE_ATTRS = {
    "plt": set("subplots subplot figure close clf cla gca gcf get_fignums title suptitle xlabel ylabel xlim ylim xticks yticks legend grid tight_layout subplots_adjust margins axhline axvline text annotate show rc_context".split()),
    "sns": set("barplot countplot boxplot violinplot stripplot swarmplot histplot kdeplot ecdfplot scatterplot lineplot heatmap pairplot jointplot displot relplot catplot lmplot regplot set_theme set_style set_context color_palette cubehelix_palette diverging_palette despine".split()),
}
AXIS_ATTRS = set("plot plot_date scatter bar barh bar_label hist hist2d hexbin boxplot violinplot pie fill fill_between step stairs imshow matshow pcolormesh contour contourf errorbar annotate text set_title get_title set_xlabel get_xlabel set_ylabel get_ylabel set_xlim get_xlim set_ylim get_ylim set_xticks set_yticks set_xticklabels set_yticklabels get_xticks get_yticks get_xticklabels get_yticklabels invert_yaxis invert_xaxis tick_params legend get_legend grid axhline axvline margins twinx set set_facecolor set_axisbelow spines set_visible patches containers get_width get_height get_x get_y get_text set_text set_alpha set_color set_edgecolor set_linewidth set_fontsize set_rotation set_ha set_va".split())
BLOCKED_NAMES = {"open", "eval", "exec", "compile", "__import__", "getattr", "setattr", "delattr", "globals", "locals", "vars", "dir", "input", "help", "breakpoint", "memoryview", "object", "type", "super", "classmethod", "staticmethod", "property"}

class Guard(ast.NodeVisitor):
    allowed = (ast.Module, ast.Expr, ast.Assign, ast.AnnAssign, ast.Name, ast.Load,
               ast.Store, ast.Constant, ast.Subscript, ast.Slice, ast.Tuple, ast.List,
               ast.Dict, ast.Set, ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare,
               ast.IfExp, ast.Call, ast.Attribute, ast.keyword, ast.ListComp,
               ast.SetComp, ast.DictComp, ast.comprehension, ast.GeneratorExp,
               ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow,
               ast.BitAnd, ast.BitOr, ast.Invert,
               ast.USub, ast.UAdd, ast.Not, ast.And, ast.Or, ast.Eq, ast.NotEq,
               ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.In, ast.NotIn, ast.Load,
               ast.If, ast.Pass, ast.Import, ast.ImportFrom, ast.alias,
               ast.For, ast.While, ast.FunctionDef, ast.arguments, ast.arg,
               ast.Return, ast.AugAssign, ast.Break, ast.Continue, ast.Lambda,
               ast.JoinedStr, ast.FormattedValue)
    def generic_visit(self, node):
        if not isinstance(node, self.allowed):
            raise ValueError("Construction Python non autorisée : " + type(node).__name__)
        super().generic_visit(node)
    def visit_Name(self, node):
        if node.id.startswith("_") or node.id in BLOCKED_NAMES:
            raise ValueError("Nom Python non autorisé.")
    def visit_Attribute(self, node):
        if node.attr.startswith("_") or node.attr in BLOCKED_ATTRS:
            raise ValueError("Accès interne Python non autorisé.")
        if isinstance(node.value, ast.Name) and node.value.id in {"pd", "np", "stats"}:
            if node.attr not in SAFE_ATTRS:
                raise ValueError("Fonction de bibliothèque non autorisée.")
        if isinstance(node.value, ast.Name) and node.value.id in PLOT_MODULE_ATTRS:
            if node.attr not in PLOT_MODULE_ATTRS[node.value.id]:
                raise ValueError("Fonction de visualisation non autorisée : " + node.value.id + "." + node.attr)
        if node.attr in {"savefig", "get_figure", "get_canvas", "canvas", "figure"}:
            raise ValueError("Accès interne de visualisation non autorisé.")
        if isinstance(node.value, ast.Name) and node.value.id not in {"pd", "np", "stats", "plt", "sns"}:
            if node.attr not in AXIS_ATTRS and node.attr not in SAFE_ATTRS:
                raise ValueError("Méthode Python non autorisée : " + node.attr)
        self.generic_visit(node)
    def visit_Import(self, node):
        if any(alias.name not in {"pandas", "numpy", "matplotlib.pyplot", "seaborn"} for alias in node.names):
            raise ValueError("Import refusé. Utilise pandas, numpy, scipy.stats, matplotlib.pyplot ou seaborn.")
    def visit_ImportFrom(self, node):
        valid = node.level == 0 and ((node.module == "scipy" and all(alias.name == "stats" for alias in node.names))
                or (node.module == "matplotlib" and all(alias.name == "pyplot" for alias in node.names)))
        if not valid:
            raise ValueError("Import refusé. Utilise pandas, numpy, scipy.stats, matplotlib.pyplot ou seaborn.")

def parse_csv(csv_text):
    return pd.read_csv(io.StringIO(csv_text))

def apply_filters(frame, filters):
    before = len(frame)
    applied = []
    allowed = {"eq", "ne", "gt", "gte", "lt", "lte", "in", "not_in", "contains"}
    for f in filters:
        col, op, value = f.get("column"), f.get("operator"), f.get("value")
        if col not in frame.columns or op not in allowed:
            raise ValueError("Colonne ou opérateur de filtre invalide.")
        s = frame[col]
        if op in {"eq", "ne", "in", "not_in"} and isinstance(value, str):
            if pd.api.types.is_numeric_dtype(s):
                try: value = float(value.replace(" ", "").replace(",", "."))
                except ValueError: pass
            elif pd.api.types.is_bool_dtype(s):
                normalized = value.strip().casefold()
                if normalized in {"true", "yes", "1"}: value = True
                elif normalized in {"false", "no", "0"}: value = False
        if op == "eq": mask = s == value
        elif op == "ne": mask = s != value
        elif op == "gt": mask = s > value
        elif op == "gte": mask = s >= value
        elif op == "lt": mask = s < value
        elif op == "lte": mask = s <= value
        elif op == "in":
            if not isinstance(value, list) or len(value) > 100: raise ValueError("Filtre liste trop volumineux.")
            mask = s.isin(value)
        elif op == "not_in":
            if not isinstance(value, list) or len(value) > 100: raise ValueError("Filtre liste trop volumineux.")
            mask = ~s.isin(value)
        else: mask = s.astype("string").str.contains(str(value)[:120], regex=False, case=False, na=False)
        frame = frame.loc[mask.fillna(False)]
        applied.append({"column": col, "operator": op, "value": value})
    return frame, applied, {"rows_before": int(before), "rows_after": int(len(frame)),
                            "rows_excluded": int(before - len(frame))}

def json_default(value):
    if value is None or isinstance(value, (str, bool, int)): return value
    if isinstance(value, float): return value if math.isfinite(value) else None
    if hasattr(value, "isoformat"): return value.isoformat()
    if hasattr(value, "item"): return value.item()
    try:
        missing = pd.isna(value)
        if isinstance(missing, (bool, np.bool_)) and missing: return None
    except (TypeError, ValueError):
        pass
    return str(value)[:500]

def bounded(value):
    if isinstance(value, pd.DataFrame):
        return {"columns": [str(c)[:120] for c in value.columns[:100]],
                "rows": [[json_default(v) for v in row] for row in
                         value.iloc[:500, :100].itertuples(index=False, name=None)],
                "truncated": len(value) > 500 or len(value.columns) > 100}
    if isinstance(value, pd.Series): return bounded(value.to_frame())
    if isinstance(value, dict): return {str(k)[:120]: bounded(v) for k, v in list(value.items())[:200]}
    if isinstance(value, (list, tuple)): return [bounded(v) for v in value[:500]]
    return json_default(value)

def execute(code, csv_text, params, filters):
    tree = ast.parse(code, mode="exec")
    Guard().visit(tree)
    df, applied, exclusion = apply_filters(parse_csv(csv_text), filters)
    safe = {name: getattr(builtins, name) for name in SAFE_NAMES}
    printed = []
    def capture_print(*values, **options):
        separator = str(options.get("sep", " "))
        ending = str(options.get("end", "\n"))
        printed.append(separator.join(str(value) for value in values) + ending)
    safe["print"] = capture_print
    scope = {"__builtins__": safe, "pd": pd, "np": np, "stats": stats, "plt": plt, "sns": sns,
             "df": df, "params": params, "result": None, "charts": [], "kpis": []}
    plt.close("all")
    sns.set_theme(style="whitegrid", palette=["#3B6E7D", "#634EE0", "#4A6B38", "#7D5B1B", "#A64444", "#636368"])
    output_buffer = io.StringIO()
    with contextlib.redirect_stdout(output_buffer):
        exec(compile(tree, "<analysis>", "exec"), scope, scope)
    figure_charts = []
    warnings = []
    for number in plt.get_fignums()[:8]:
        figure = plt.figure(number)
        buffer = io.BytesIO()
        figure.savefig(buffer, format="svg", bbox_inches="tight")
        svg = buffer.getvalue().decode("utf-8", errors="replace")
        title = figure.axes[0].get_title() if figure.axes else "Graphique Python"
        if len(svg) <= 1_200_000:
            figure_charts.append({"chart_type": "matplotlib", "title": title or "Graphique Python",
                                  "points": [], "figure_svg": svg})
        else:
            warnings.append(f"Graphique ignoré car trop volumineux ({len(svg)} octets) : {title or 'Graphique Python'}")
    plt.close("all")
    raw_result = scope.get("result")
    printed_output = ("".join(printed) + output_buffer.getvalue())[:12_000]
    if raw_result is None and printed_output:
        raw_result = {"output": printed_output}
    elif isinstance(raw_result, dict) and printed_output:
        raw_result = {**raw_result, "output": printed_output}
    result = json.loads(json.dumps(bounded(raw_result), default=json_default))
    charts = json.loads(json.dumps(bounded(scope.get("charts", []))[:8], default=json_default))
    charts.extend(figure_charts)
    kpis = json.loads(json.dumps(bounded(scope.get("kpis", []))[:8], default=json_default))
    return {"status": "succeeded", "results": result, "charts": charts, "kpis": kpis,
            "filters": applied, "exclusions": [exclusion], "warnings": warnings}

def execute_safely(code, csv_text, params, filters):
    try:
        return json.dumps(execute(code, csv_text, params, filters), default=json_default)
    except Exception as error:
        return json.dumps({"status": "failed", "results": None, "charts": [], "kpis": [],
            "filters": filters, "exclusions": [], "warnings": [],
            "error": {"code": "python_execution_error",
                      "message": (type(error).__name__ + ": " + str(error))[:300]}})
`;

self.onmessage = async ({ data }) => {
  try {
    if (data.type === "init") {
      const base = new URL(data.pyodideBaseUrl, self.location.href).href.replace(/\/$/, "") + "/";
      self.postMessage({ type: "progress", stage: "import" });
      const { loadPyodide } = await import(base + "pyodide.mjs");
      self.postMessage({ type: "progress", stage: "runtime" });
      pyodide = await loadPyodide({ indexURL: base,
        lockFileURL: base + "pyodide-lock-datacoach.json?v=20261226-5",
        maxMemoryBytes: data.maxMemoryBytes });
      self.postMessage({ type: "progress", stage: "packages" });
      await pyodide.loadPackage(["numpy", "pandas", "scipy", "matplotlib", "seaborn"]);
      pyodide.runPython(POLICY);
      self.postMessage({ type: "progress", stage: "ready" });
      self.postMessage({ type: "ready" });
      return;
    }
    if (data.type !== "execute" || !pyodide) return;
    if (data.csvText.length > 50 * 1024 * 1024 || data.filters.length > 8) {
      throw new Error("Limite de dataset ou de filtres dépassée.");
    }
    pyodide.globals.set("analysis_code", data.code);
    pyodide.globals.set("analysis_csv", data.csvText);
    pyodide.globals.set("analysis_params_json", JSON.stringify(data.parameters || {}));
    pyodide.globals.set("analysis_filters_json", JSON.stringify(data.filters || []));
    const raw = pyodide.runPython(`execute_safely(analysis_code, analysis_csv, json.loads(analysis_params_json), json.loads(analysis_filters_json))`);
    const result = JSON.parse(raw);
    if (new TextEncoder().encode(JSON.stringify(result)).byteLength > data.maxOutputBytes) {
      throw new Error("La sortie dépasse la taille autorisée.");
    }
    self.postMessage({ type: "result", ...result });
  } catch (error) {
    const details = String(error?.message || error).split("\n").map((line) => line.trim()).filter(Boolean);
    self.postMessage({ type: "result", status: "failed", results: null, charts: [], kpis: [],
      filters: [], exclusions: [], warnings: [],
      error: { code: "execution_error", message: (details.at(-1) || "Échec du calcul Python.").slice(0, 300) } });
  }
};
