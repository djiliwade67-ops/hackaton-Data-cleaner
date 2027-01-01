/** Requêtes SQL en lecture seule dans un worker DuckDB-WASM dédié. */
const DENIED = /\b(?:attach|detach|install|load|copy|export|import|pragma|call|create|alter|drop|delete|insert|update|merge|vacuum|checkpoint|set|reset|read_csv|read_csv_auto|read_parquet|read_json|read_json_auto|read_blob|read_text|parquet_scan|sqlite_scan|postgres_scan|mysql_scan|httpfs|http_get|glob|query_table)\b/i;

function maskSqlStringsAndComments(sql) {
  let out = "", i = 0, quote = null;
  while (i < sql.length) {
    const c = sql[i], next = sql[i + 1];
    if (!quote && c === "-" && next === "-") {
      while (i < sql.length && sql[i] !== "\n") { out += " "; i += 1; }
      continue;
    }
    if (!quote && c === "/" && next === "*") {
      out += "  "; i += 2;
      while (i < sql.length && !(sql[i] === "*" && sql[i + 1] === "/")) { out += " "; i += 1; }
      if (i < sql.length) { out += "  "; i += 2; }
      continue;
    }
    if (quote) {
      out += " ";
      if (c === quote && next === quote) { out += " "; i += 2; continue; }
      if (c === quote) quote = null;
      i += 1;
      continue;
    }
    if (c === "'" || c === '"' || c === "`") { quote = c; out += " "; i += 1; continue; }
    out += c; i += 1;
  }
  if (quote) throw new Error("Chaîne SQL ou identifiant non terminé.");
  return out;
}

