"""Import CSV borné et inspection à profil agrégé, sans échantillons implicites."""

import asyncio
import csv
import hashlib
import io
import math
import random
import re
import unicodedata
from pathlib import Path
from typing import Any
from uuid import uuid4

from .contracts import DatasetRef, InspectRequest, Inspection, InspectedColumn
from .parsers.excel import canonicalize_excel, list_sheet_names
from .parsers.documents import canonicalize_image, canonicalize_text
from .parsers.json_table import canonicalize_json
from .parsers.jsonl import canonicalize_jsonl
from .parsers.parquet import canonicalize_parquet
from .parsers.pdf import canonicalize_pdf
from .parsers.sqlite_db import canonicalize_sqlite, list_sqlite_tables
from .quality import inspect_quality, is_date_column, parse_date_value

MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_ROWS = 1_000_000
NULLS = {"", "na", "n/a", "null", "none", "nan"}


def canonicalize_csv(raw: bytes, delimiter_hint: str | None = None):
    if not raw or len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("Le CSV est vide ou dépasse 50 Mo.")
    text = None
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise ValueError("Le fichier n’a pas pu être décodé (encodage non reconnu).")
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
            number = parse_number(value)
            if not math.isfinite(number):
                raise ValueError
            numeric.append(number)
        except ValueError:
            continue
    if numeric and len(numeric) / len(present) >= 0.8:
        return "integer" if all(float(value).is_integer() for value in numeric) else "number"
    date_count = sum(parse_date_value(value) is not None for value in present)
    if date_count and date_count / len(present) >= 0.8:
        return "datetime"
    return "string"


def parse_number(value: str):
    normalized = value.strip().replace(" ", "").replace("\u00a0", "").replace("\u202f", "")
    if not normalized:
        raise ValueError("empty number")
    if "," in normalized and "." in normalized:
        if normalized.rfind(",") > normalized.rfind("."):
            # Format européen/FR : 1.234,56
            normalized = normalized.replace(".", "").replace(",", ".")
        else:
            # Format US/UK : 1,234.56
            normalized = normalized.replace(",", "")
    elif "," in normalized:
        if re.fullmatch(r"[-+]?\d{1,3}(?:,\d{3})+", normalized):
            normalized = normalized.replace(",", "")
        else:
            normalized = normalized.replace(",", ".")
    elif re.fullmatch(r"[-+]?\d{1,3}(?:\.\d{3}){2,}", normalized):
        normalized = normalized.replace(".", "")
    number = float(normalized)
    if not math.isfinite(number):
        raise ValueError("non-finite number")
    return number


def quantile(sorted_values: list[float], fraction: float):
    position = (len(sorted_values) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(sorted_values) - 1)
    weight = position - lower
    return sorted_values[lower] * (1 - weight) + sorted_values[upper] * weight


def semantic_role(name: str, physical_type: str):
    name_with_words = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name)
    folded = unicodedata.normalize("NFKD", name_with_words.casefold())
    folded = "".join(char for char in folded if not unicodedata.combining(char))
    key = re.sub(r"[^a-z0-9]+", "_", folded).strip("_")
    if (re.search(r"(^|_)(nom|prenom|first_name|last_name|full_name|person_name|email|mail|telephone|tel|phone|adresse|address)($|_)", key)
            or re.search(r"(^|_)(nom|prenom)_de_l?_?elu($|_)", key)
            or re.search(r"(date|lieu)_?(de_?)?naissance|birth_?(date|day)", key)
            or re.search(r"(^|_)(elu|elue|elected|personne)_?(nom|prenom|name)($|_)", key)):
        return "sensitive"
    if re.search(r"(^|_)(id|uuid|code|key|url|uri|website|link|lien|dis_no|disaster_no|event_id|serial|sequence|seq)($|_)", key):
        return "identifier"
    if is_date_column(name) or physical_type == "datetime":
        return "time"
    if re.search(r"amount|price|cost|revenue|sales|profit|salary|value|total", key):
        return "measure"
    if re.search(r"count|quantity|units|number", key) and physical_type in {"integer", "number"}:
        return "measure"
    if physical_type in {"integer", "number"}:
        return "numeric_candidate"
    if re.search(r"category|type|status|region|country|city|segment|group|libelle|departement|commune|secteur|fonction|categorie|sexe|ville", key):
        return "category"
    return "candidate"


