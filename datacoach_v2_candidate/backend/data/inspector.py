"""Import CSV borné et inspection à profil agrégé, sans échantillons implicites."""

import asyncio
import csv
import hashlib
import io
import math
import re
from pathlib import Path
from typing import Any
from uuid import uuid4

from .contracts import DatasetRef, InspectRequest, Inspection, InspectedColumn
from .parsers.excel import canonicalize_excel, list_sheet_names
from .quality import inspect_quality

MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_ROWS = 1_000_000
NULLS = {"", "na", "n/a", "null", "none", "nan"}


def canonicalize_csv(raw: bytes, delimiter_hint: str | None = None):
    if not raw or len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("Le CSV est vide ou dépasse 50 Mo.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("Le fichier doit être encodé en UTF-8.") from exc
    if "\x00" in text:
        raise ValueError("Le fichier contient un octet NUL interdit.")
    if delimiter_hint == "\t":
        dialect = csv.excel_tab
    elif delimiter_hint == ",":
        dialect = csv.excel
    else:
        sample = text[:8192]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel
    rows = csv.reader(io.StringIO(text, newline=""), dialect)
    try:
        headers = next(rows)
    except StopIteration as exc:
        raise ValueError("Le CSV ne contient pas d’en-tête.") from exc
    headers = [str(value) for value in headers]
    if not headers or len(headers) > 500 or any(not value.strip() for value in headers):
        raise ValueError("En-tête vide, trop large ou avec un nom de colonne vide.")
    if any(len(name) > 200 for name in headers):
        raise ValueError("Un nom de colonne dépasse 200 caractères.")
    if len(headers) != len(set(headers)):
        raise ValueError("Le CSV contient des noms de colonnes identiques; renomme-les dans la source.")
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(headers)
    row_count = 0
    for row in rows:
        if not row or all(not cell.strip() for cell in row):
            continue
        if len(row) != len(headers):
            raise ValueError("Le CSV contient des lignes dont le nombre de colonnes est incohérent.")
        writer.writerow(row)
        row_count += 1
        if row_count > MAX_ROWS:
            raise ValueError("Le CSV dépasse la limite d’un million de lignes.")
    if row_count == 0:
        raise ValueError("Le CSV ne contient aucune ligne de données.")
    canonical = output.getvalue().encode("utf-8")
    if len(canonical) > MAX_UPLOAD_BYTES:
        raise ValueError("Le CSV normalisé dépasse 50 Mo.")
    return headers, canonical, row_count


def inferred_type(values: list[str]):
    present = [value.strip() for value in values if value.strip().casefold() not in NULLS]
    if not present:
        return "string"
    if all(value.casefold() in {"true", "false", "yes", "no", "0", "1"} for value in present):
        return "boolean"
    numeric = []
    for value in present:
        try:
            number = float(value.replace(" ", "").replace(",", "."))
            if not math.isfinite(number):
                raise ValueError
            numeric.append(number)
        except ValueError:
            numeric = []
            break
    if numeric:
        return "integer" if all(float(value).is_integer() for value in numeric) else "number"
    if all(re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:[T ].*)?", value) for value in present):
        return "datetime"
    return "string"


def semantic_role(name: str, physical_type: str):
    key = re.sub(r"[^a-z0-9]+", "_", name.casefold()).strip("_")
    if re.search(r"(^|_)(id|uuid|code|key)($|_)", key):
        return "identifier"
    if re.search(r"date|time|period|year|month", key) or physical_type == "datetime":
        return "time"
    if re.search(r"amount|price|cost|revenue|sales|profit|salary|value|total", key):
        return "measure"
    if re.search(r"count|quantity|units|number", key) and physical_type in {"integer", "number"}:
        return "measure"
    if physical_type in {"integer", "number"}:
        return "numeric_candidate"
    if re.search(r"category|type|status|region|country|city|segment|group", key):
        return "category"
    return "candidate"


class DatasetInspector:
    def __init__(self, store):
        self.store = store

    def preview_sheets(self, name: str, raw: bytes):
        extension = Path(name).suffix.casefold()
        if extension not in {".xlsx", ".xls"}:
            return []
        return list_sheet_names(name, raw)

    def import_file(self, project_id: str, name: str, raw: bytes,
                    sheet_name: str | None = None, header_row: int = 1):
        if not name or len(name) > 240:
            raise ValueError("Nom de fichier invalide.")
        extension = Path(name).suffix.casefold()
        selected_sheet = None
        if extension in {".xlsx", ".xls"}:
            tabular, selected_sheet, selected_header_row = canonicalize_excel(
                name, raw, sheet_name, header_row)
            columns, canonical, row_count = canonicalize_csv(tabular, delimiter_hint=",")
        elif extension in {".csv", ".tsv"}:
            selected_header_row = 1
            try:
                columns, canonical, row_count = canonicalize_csv(
                    raw, delimiter_hint="\t" if extension == ".tsv" else None)
            except csv.Error as exc:
                raise ValueError("CSV/TSV malformé ou champ trop volumineux.") from exc
        else:
            raise ValueError("Formats acceptés pour l’instant : CSV, TSV, XLSX et XLS.")
        ref = DatasetRef(project_id=project_id, dataset_id=uuid4().hex,
                         version_id=uuid4().hex)
        digest = hashlib.sha256(raw).hexdigest()
        self.store.save_dataset(ref, name, digest, canonical, original_content=raw,
                                source_format=extension[1:], sheet_name=selected_sheet,
                                header_row=selected_header_row)
        return {"ref": ref, "name": name, "sha256": digest,
                "canonical_sha256": hashlib.sha256(canonical).hexdigest(),
                "source_format": extension[1:], "sheet_name": selected_sheet,
                "header_row": selected_header_row,
                "row_count": row_count, "columns": columns}

    def import_csv(self, project_id: str, name: str, raw: bytes):
        """Alias gardé pour les appels existants; accepte CSV et TSV."""
        return self.import_file(project_id, name, raw)

    def csv_content(self, ref: DatasetRef):
        return self.store.get_dataset(ref)["content"]

    async def inspect(self, request: InspectRequest):
        return await asyncio.to_thread(self._inspect_sync, request)

    def _inspect_sync(self, request: InspectRequest):
        if not request.include_samples:
            saved = self.store.get_inspection(request.ref)
            if saved is not None:
                return saved
        stored = self.store.get_dataset(request.ref)
        text = stored["content"].decode("utf-8")
        probe = csv.DictReader(io.StringIO(text, newline=""))
        headers = probe.fieldnames or []
        samples = []
        type_probe = {name: [] for name in headers}
        for position, row in enumerate(probe):
            if position >= 500:
                break
            if request.include_samples and len(samples) < request.sample_limit:
                samples.append({key: str(value)[:300] for key, value in row.items() if key is not None})
            for key in headers:
                type_probe[key].append(row.get(key) or "")
        types = {name: inferred_type(cells) for name, cells in type_probe.items()}
        summaries = {name: {"missing": 0, "distinct": set(), "distinct_capped": False,
                            "minimum": None, "maximum": None, "sum": 0.0,
                            "numeric_count": 0} for name in headers}
        row_count = 0
        for row in csv.DictReader(io.StringIO(text, newline="")):
            row_count += 1
            for name in headers:
                value = (row.get(name) or "").strip()
                state = summaries[name]
                if value.casefold() in NULLS:
                    state["missing"] += 1
                    continue
                if len(state["distinct"]) < 2000:
                    state["distinct"].add(value)
                elif value not in state["distinct"]:
                    state["distinct_capped"] = True
                if types[name] in {"integer", "number"}:
                    try:
                        number = float(value.replace(" ", "").replace(",", "."))
                    except ValueError:
                        types[name] = "string"
                        state["numeric_count"] = 0
                        continue
                    if not math.isfinite(number):
                        types[name] = "string"
                        state["numeric_count"] = 0
                        continue
                    state["minimum"] = number if state["minimum"] is None else min(state["minimum"], number)
                    state["maximum"] = number if state["maximum"] is None else max(state["maximum"], number)
                    state["sum"] += number
                    state["numeric_count"] += 1

        schema, profile, semantic_map = [], {}, {}
        for name in headers:
            physical_type = types[name]
            state = summaries[name]
            missing = state["missing"]
            column = InspectedColumn(name=name, physical_type=physical_type,
                                     nullable=missing > 0)
            schema.append(column)
            item: dict[str, Any] = {"rows": row_count, "missing": missing,
                                    "missing_fraction": round(missing / row_count, 6) if row_count else 0,
                                    "distinct_count": len(state["distinct"]),
                                    "distinct_count_exact": not state["distinct_capped"]}
            if physical_type in {"integer", "number"} and state["numeric_count"]:
                item.update(min=state["minimum"], max=state["maximum"],
                            mean=round(state["sum"] / state["numeric_count"], 6))
            profile[name] = item
            role = semantic_role(name, physical_type)
            semantic_map[name] = {"role": role, "physical_type": physical_type,
                                  "confidence": 0.55,
                                  "method": "nom_de_colonne_et_type_observe",
                                  "reason": "Rôle suggéré par le nom et le type observé; à confirmer."}
        inspection = Inspection(ref=request.ref, schema=schema, profile=profile,
                                quality_issues=inspect_quality(request.ref, profile),
                                semantic_map=semantic_map, samples=samples,
                                truncated=False).model_dump(mode="json", by_alias=True)
        if not request.include_samples:
            self.store.save_inspection(request.ref, inspection)
        return inspection

