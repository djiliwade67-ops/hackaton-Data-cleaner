export function notebookReportHasContent(cells, claims) {
  return (Array.isArray(cells) && cells.length > 0)
    || (Array.isArray(claims) && claims.length > 0);
}
