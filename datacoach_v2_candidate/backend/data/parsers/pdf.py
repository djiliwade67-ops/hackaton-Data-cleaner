"""Extraction de tableaux/texte PDF et OCR local vers le CSV canonique."""

import csv
import io
import re
from .ocr import configure_tesseract
from .ocr_layout import table_from_ocr_data

MAX_PAGES = 1_000
MAX_OCR_PAGES = 20
MAX_ROWS = 1_000_000
MAX_COLUMNS = 500
MAX_UPLOAD_BYTES = 50 * 1024 * 1024


def _clean(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _unique_headers(values):
    headers, counts = [], {}
    for index, value in enumerate(values, start=1):
        name = _clean(value) or f"colonne_{index}"
        counts[name] = counts.get(name, 0) + 1
        headers.append(name if counts[name] == 1 else f"{name}_{counts[name]}")
    return headers


def _ocr_page(pdf_doc, page_number: int, language: str) -> tuple[str, list[list[str]] | None]:
    try:
        import pytesseract
        configure_tesseract()
        bitmap = pdf_doc[page_number - 1].render(scale=2.0)
        image = bitmap.to_pil()
        try:
            data = pytesseract.image_to_data(
                image, lang=language, timeout=30, output_type=pytesseract.Output.DICT,
            )
            return pytesseract.image_to_string(image, lang=language, timeout=30), table_from_ocr_data(data)
        finally:
            image.close()
    except Exception as exc:
        raise ValueError("Ce PDF scanné nécessite Tesseract installé localement avec les langues française et anglaise.") from exc


def canonicalize_pdf(raw: bytes) -> tuple[list[str], bytes, int, str]:
    if not raw or len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("Le PDF est vide ou dépasse 50 Mo.")
    try:
        import pdfplumber
    except ImportError as exc:
        raise ValueError("Le support PDF est indisponible : installe les dépendances PDF du projet.") from exc
    try:
        document = pdfplumber.open(io.BytesIO(raw))
    except Exception as exc:
        raise ValueError("PDF invalide, illisible ou protégé par mot de passe.") from exc
    try:
        if not document.pages:
            raise ValueError("Le PDF ne contient aucune page.")
        if len(document.pages) > MAX_PAGES:
            raise ValueError("Le PDF dépasse la limite de 1 000 pages.")
        tables, text_rows, ocr_used, ocr_table_used, ocr_pages = [], [], False, False, 0
        pdfium_doc = None
        try:
            for page_number, page in enumerate(document.pages, start=1):
                page_text = page.extract_text() or ""
                page_tables = page.extract_tables() or []
                found_valid_table = False
                for table in page_tables:
                    if table and any(any(_clean(cell) for cell in row) for row in table if row):
                        tables.append((page_number, table))
                        found_valid_table = True
                if page.images and len(page_text.strip()) < 80:
                    if ocr_pages >= MAX_OCR_PAGES:
                        raise ValueError(f"Ce PDF dépasse la limite de {MAX_OCR_PAGES} pages scannées (OCR).")
                    if pdfium_doc is None:
                        try:
                            import pypdfium2
                            pdfium_doc = pypdfium2.PdfDocument(raw)
                        except Exception as exc:
                            raise ValueError("Ce PDF scanné nécessite Tesseract et pypdfium2 installés localement.") from exc
                    ocr_text, ocr_table = _ocr_page(pdfium_doc, page_number, "fra+eng")
                    ocr_pages += 1
                    if len(ocr_text.strip()) > len(page_text.strip()):
                        page_text = ocr_text
                    ocr_used = True
                    if ocr_table:
                        tables.append((page_number, ocr_table))
                        found_valid_table = True
                        ocr_table_used = True
                if page_text and not found_valid_table:
                    for line in page_text.splitlines():
                        line = _clean(line)
                        if line:
                            text_rows.append((page_number, line))
                            if len(text_rows) > MAX_ROWS:
                                raise ValueError("Le PDF dépasse la limite d’un million de lignes de texte.")
        finally:
            if pdfium_doc is not None:
                pdfium_doc.close()

        output = io.StringIO(newline="")
        writer = csv.writer(output, lineterminator="\n")
        if tables:
            headers = ["page"]
            normalized = []
            for page_number, table in tables:
                rows = [[_clean(cell) for cell in row] for row in table if row]
                if not rows:
                    continue
                table_headers = _unique_headers(rows[0])
                if len(table_headers) > MAX_COLUMNS:
                    raise ValueError("Un tableau du PDF dépasse la limite de 500 colonnes.")
                for header in table_headers:
                    if header not in headers:
                        headers.append(header)
                normalized.append((page_number, table_headers, rows[1:]))
            if len(headers) > MAX_COLUMNS:
                raise ValueError("Les tableaux du PDF dépassent la limite de 500 colonnes.")
            writer.writerow(headers)
            count = 0
            for page_number, table_headers, rows in normalized:
                for row in rows:
                    values = [_clean(value) for value in row]
                    if not any(values):
                        continue
                    record = {"page": page_number, **dict(zip(table_headers, values))}
                    writer.writerow([record.get(header, "") for header in headers])
                    count += 1
                    if count > MAX_ROWS:
                        raise ValueError("Le PDF dépasse la limite d’un million de lignes.")
            source_kind = "pdf_ocr" if ocr_table_used else "pdf_tables"
        else:
            if not text_rows:
                raise ValueError("Aucun texte ni tableau n’a pu être extrait du PDF.")
            headers = ["page", "texte"]
            writer.writerow(headers)
            writer.writerows(text_rows)
            count = len(text_rows)
            source_kind = "pdf_ocr" if ocr_used else "pdf_text"
        canonical = output.getvalue().encode("utf-8")
        if len(canonical) > MAX_UPLOAD_BYTES:
            raise ValueError("Le PDF normalisé dépasse la limite de 50 Mo.")
        return headers, canonical, count, source_kind
    finally:
        document.close()
