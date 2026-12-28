"""Import SQLite (.sqlite, .sqlite3, .db) en lecture seule vers CSV canonique."""

import csv
import io
import math
import os
import sqlite3
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_ROWS = 1_000_000
MAX_COLUMNS = 500
SQLITE_MAGIC = b"SQLite format 3\x00"


def _quote_ident(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, float):
        if not math.isfinite(value):
            return ""
        return str(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        raw_bytes = bytes(value)
        try:
            return raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            return raw_bytes.hex()
    return str(value)


def _check_sqlite_bytes(raw: bytes):
    if not raw or len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("La base SQLite est vide ou dépasse 50 Mo.")
    if len(raw) < 100 or not raw.startswith(SQLITE_MAGIC):
        raise ValueError("Fichier SQLite invalide : l’en-tête SQLite 3 est absent ou corrompu.")


@contextmanager
def _open_readonly_sqlite(raw: bytes):
    _check_sqlite_bytes(raw)
    fd, tmp_path = tempfile.mkstemp(prefix="dc_import_", suffix=".sqlite3")
    conn = None
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(raw)
        uri = f"{Path(tmp_path).resolve().as_uri()}?mode=ro&immutable=1"
        conn = sqlite3.connect(uri, uri=True, timeout=10.0)
        conn.execute("PRAGMA trusted_schema=OFF")
        deadline = time.monotonic() + 10.0
        conn.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10_000)
        yield conn
    except sqlite3.Error as exc:
        raise ValueError("Impossible d’ouvrir la base SQLite (fichier corrompu ou chiffré).") from exc
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


def list_sqlite_tables(raw: bytes) -> list[str]:
    with _open_readonly_sqlite(raw) as conn:
        try:
            cursor = conn.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
                "ORDER BY name COLLATE NOCASE"
            )
            return [str(row[0]) for row in cursor.fetchall()]
        except sqlite3.Error as exc:
            raise ValueError("Impossible de lister les tables de la base SQLite.") from exc


def canonicalize_sqlite(raw: bytes, table_name: str | None = None) -> tuple[list[str], bytes, int, str]:
    tables = list_sqlite_tables(raw)
    if not tables:
        raise ValueError("La base SQLite ne contient aucune table utilisateur exploitable.")
    selected = (table_name or "").strip() or tables[0]
    if selected not in tables:
        raise ValueError(f"La table SQLite « {selected} » est introuvable dans cette base.")

    with _open_readonly_sqlite(raw) as conn:
        try:
            cursor = conn.execute(f"SELECT * FROM {_quote_ident(selected)}")
        except sqlite3.Error as exc:
            raise ValueError(f"Impossible de lire la table SQLite « {selected} ».") from exc

        headers = [str(col[0]) for col in (cursor.description or [])]
        if not headers:
            raise ValueError(f"La table SQLite « {selected} » ne contient aucune colonne.")
        if len(headers) > MAX_COLUMNS:
            raise ValueError("La table SQLite dépasse la limite de 500 colonnes.")
        if any(not name.strip() for name in headers):
            raise ValueError("La table SQLite contient un nom de colonne vide.")
        if any(len(name) > 200 for name in headers):
            raise ValueError("Un nom de colonne dépasse 200 caractères.")
        if len(headers) != len(set(headers)):
            raise ValueError("La table SQLite contient des noms de colonnes identiques; renomme-les dans la source.")

        output = io.StringIO(newline="")
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(headers)
        row_count = 0
        try:
            while True:
                batch = cursor.fetchmany(5000)
                if not batch:
                    break
                for row in batch:
                    row_count += 1
                    if row_count > MAX_ROWS:
                        raise ValueError("La table SQLite dépasse la limite d’un million de lignes.")
                    writer.writerow([_cell(val) for val in row])
        except sqlite3.Error as exc:
            raise ValueError(f"Erreur pendant la lecture de la table SQLite « {selected} ».") from exc

    if row_count == 0:
        raise ValueError(f"La table SQLite « {selected} » ne contient aucune ligne de données.")

    canonical = output.getvalue().encode("utf-8")
    if len(canonical) > MAX_UPLOAD_BYTES:
        raise ValueError("La table SQLite normalisée dépasse 50 Mo.")
    return headers, canonical, row_count, selected
