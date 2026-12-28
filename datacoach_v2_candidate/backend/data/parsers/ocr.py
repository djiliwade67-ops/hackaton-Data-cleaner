"""Configuration commune de Tesseract pour les documents importés."""

import os
from pathlib import Path


def configure_tesseract():
    import pytesseract

    executable = Path("C:/Program Files/Tesseract-OCR/tesseract.exe")
    if executable.is_file():
        pytesseract.pytesseract.tesseract_cmd = str(executable)
    tessdata = Path(__file__).resolve().parents[3] / "data" / "tessdata"
    if tessdata.is_dir():
        os.environ.setdefault("TESSDATA_PREFIX", str(tessdata))
