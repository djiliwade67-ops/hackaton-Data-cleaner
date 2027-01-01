"""Heuristiques prudentes pour reconstruire les tableaux repérés par Tesseract."""

from __future__ import annotations

import csv
import io
import re
import statistics
from typing import Any


def _group_ocr_lines(data: dict[str, list[Any]]) -> list[list[dict[str, Any]]]:
    tokens: list[dict[str, Any]] = []
    count = len(data.get("text", []))
    for index in range(count):
        text = str(data["text"][index] or "").strip()
        if not text:
            continue
        try:
            confidence = float(data.get("conf", [100] * count)[index])
            if confidence < 0:
                continue
        except (TypeError, ValueError, IndexError):
            confidence = 0
        def number(key: str) -> int:
            try:
                return int(data.get(key, [0] * count)[index])
            except (TypeError, ValueError, IndexError):
                return 0
        tokens.append({
            "text": text,
            "left": number("left"),
            "top": number("top"),
            "width": max(1, number("width")),
            "height": max(1, number("height")),
        })
    tokens.sort(key=lambda token: (token["top"] + token["height"] / 2, token["left"]))
    lines: list[list[dict[str, Any]]] = []
    centers: list[float] = []
    for token in tokens:
        center = token["top"] + token["height"] / 2
        tolerance = max(7, token["height"] * 0.45)
        match = next((index for index in range(len(lines) - 1, -1, -1)
                      if abs(center - centers[index]) <= tolerance), None)
        if match is None:
            lines.append([token])
            centers.append(center)
        else:
            lines[match].append(token)
            centers[match] = sum(item["top"] + item["height"] / 2 for item in lines[match]) / len(lines[match])
    for line in lines:
        line.sort(key=lambda token: token["left"])
    return lines


def _segments(line: list[dict[str, Any]]) -> list[str]:
    if not line:
        return []
    heights = [token["height"] for token in line]
    gap_limit = max(18, int(statistics.median(heights) * 0.85))
    result: list[list[str]] = [[line[0]["text"]]]
    previous = line[0]
    for token in line[1:]:
        gap = token["left"] - (previous["left"] + previous["width"])
        if gap > gap_limit:
            result.append([token["text"]])
        else:
            result[-1].append(token["text"])
        previous = token
    return [" ".join(parts).strip() for parts in result]


_NUMBER_RE = re.compile(r"^[+-]?(?:\d[\d\s.,]*\d|\d)(?:\s*[%€$£]|\s*(?:fcfa|xof|usd|eur))?$", re.I)


def _looks_numeric(value: str) -> bool:
    return bool(_NUMBER_RE.fullmatch(value.strip()))


def table_from_ocr_data(data: dict[str, list[Any]], *, minimum_rows: int = 3) -> list[list[str]] | None:
    """Return a rectangular OCR table only when repeated column gaps are clear.

    `minimum_rows` includes a possible header. Prose and weak layouts return None
    so callers can retain the safer line/text representation.
    """
    segmented = [_segments(line) for line in _group_ocr_lines(data)]
    multi = [row for row in segmented if len(row) >= 2]
    if len(multi) < minimum_rows:
        return None
    counts: dict[int, int] = {}
    for row in multi:
        counts[len(row)] = counts.get(len(row), 0) + 1
    column_count, support = max(counts.items(), key=lambda item: (item[1], -item[0]))
    if column_count < 2 or support < minimum_rows or support / len(multi) < 0.7:
        return None
    rows = [row for row in multi if len(row) == column_count]
    if len(rows) < minimum_rows:
        return None

    first = rows[0]
    later = rows[1:]
    has_header = (
        len(later) >= 1
        and all(not _looks_numeric(cell) for cell in first)
        and any(_looks_numeric(cell) for row in later for cell in row)
        and len({cell.casefold() for cell in first}) == len(first)
    )
    if has_header:
        headers = first
        body = rows[1:]
    else:
        headers = [f"colonne_{index}" for index in range(1, column_count + 1)]
        body = rows
    if not body:
        return None
    return [headers, *body]


def table_to_csv(table: list[list[str]]) -> tuple[list[str], bytes, int]:
    """Normalize an OCR table to UTF-8 CSV with unique, non-empty headers."""
    if not table or not table[0]:
        raise ValueError("Le tableau OCR ne contient aucune colonne.")
    raw_headers = table[0]
    headers: list[str] = []
    used: dict[str, int] = {}
    for index, value in enumerate(raw_headers, start=1):
        base = re.sub(r"\s+", " ", str(value or "")).strip() or f"colonne_{index}"
        used[base] = used.get(base, 0) + 1
        headers.append(base if used[base] == 1 else f"{base}_{used[base]}")
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(headers)
    count = 0
    for source_row in table[1:]:
        row = [re.sub(r"\s+", " ", str(value or "")).strip() for value in source_row[:len(headers)]]
        row.extend([""] * (len(headers) - len(row)))
        if not any(row):
            continue
        writer.writerow(row)
        count += 1
    if not count:
        raise ValueError("Le tableau OCR ne contient aucune ligne de données.")
    return headers, output.getvalue().encode("utf-8"), count
