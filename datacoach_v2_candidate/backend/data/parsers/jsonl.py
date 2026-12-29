"""Import JSONL / NDJSON vers la représentation CSV canonique du workspace."""

import csv
import io
import json
from typing import NamedTuple

from .json_table import MAX_COLUMNS, MAX_ROWS, MAX_UPLOAD_BYTES, _cell, _unique_object


def _reject_non_finite(item: str):
    raise ValueError(f"Valeur JSON non finie interdite : {item}.")

class JsonlCanonicalization(NamedTuple):
    columns: list[str]
    content: bytes
    row_count: int


def canonicalize_jsonl(raw: bytes, max_rows: int = MAX_ROWS) -> JsonlCanonicalization:
    if not isinstance(max_rows, int) or isinstance(max_rows, bool) or max_rows < 1:
        raise ValueError("La limite de lignes JSONL doit être un entier positif.")
    row_limit = min(max_rows, MAX_ROWS)
    if not raw or len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("Le fichier JSONL/NDJSON est vide ou dépasse 50 Mo.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("Le fichier JSONL/NDJSON doit être encodé en UTF-8.") from exc
    if "\x00" in text:
        raise ValueError("Le fichier JSONL/NDJSON contient un octet NUL interdit.")

    records: list[dict] = []
    headers: list[str] = []
    seen_headers: set[str] = set()

    for line_no, raw_line in enumerate(io.StringIO(text, newline=None), start=1):
        line = raw_line.strip()
        if not line:
            continue
        try:
            obj = json.loads(
                line,
                object_pairs_hook=_unique_object,
                parse_constant=_reject_non_finite,
            )
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"Ligne {line_no} invalide : vérifie la syntaxe JSON de chaque ligne."
            ) from exc
        except ValueError as exc:
            raise ValueError(f"Ligne {line_no} invalide : {exc}") from exc

        if not isinstance(obj, dict):
            raise ValueError(
                f"Ligne {line_no} invalide : chaque ligne JSONL/NDJSON doit être un objet JSON."
            )

        for key in obj:
            if not isinstance(key, str) or not key.strip():
                raise ValueError(f"Ligne {line_no} : nom de colonne vide ou invalide.")
            if len(key) > 200:
                raise ValueError(f"Un nom de colonne dépasse 200 caractères : {key[:40]}…")
            if key not in seen_headers:
                seen_headers.add(key)
                headers.append(key)
                if len(headers) > MAX_COLUMNS:
                    raise ValueError("Le fichier JSONL/NDJSON dépasse la limite de 500 colonnes.")

        records.append(obj)
        if len(records) > row_limit:
            raise ValueError(f"Le fichier JSONL/NDJSON dépasse la limite de {row_limit:,} lignes.")

    if not records:
        raise ValueError("Le fichier JSONL/NDJSON ne contient aucun enregistrement JSON.")
    if not headers:
        raise ValueError("Le fichier JSONL/NDJSON ne contient aucune colonne.")

    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(headers)
    for row in records:
        writer.writerow([_cell(row.get(header)) for header in headers])

    canonical = output.getvalue().encode("utf-8")
    if len(canonical) > MAX_UPLOAD_BYTES:
        raise ValueError("Le fichier JSONL/NDJSON normalisé dépasse 50 Mo.")
    return JsonlCanonicalization(headers, canonical, len(records))
