export function notebookSqlResultTable(results) {
  const columns = Array.isArray(results?.columns) ? results.columns.map(String) : null;
  const rows = Array.isArray(results?.rows) ? results.rows : null;
  if (!columns || !rows) return null;
  const normalizedRows = rows.map((row) => columns.map((column, index) => (
    Array.isArray(row) ? (row[index] ?? null) : (row?.[column] ?? null)
  )));
  return {
    columns,
    rows: normalizedRows,
    numeric_cols: columns.map((_, index) => normalizedRows.some((row) => typeof row[index] === "number")),
    show_index: false,
    total_rows: normalizedRows.length,
    total_cols: columns.length,
    truncated: Boolean(results.truncated),
  };
}
