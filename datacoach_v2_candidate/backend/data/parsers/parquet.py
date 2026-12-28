"""Import Parquet vers la représentation CSV canonique du workspace."""

import csv
import datetime as dt
import decimal
import io
import json
import math

MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 250 * 1024 * 1024
MAX_ROWS = 1_000_000
MAX_COLUMNS = 500


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, float):
        if not math.isfinite(value):
            return ""
        return str(value)
    if isinstance(value, (int, decimal.Decimal)):
        return str(value)
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray, memoryview)):
        raw_bytes = bytes(value)
        try:
            return raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            return raw_bytes.hex()
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)
    return str(value)


def canonicalize_parquet(raw: bytes) -> tuple[list[str], bytes, int]:
    if not raw or len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("Le fichier Parquet est vide ou dépasse 50 Mo.")
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise ValueError(
            "Le module pyarrow est requis pour importer un fichier Parquet (pip install pyarrow)."
        ) from exc

    try:
        pf = pq.ParquetFile(io.BytesIO(raw))
        metadata = pf.metadata
        if metadata is None:
            raise ValueError("Métadonnées Parquet absentes.")
        if int(metadata.num_rows) == 0:
            raise ValueError("Le fichier Parquet ne contient aucune ligne de données.")
        if int(metadata.num_rows) > MAX_ROWS:
            raise ValueError("Le fichier Parquet dépasse la limite d’un million de lignes.")
        if int(metadata.num_columns) > MAX_COLUMNS:
            raise ValueError("Le fichier Parquet dépasse la limite de 500 colonnes.")
        total_uncompressed = 0
        for rg_idx in range(metadata.num_row_groups):
            rg = metadata.row_group(rg_idx)
            for col_idx in range(rg.num_columns):
                total_uncompressed += int(rg.column(col_idx).total_uncompressed_size or 0)
            if total_uncompressed > MAX_UNCOMPRESSED_BYTES:
                raise ValueError("Le fichier Parquet décompressé dépasse la limite mémoire autorisée (250 Mo).")
        table = pf.read()
    except ValueError:
        raise
    except (pa.ArrowException, OSError) as exc:
        raise ValueError("Fichier Parquet invalide ou corrompu.") from exc

    headers = [str(name) for name in table.column_names]
    if not headers:
        raise ValueError("Le fichier Parquet ne contient aucune colonne.")
    if len(headers) > MAX_COLUMNS:
        raise ValueError("Le fichier Parquet dépasse la limite de 500 colonnes.")
    if any(not name.strip() for name in headers):
        raise ValueError("Le fichier Parquet contient un nom de colonne vide.")
    if any(len(name) > 200 for name in headers):
        raise ValueError("Un nom de colonne dépasse 200 caractères.")
    if len(headers) != len(set(headers)):
        raise ValueError("Le fichier Parquet contient des noms de colonnes identiques; renomme-les dans la source.")

    row_count = int(table.num_rows)
    if row_count == 0:
        raise ValueError("Le fichier Parquet ne contient aucune ligne de données.")
    if row_count > MAX_ROWS:
        raise ValueError("Le fichier Parquet dépasse la limite d’un million de lignes.")

    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(headers)

    batch_size = 5000
    for batch in table.to_batches(max_chunksize=batch_size):
        columns = [batch.column(idx).to_pylist() for idx in range(batch.num_columns)]
        for row_idx in range(batch.num_rows):
            writer.writerow([_cell(col[row_idx]) for col in columns])

    canonical = output.getvalue().encode("utf-8")
    if len(canonical) > MAX_UPLOAD_BYTES:
        raise ValueError("Le fichier Parquet normalisé dépasse 50 Mo.")
    return headers, canonical, row_count
