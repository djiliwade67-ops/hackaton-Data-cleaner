"""Configuration commune de Tesseract pour les documents importés."""

import os
import shutil
from pathlib import Path


def _tessdata_directories() -> list[Path]:
    candidates: list[Path] = []
    configured = os.getenv("TESSDATA_PREFIX", "").strip()
    if configured:
        configured_path = Path(configured)
        candidates.extend((configured_path, configured_path / "tessdata"))
    candidates.extend((
        Path(__file__).resolve().parents[3] / "data" / "tessdata",
        Path("C:/Program Files/Tesseract-OCR/tessdata"),
    ))
    unique: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        key = str(candidate).casefold()
        if key not in seen:
            seen.add(key)
            unique.append(candidate)
    return unique


def tesseract_ready(languages: tuple[str, ...] = ("fra", "eng")) -> bool:
    executable = Path("C:/Program Files/Tesseract-OCR/tesseract.exe")
    has_executable = executable.is_file() or shutil.which("tesseract") is not None
    return has_executable and any(
        directory.is_dir() and all((directory / f"{language}.traineddata").is_file()
                                   for language in languages)
        for directory in _tessdata_directories()
    )


def configure_tesseract():
    import pytesseract

    executable = Path("C:/Program Files/Tesseract-OCR/tesseract.exe")
    if executable.is_file():
        pytesseract.pytesseract.tesseract_cmd = str(executable)
    for tessdata in _tessdata_directories():
        if tessdata.is_dir() and all((tessdata / f"{language}.traineddata").is_file()
                                     for language in ("fra", "eng")):
            os.environ["TESSDATA_PREFIX"] = str(tessdata)
            break
