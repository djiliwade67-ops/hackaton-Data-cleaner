"""Import de texte et reconnaissance de texte dans les images."""

import csv
import io
from .ocr import configure_tesseract
from .ocr_layout import table_from_ocr_data, table_to_csv

MAX_BYTES = 50 * 1024 * 1024
MAX_LINES = 1_000_000
MAX_PIXELS = 25_000_000
IMAGE_FORMATS = {"PNG", "JPEG", "WEBP"}


def _check_size(raw: bytes):
    if not raw or len(raw) > MAX_BYTES:
        raise ValueError("Le fichier est vide ou dépasse 50 Mo.")


def _lines_to_csv(text: str, source_format: str) -> tuple[list[str], bytes, int, str]:
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["ligne", "texte"])
    count = 0
    for number, line in enumerate(io.StringIO(text, newline=None), start=1):
        line = line.strip()
        if not line:
            continue
        count += 1
        if count > MAX_LINES:
            raise ValueError("Le document dépasse un million de lignes.")
        writer.writerow([number, line])
    if not count:
        raise ValueError("Aucun texte lisible n’a été trouvé dans le fichier.")
    encoded = output.getvalue().encode("utf-8")
    if len(encoded) > MAX_BYTES:
        raise ValueError("Le document normalisé dépasse 50 Mo.")
    return ["ligne", "texte"], encoded, count, source_format


def canonicalize_text(raw: bytes) -> tuple[list[str], bytes, int, str]:
    _check_size(raw)
    try:
        encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        text = raw.decode(encoding)
    except UnicodeDecodeError as exc:
        raise ValueError("Le fichier texte doit être encodé en UTF-8 ou UTF-16 avec BOM.") from exc
    if "\x00" in text:
        raise ValueError("Le fichier texte contient des caractères binaires.")
    return _lines_to_csv(text, "text")


def canonicalize_image(raw: bytes) -> tuple[list[str], bytes, int, str]:
    _check_size(raw)
    try:
        from PIL import Image, ImageOps, UnidentifiedImageError
        import pytesseract
    except ImportError as exc:
        raise ValueError("Installe Pillow et pytesseract pour importer une image.") from exc
    try:
        with Image.open(io.BytesIO(raw)) as image:
            if image.format not in IMAGE_FORMATS:
                raise ValueError("L’image doit être au format PNG, JPEG ou WebP.")
            if image.width * image.height > MAX_PIXELS:
                raise ValueError("L’image dépasse 25 millions de pixels.")
            prepared = ImageOps.exif_transpose(image).convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("Image invalide ou illisible.") from exc
    configure_tesseract()
    try:
        data = pytesseract.image_to_data(
            prepared, lang="fra+eng", timeout=30, output_type=pytesseract.Output.DICT,
        )
        table = table_from_ocr_data(data)
        if table:
            columns, canonical, count = table_to_csv(table)
            return columns, canonical, count, "image_ocr"
        text = pytesseract.image_to_string(prepared, lang="fra+eng", timeout=30)
    except (OSError, RuntimeError, pytesseract.TesseractError) as exc:
        raise ValueError("La lecture de l’image nécessite Tesseract avec les langues française et anglaise.") from exc
    finally:
        prepared.close()
    return _lines_to_csv(text, "image_ocr")