export function validateReadOnlySql(source) {
  if (typeof source !== "string" || !source.trim() || source.length > 50_000) {
    throw new TypeError("Requête SQL vide ou trop volumineuse.");
  }
  const masked = maskSqlStringsAndComments(source).trim();
  const withoutFinalSemicolon = masked.replace(/;\s*$/, "");
  if (!/^\s*(?:select|with)\b/i.test(withoutFinalSemicolon)
      || withoutFinalSemicolon.includes(";")) {
    throw new Error("Une seule requête SELECT ou WITH est autorisée. Regroupe les étapes dans des CTE; pour une analyse en plusieurs étapes ou un graphique, utilise Python.");
  }
  if (DENIED.test(masked)) throw new Error("Instruction ou fonction SQL non autorisée.");
  if (/\bfrom\s*['"`]/i.test(source)) throw new Error("La lecture de fichiers directs est interdite.");
  return source.trim().replace(/;\s*$/, "");
}

function sqlIdentifier(value) {
  return `"${String(value).replaceAll('"', '""')}"`;
}

function sqlLiteral(value) {
  if (value === null) return "NULL";
  if (typeof value === "boolean") return value ? "TRUE" : "FALSE";
  if (typeof value === "number" && Number.isFinite(value)) return String(value);
  if (typeof value === "string") return `'${value.slice(0, 500).replaceAll("'", "''")}'`;
  throw new TypeError("Valeur de filtre invalide.");
}

function filterPredicate(filter) {
  const col = sqlIdentifier(filter.column);
  const value = filter.value;
  switch (filter.operator) {
    case "eq": return value === null ? `${col} IS NULL` : `${col} = ${sqlLiteral(value)}`;
    case "ne": return value === null ? `${col} IS NOT NULL` : `${col} <> ${sqlLiteral(value)}`;
    case "gt": return `${col} > ${sqlLiteral(value)}`;
    case "gte": return `${col} >= ${sqlLiteral(value)}`;
    case "lt": return `${col} < ${sqlLiteral(value)}`;
    case "lte": return `${col} <= ${sqlLiteral(value)}`;
    case "in":
    case "not_in":
      if (!Array.isArray(value) || value.length > 100) throw new TypeError("Liste de filtre invalide.");
      if (!value.length) return filter.operator === "in" ? "FALSE" : "TRUE";
      return `${col} ${filter.operator === "not_in" ? "NOT IN" : "IN"} (${value.map(sqlLiteral).join(",")})`;
    case "contains":
      if (typeof value !== "string") throw new TypeError("Le filtre contains attend un texte.");
      return `contains(lower(CAST(${col} AS VARCHAR)), lower(${sqlLiteral(value)}))`;
    default: throw new TypeError("Opérateur SQL de filtre inconnu.");
  }
}

function toJsonRows(table, maxRows) {
  const all = table.toArray();
  const rows = all.slice(0, maxRows).map((row) => {
    const value = typeof row.toJSON === "function" ? row.toJSON() : row;
    return Object.fromEntries(Object.entries(value).slice(0, 100).map(([key, v]) => {
      if (typeof v === "bigint") return [key, v.toString()];
      if (v instanceof Date) return [key, v.toISOString()];
      if (typeof v === "number" && !Number.isFinite(v)) return [key, null];
      return [key, v];
    }));
  });
  return { rows, truncated: all.length > maxRows || table.schema.fields.length > 100,
           columns: table.schema.fields.slice(0, 100).map((f) => f.name) };
}

export class SqlRunner {
  constructor({ createSession, timeoutMs = 20_000, maxDatasetBytes = 50 * 1024 * 1024,
                maxOutputBytes = 1_000_000, maxRows = 500 }) {
    if (typeof createSession !== "function") throw new TypeError("Une fabrique DuckDB-WASM est requise.");
    this.createSession = createSession;
    this.timeoutMs = timeoutMs;
    this.maxDatasetBytes = maxDatasetBytes;
    this.maxOutputBytes = maxOutputBytes;
    this.maxRows = maxRows;
  }

  async run({ operation_id, ref, language = "sql", code, csvText, parameters = {},
              filters = [], timeoutMs = this.timeoutMs }) {
    if (language !== "sql") throw new TypeError("SqlRunner attend SQL.");
    if (!ref?.project_id || !ref?.dataset_id || !ref?.version_id) throw new TypeError("Référence dataset/version requise.");
    const query = validateReadOnlySql(code);
    if (typeof csvText !== "string" || new TextEncoder().encode(csvText).byteLength > this.maxDatasetBytes) {
      throw new RangeError("Dataset trop volumineux pour DuckDB-WASM.");
    }
    if (!Array.isArray(filters) || filters.length > 8) throw new TypeError("Filtres invalides.");
    if (parameters && Object.keys(parameters).length) {
      throw new TypeError("Paramètres SQL nommés non pris en charge; utilisez des filtres structurés.");
    }
    const id = operation_id || crypto.randomUUID();
    const started = performance.now();
    const codeBytes = new TextEncoder().encode(code);
    const digest = await crypto.subtle.digest("SHA-256", codeBytes);
    const codeSha256 = [...new Uint8Array(digest)].map((x) => x.toString(16).padStart(2, "0")).join("");
    let session;
    let timer;
    let expired = false;
    try {
      const runQuery = async () => {
        session = await this.createSession();
        if (expired) {
          await session.terminate();
          session = null;
          throw new Error("Délai SQL maximal dépassé.");
        }
        await session.registerText("source.csv", csvText);
        await session.query("SET threads=1");
        await session.query("SET memory_limit='512MB'");
        await session.query("CREATE TEMP TABLE _source AS SELECT * FROM read_csv_auto('source.csv', header=true)");
        const conditions = filters.map(filterPredicate);
        const where = conditions.length ? ` WHERE ${conditions.join(" AND ")}` : "";
        await session.query(`CREATE TEMP TABLE dataset AS SELECT * FROM _source${where}`);
        const before = await session.query("SELECT COUNT(*) AS n FROM _source");
        const after = await session.query("SELECT COUNT(*) AS n FROM dataset");
        await session.query("DROP TABLE _source");
        // Réduit les capacités SQL après l’import fiable du fichier local.
        await session.query("SET enable_external_access=false");
        const table = await session.query(`SELECT * FROM (\n${query}\n) AS _dc_result LIMIT ${this.maxRows + 1}`);
        const result = toJsonRows(table, this.maxRows);
        const output = JSON.stringify(result);
        if (new TextEncoder().encode(output).byteLength > this.maxOutputBytes) {
          throw new RangeError("La sortie SQL dépasse la taille autorisée.");
        }
        return { result,
          exclusions: [{ rows_before: Number(before.toArray()[0].n),
                         rows_after: Number(after.toArray()[0].n),
                         rows_excluded: Number(before.toArray()[0].n) - Number(after.toArray()[0].n) }],
        };
      };
      const timeout = new Promise((_, reject) => {
        timer = setTimeout(() => {
          expired = true;
          reject(new Error("Délai SQL maximal dépassé."));
        }, Math.min(timeoutMs, 60_000));
      });
      const { result, exclusions } = await Promise.race([runQuery(), timeout]);
      return { operation_id: id, ref, language: "sql", status: "succeeded", code, code_sha256: codeSha256,
        parameters, filters, units: {}, exclusions, results: result, charts: [], kpis: [], warnings: [],
        duration_ms: Math.max(0, Math.round(performance.now() - started)),
        resources: { wasm_memory_limit_bytes: 512 * 1024 * 1024,
                     dataset_input_limit_bytes: this.maxDatasetBytes,
                     output_limit_bytes: this.maxOutputBytes } };
    } catch (error) {
      return { operation_id: id, ref, language: "sql", status: "failed", code, code_sha256: codeSha256,
        parameters, filters, units: {}, exclusions: [], results: null, charts: [], kpis: [], warnings: [],
        duration_ms: Math.max(0, Math.round(performance.now() - started)), resources: {},
        error: { code: "sql_execution_error", message: String(error?.message || error).slice(0, 300) } };
    } finally {
      clearTimeout(timer);
      if (session) {
        try { await session.terminate(); } catch { /* Conserver le résultat initial ou l’erreur SQL. */ }
      }
    }
  }
}
