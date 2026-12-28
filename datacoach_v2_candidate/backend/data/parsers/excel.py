"""Lecture bornée des classeurs XLSX/XLS vers une représentation CSV canonique."""

import csv
import io
from datetime import date, datetime, time
from pathlib import Path
from zipfile import ZipFile

MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_EXPANDED_BYTES = 200 * 1024 * 1024
MAX_ZIP_MEMBERS = 5000
MAX_ROWS = 1_000_000
MAX_COLUMNS = 500


def _text(value):
    if value is None:
        return ""
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    return str(value)


def _trim_trailing_empty(values):
    result = [_text(value).strip() for value in values]
    while result and not result[-1]:
        result.pop()
    return result


def _detect_header_row(filename: str, raw: bytes, sheet_name: str, requested: int) -> int:
    """Detect a real header near the top when the default first row is unusable."""
    if requested != 1:
        return requested
    extension = Path(filename).suffix.casefold()
    rows = []
    try:
        if extension == ".xlsx":
            from openpyxl import load_workbook
            workbook = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
            try:
                for index, values in enumerate(workbook[sheet_name].iter_rows(values_only=True), start=1):
                    if index > 30:
                        break
                    rows.append((index, _trim_trailing_empty(values)))
            finally:
                workbook.close()
        else:
            import xlrd
            workbook = xlrd.open_workbook(file_contents=raw, on_demand=True)
            try:
                sheet = workbook.sheet_by_name(sheet_name)
                rows = [(index + 1, _trim_trailing_empty([cell.value for cell in sheet.row(index)]))
                        for index in range(min(sheet.nrows, 30))]
            finally:
                workbook.release_resources()
    except Exception:
        return requested

    first = next((values for _, values in rows if values), [])
    next_nonempty = next((values for _, values in rows[1:] if values), None)
    first_is_valid = (first and len(first) <= MAX_COLUMNS and all(first)
                      and all(len(name) <= 200 for name in first)
                      and len(first) == len(set(first)))
    if first_is_valid and (next_nonempty is None or len(next_nonempty) <= len(first)):
        return requested

    for position, (index, values) in enumerate(rows):
        if not values or len(values) > MAX_COLUMNS or not all(values):
            continue
        if any(len(name) > 200 for name in values) or len(values) != len(set(values)):
            continue
        following = next((candidate for _, candidate in rows[position + 1:] if candidate), None)
        if following is not None and len(following) <= len(values):
            return index
    return requested


def list_sheet_names(filename: str, raw: bytes) -> list[str]:
    extension = Path(filename).suffix.casefold()
    if not raw or len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("Le classeur est vide ou dépasse 50 Mo.")
    if extension == ".xlsx":
        try:
            with ZipFile(io.BytesIO(raw)) as archive:
                entries = archive.infolist()
                if len(entries) > MAX_ZIP_MEMBERS or sum(entry.file_size for entry in entries) > MAX_EXPANDED_BYTES:
                    raise ValueError("Le classeur décompressé dépasse les limites autorisées.")
                # Ne pas faire confiance uniquement à entry.file_size (header ZIP spoofable)
                actual_expanded = 0
                for entry in entries:
                    if entry.is_dir():
                        continue
                    is_xml = entry.filename.casefold().endswith((".xml", ".rels"))
                    xml_head = b""
                    with archive.open(entry, "r") as member:
                        while True:
                            chunk = member.read(65536)
                            if not chunk:
                                break
                            actual_expanded += len(chunk)
                            if actual_expanded > MAX_EXPANDED_BYTES:
                                raise ValueError("Le classeur décompressé dépasse les limites autorisées.")
                            if is_xml:
                                sample = (xml_head + chunk).lower()
                                if b"<!doctype" in sample or b"<!entity" in sample:
                                    raise ValueError("Le classeur XLSX contient une déclaration XML DTD/ENTITY interdite.")
                                xml_head = chunk[-32:]
            from openpyxl import load_workbook
            workbook = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
            try:
                return list(workbook.sheetnames)
            finally:
                workbook.close()
        except Exception as exc:
            if isinstance(exc, ValueError):
                raise
            raise ValueError("Le classeur XLSX est illisible ou endommagé.") from exc
    if extension == ".xls":
        try:
            import xlrd
            workbook = xlrd.open_workbook(file_contents=raw, on_demand=True)
            try:
                return list(workbook.sheet_names())
            finally:
                workbook.release_resources()
        except Exception as exc:
            raise ValueError("Le classeur XLS est illisible ou endommagé.") from exc
    raise ValueError("Extensions Excel acceptées : XLSX et XLS.")


