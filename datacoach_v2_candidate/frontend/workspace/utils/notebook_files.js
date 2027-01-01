const FILE_EXTENSIONS = Object.freeze({ python: ".py", sql: ".sql", text: ".md", result: ".result" });

export function notebookFileName(cell) {
  const raw = String(cell?.title || "").trim() || "sans-titre";
  const extension = FILE_EXTENSIONS[cell?.cell_type] || ".txt";
  return raw.toLowerCase().endsWith(extension) ? raw : `${raw}${extension}`;
}

export function uniqueNotebookFileName(cells, cellType) {
  const extension = FILE_EXTENSIONS[cellType] || ".txt";
  const base = cellType === "python" ? "analyse" : cellType === "sql" ? "requete" : cellType === "text" ? "notes" : "resultat";
  const used = new Set((Array.isArray(cells) ? cells : []).map((cell) => notebookFileName(cell).toLocaleLowerCase("fr-FR")));
  let candidate = `${base}${extension}`;
  for (let index = 2; used.has(candidate.toLocaleLowerCase("fr-FR")); index += 1) candidate = `${base}-${index}${extension}`;
  return candidate;
}