class DatasetInspector:
    def __init__(self, store):
        self.store = store

    def preview_sheets(self, name: str, raw: bytes):
        extension = Path(name).suffix.casefold()
        if extension in {".xlsx", ".xls"}:
            return list_sheet_names(name, raw)
        if extension in {".sqlite", ".sqlite3", ".db"}:
            return list_sqlite_tables(raw)
        return []

    def import_file(self, project_id: str, name: str, raw: bytes,
                    sheet_name: str | None = None, header_row: int = 1):
        if not name or len(name) > 240:
            raise ValueError("Nom de fichier invalide.")
        extension = Path(name).suffix.casefold()
        selected_sheet = None
        source_format = extension[1:]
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
        elif extension == ".json":
            columns, canonical, row_count = canonicalize_json(raw)
            selected_header_row = 1
        elif extension in {".jsonl", ".ndjson"}:
            columns, canonical, row_count = canonicalize_jsonl(raw)
            source_format = "jsonl"
            selected_header_row = 1
        elif extension == ".parquet":
            columns, canonical, row_count = canonicalize_parquet(raw)
            source_format = "parquet"
            selected_header_row = 1
        elif extension in {".sqlite", ".sqlite3", ".db"}:
            columns, canonical, row_count, selected_sheet = canonicalize_sqlite(raw, table_name=sheet_name)
            source_format = "sqlite"
            selected_header_row = 1
        elif extension == ".pdf":
            columns, canonical, row_count, source_format = canonicalize_pdf(raw)
            selected_header_row = 1
        elif extension == ".txt":
            columns, canonical, row_count, source_format = canonicalize_text(raw)
            selected_header_row = 1
        elif extension in {".png", ".jpg", ".jpeg", ".webp"}:
            columns, canonical, row_count, source_format = canonicalize_image(raw)
            selected_header_row = 1
        else:
            raise ValueError("Formats acceptés : CSV, TSV, XLSX, XLS, JSON, JSONL/NDJSON, Parquet, SQLite (.sqlite, .sqlite3, .db), PDF, TXT, PNG, JPEG et WebP.")
        ref = DatasetRef(project_id=project_id, dataset_id=uuid4().hex,
                         version_id=uuid4().hex)
        digest = hashlib.sha256(raw).hexdigest()
        self.store.save_dataset(ref, name, digest, canonical, original_content=raw,
                                source_format=source_format, sheet_name=selected_sheet,
                                header_row=selected_header_row)
        return {"ref": ref, "name": name, "sha256": digest,
                "canonical_sha256": hashlib.sha256(canonical).hexdigest(),
                "source_format": source_format, "sheet_name": selected_sheet,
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
            if saved is not None and saved.get("quality_version") == 2:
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
        date_candidates = set()
        for name in headers:
            if types[name] == "datetime":
                date_candidates.add(name)
            elif is_date_column(name) and types[name] not in {"integer", "number", "boolean"}:
                date_candidates.add(name)
        numeric_candidates = {name for name in headers if types[name] in {"integer", "number"}
                              and semantic_role(name, types[name]) != "identifier"
                              and name not in date_candidates}
        summaries = {name: {"missing": 0, "present": 0, "distinct": set(), "distinct_capped": False,
                            "minimum": None, "maximum": None, "sum": 0.0,
                            "numeric_count": 0, "numeric_invalid": 0, "integer_only": True,
                            "numeric_sample": [], "numeric_seen": 0, "date_valid": 0,
                            "date_invalid": 0, "category_counts": {},
                            "category_counts_capped": False} for name in headers}
        sample_rng = random.Random(20261224)
        numeric_sample_limit = 10_000
        row_count = 0
        for row in csv.DictReader(io.StringIO(text, newline="")):
            row_count += 1
            for name in headers:
                value = (row.get(name) or "").strip()
                state = summaries[name]
                if value.casefold() in NULLS:
                    state["missing"] += 1
                    continue
                state["present"] += 1
                if types[name] in {"string", "boolean"} and not state["category_counts_capped"]:
                    if len(value) > 120:
                        state["category_counts_capped"] = True
                        state["category_counts"].clear()
                    elif value in state["category_counts"]:
                        state["category_counts"][value] += 1
                    elif len(state["category_counts"]) < 12:
                        state["category_counts"][value] = 1
                    else:
                        state["category_counts_capped"] = True
                        state["category_counts"].clear()
                if len(state["distinct"]) < 2000:
                    state["distinct"].add(value)
                elif value not in state["distinct"]:
                    state["distinct_capped"] = True
                if name in date_candidates:
                    if parse_date_value(value) is None:
                        state["date_invalid"] += 1
                    else:
                        state["date_valid"] += 1
                if name in numeric_candidates:
                    try:
                        number = parse_number(value)
                    except ValueError:
                        state["numeric_invalid"] += 1
                        continue
                    if not math.isfinite(number):
                        state["numeric_invalid"] += 1
                        continue
                    state["minimum"] = number if state["minimum"] is None else min(state["minimum"], number)
                    state["maximum"] = number if state["maximum"] is None else max(state["maximum"], number)
                    state["sum"] += number
                    state["numeric_count"] += 1
                    state["integer_only"] = state["integer_only"] and number.is_integer()
                    state["numeric_seen"] += 1
                    if len(state["numeric_sample"]) < numeric_sample_limit:
                        state["numeric_sample"].append(number)
                    else:
                        sample_index = sample_rng.randrange(state["numeric_seen"])
                        if sample_index < numeric_sample_limit:
                            state["numeric_sample"][sample_index] = number

        outlier_bounds = {}
        for name in numeric_candidates:
            state = summaries[name]
            values = sorted(state["numeric_sample"])
            if len(values) >= 8:
                q1, q3 = quantile(values, 0.25), quantile(values, 0.75)
                spread = q3 - q1
                outlier_bounds[name] = {"lower": q1 - 1.5 * spread, "upper": q3 + 1.5 * spread,
                                        "q1": q1, "q3": q3}

        suspect_rows, suspect_count = [], 0
        for row_number, row in enumerate(csv.DictReader(io.StringIO(text, newline="")), start=2):
            reasons, values = [], {}
            for name in headers:
                raw_value = (row.get(name) or "").strip()
                missing = raw_value.casefold() in NULLS
                if missing:
                    summaries[name]["missing_row_count"] = summaries[name].get("missing_row_count", 0) + 1
                    reasons.append(f"{name}: valeur manquante")
                    values[name] = "(manquant)"
                    continue
                if name in date_candidates and parse_date_value(raw_value) is None:
                    reasons.append(f"{name}: date invalide")
                    values[name] = raw_value[:120]
                if name in numeric_candidates:
                    try:
                        number = parse_number(raw_value)
                    except ValueError:
                        reasons.append(f"{name}: valeur numérique invalide")
                        values[name] = raw_value[:120]
                        continue
                    if not math.isfinite(number):
                        reasons.append(f"{name}: valeur numérique invalide")
                        values[name] = raw_value[:120]
                        continue
                    bounds = outlier_bounds.get(name)
                    if bounds and (number < bounds["lower"] or number > bounds["upper"]):
                        summaries[name]["outlier_count"] = summaries[name].get("outlier_count", 0) + 1
                        reasons.append(f"{name}: valeur atypique ({raw_value[:80]})")
                        values[name] = raw_value[:120]
            if reasons:
                suspect_count += 1
                if len(suspect_rows) < 30:
                    suspect_rows.append({"row_number": row_number, "reason": "; ".join(reasons[:5]),
                                         "values": dict(list(values.items())[:8])})

        suspect_rules = []
        if any(state["missing"] for state in summaries.values()):
            suspect_rules.append({"kind": "missing_any"})
        for name in date_candidates:
            if summaries[name]["date_invalid"]:
                suspect_rules.append({"kind": "invalid_date", "column": name})
        for name in numeric_candidates:
            state = summaries[name]
            if state["numeric_invalid"]:
                suspect_rules.append({"kind": "invalid_numeric", "column": name})
            bounds = outlier_bounds.get(name)
            if bounds and state.get("outlier_count", 0):
                suspect_rules.append({"kind": "numeric_outlier", "column": name,
                                      "lower": bounds["lower"], "upper": bounds["upper"]})

        schema, profile, semantic_map = [], {}, {}
        for name in headers:
            physical_type = types[name]
            state = summaries[name]
            if name in date_candidates:
                physical_type = "datetime"
            elif name in numeric_candidates and state["numeric_count"]:
                physical_type = "integer" if state["integer_only"] else "number"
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
                            mean=round(state["sum"] / state["numeric_count"], 6),
                            numeric_count=state["numeric_count"])
            if name in date_candidates:
                item["invalid_date_count"] = state["date_invalid"]
            if name in numeric_candidates:
                item["invalid_numeric_count"] = state["numeric_invalid"]
                bounds = outlier_bounds.get(name)
                if bounds:
                    item.update(q1=round(bounds["q1"], 6), q3=round(bounds["q3"], 6),
                                outlier_lower=round(bounds["lower"], 6),
                                outlier_upper=round(bounds["upper"], 6),
                                outlier_count=state.get("outlier_count", 0))
            if (physical_type in {"string", "boolean"}
                    and not state["category_counts_capped"]
                    and 2 <= len(state["category_counts"]) <= 12):
                item["value_counts"] = [
                    {"value": value, "count": count}
                    for value, count in sorted(state["category_counts"].items(), key=lambda pair: (-pair[1], pair[0].casefold()))
                ]
            profile[name] = item
            role = semantic_role(name, physical_type)
            semantic_map[name] = {"role": role, "physical_type": physical_type,
                                  "confidence": 0.55,
                                  "method": "nom_de_colonne_et_type_observe",
                                  "reason": "Rôle suggéré par le nom et le type observé; à confirmer."}
        inspection = Inspection(quality_version=2, ref=request.ref, schema=schema, profile=profile,
                                quality_issues=inspect_quality(request.ref, profile),
                                semantic_map=semantic_map, samples=samples,
                                suspect_count=suspect_count, suspect_rows=suspect_rows,
                                suspect_rules=suspect_rules,
                                truncated=False).model_dump(mode="json", by_alias=True)
        if not request.include_samples:
            self.store.save_inspection(request.ref, inspection)
        return inspection

