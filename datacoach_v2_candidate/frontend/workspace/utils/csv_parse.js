/** CSV parsing and formatting helpers for browser workspace views. */
export function parseCsvText(source) {
  const rows = [];
  let row = [];
  let field = "";
  let quoted = false;
  const textSource = source && source.charCodeAt(0) === 0xfeff ? source.slice(1) : String(source || "");
  for (let index = 0; index < textSource.length; index++) {
    const char = textSource[index];
    if (quoted) {
      if (char === '"' && textSource[index + 1] === '"') { field += '"'; index++; }
      else if (char === '"') quoted = false;
      else field += char;
    } else if (char === '"' && field === "") {
      quoted = true;
    } else if (char === ",") {
      row.push(field);
      field = "";
    } else if (char === "\n" || char === "\r") {
      if (char === "\r" && textSource[index + 1] === "\n") index++;
      row.push(field);
      field = "";
      if (row.some((value) => value !== "")) rows.push(row);
      row = [];
    } else {
      field += char;
    }
  }
  if (field || row.length) { row.push(field); rows.push(row); }
  const headers = rows.shift() || [];
  return {
    headers,
    rows: rows.map((values) => Object.fromEntries(headers.map((name, column) => [name, values[column] ?? ""]))),
  };
}

export function formatReadingNumber(value) {
  return new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 2 }).format(Number(value));
}

export function getDatasetType(name) {
  const ext = String(name || "csv").split(".").pop().toLowerCase();
  if (ext === "jsonl" || ext === "ndjson") return "JSONL";
  if (ext === "sqlite" || ext === "sqlite3" || ext === "db") return "SQLITE";
  if (ext === "parquet") return "PARQUET";
  if (ext === "jpeg") return "JPEG";
  if (ext === "webp") return "WEBP";
  return ext.slice(0, 6).toUpperCase();
}