def canonicalize_excel(filename: str, raw: bytes, sheet_name: str | None = None,
                       header_row: int = 1) -> tuple[bytes, str, int]:
    names = list_sheet_names(filename, raw)
    if not names:
        raise ValueError("Le classeur ne contient aucune feuille.")
    if sheet_name is None:
        if len(names) != 1:
            raise ValueError("Choisis une feuille parmi : " + ", ".join(names[:30]))
        sheet_name = names[0]
    if sheet_name not in names:
        raise ValueError("La feuille sélectionnée n’existe pas dans le classeur.")
    if not 1 <= header_row <= 10_000:
        raise ValueError("La ligne d’en-tête doit être entre 1 et 10 000.")
    header_row = _detect_header_row(filename, raw, sheet_name, header_row)

    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    extension = Path(filename).suffix.casefold()
    try:
        if extension == ".xlsx":
            from openpyxl import load_workbook
            workbook = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
            try:
                sheet = workbook[sheet_name]
                if sheet.max_column and sheet.max_column > MAX_COLUMNS:
                    raise ValueError("La feuille dépasse la limite de 500 colonnes.")
                row_count = 0
                for row_index, values in enumerate(sheet.iter_rows(values_only=True), start=1):
                    if row_index < header_row:
                        continue
                    row = [_text(value) for value in values]
                    if row_count == 0:
                        if len(row) > MAX_COLUMNS:
                            raise ValueError("La feuille dépasse la limite de 500 colonnes.")
                        writer.writerow(row)
                    else:
                        if not any(value.strip() for value in row):
                            continue
                        if row_count > MAX_ROWS:
                            raise ValueError("La feuille dépasse la limite d’un million de lignes.")
                        writer.writerow(row)
                    row_count += 1
            finally:
                workbook.close()
        else:
            import xlrd
            workbook = xlrd.open_workbook(file_contents=raw, on_demand=True)
            try:
                sheet = workbook.sheet_by_name(sheet_name)
                if sheet.ncols > MAX_COLUMNS:
                    raise ValueError("La feuille dépasse la limite de 500 colonnes.")
                if sheet.nrows == 0:
                    raise ValueError("La feuille Excel est vide.")
                for row_index in range(header_row - 1, sheet.nrows):
                    if row_index - (header_row - 1) > MAX_ROWS:
                        raise ValueError("La feuille dépasse la limite d’un million de lignes.")
                    row = []
                    for cell in sheet.row(row_index):
                        value = cell.value
                        if cell.ctype == xlrd.XL_CELL_DATE:
                            value = xlrd.xldate_as_datetime(value, workbook.datemode)
                        row.append(_text(value))
                    if row_index > header_row - 1 and not any(value.strip() for value in row):
                        continue
                    writer.writerow(row)
            finally:
                workbook.release_resources()
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Impossible de lire la feuille Excel sélectionnée.") from exc

    canonical = output.getvalue().encode("utf-8")
    if not canonical:
        raise ValueError("La feuille Excel ne contient pas de ligne d’en-tête à la position choisie.")
    if len(canonical) > MAX_UPLOAD_BYTES:
        raise ValueError("La feuille normalisée dépasse 50 Mo.")
    return canonical, sheet_name, header_row
