"""Transformations CSV explicites créant une version enfant immuable."""

import csv
import hashlib
import io
import math
import re
import statistics
from collections import Counter
from datetime import datetime, timezone
from uuid import uuid4

from .contracts import DatasetRef, PreparationAction, PreparationRecord
from .quality import is_date_column, parse_date_value

_MISSING_TOKENS = {"", "na", "n/a", "null", "none", "nan"}


def _is_missing(value: str) -> bool:
    return value.strip().casefold() in _MISSING_TOKENS


def _parse_float(value: str):
    cleaned = value.strip().replace(" ", "").replace("\u00a0", "").replace("\u202f", "")
    if not cleaned:
        return None
    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        if re.fullmatch(r"[-+]?\d{1,3}(?:,\d{3})+", cleaned):
            cleaned = cleaned.replace(",", "")
        else:
            cleaned = cleaned.replace(",", ".")
    elif re.fullmatch(r"[-+]?\d{1,3}(?:\.\d{3}){2,}", cleaned):
        cleaned = cleaned.replace(".", "")
    try:
        number = float(cleaned)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


class DatasetPreparer:
    def __init__(self, store):
        self.store = store

    def prepare(self, ref: DatasetRef, actions: list[PreparationAction], actor_id: str):
        if not actions:
            raise ValueError("Sélectionne au moins une opération de préparation.")
        parent = self.store.get_dataset(ref)
        try:
            text = parent["content"].decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("La version source n’est pas un CSV UTF-8 préparé.") from exc
        reader = csv.reader(io.StringIO(text, newline=""), strict=True)
        try:
            header = next(reader)
        except StopIteration as exc:
            raise ValueError("La version ne contient pas d’en-tête.") from exc
        rows = list(reader)
        records = []
        for action in actions:
            before = len(rows)
            changes = []
            affected_cells = 0
            selected = set(action.columns or header)
            unknown = selected.difference(header)
            if unknown:
                raise ValueError("Une colonne sélectionnée n’existe pas dans cette version.")
            positions = [index for index, name in enumerate(header) if name in selected]
            columns = [header[index] for index in positions] if action.columns or action.kind in {
                "trim_text", "normalize_case", "fill_missing_values", "drop_missing_rows",
                "remove_column_duplicates", "drop_columns", "clip_outliers_iqr"
            } else []

            if action.kind == "trim_text":
                for row_number, row in enumerate(rows, start=2):
                    for index in positions:
                        if index >= len(row):
                            continue
                        value = row[index]
                        trimmed = value.strip()
                        if trimmed != value:
                            row[index] = trimmed
                            affected_cells += 1
                            if len(changes) < 100:
                                changes.append({"row_number": row_number, "column": header[index],
                                                "before": value, "after": trimmed})
                detail = f"Espaces en bordure retirés dans {affected_cells} cellule(s)."
                reason = "Uniformiser les valeurs textuelles en retirant les espaces au début et à la fin, sans modifier le contenu interne."

            elif action.kind == "normalize_case":
                mode = action.case_mode or "lower"
                for row_number, row in enumerate(rows, start=2):
                    for index in positions:
                        if index >= len(row):
                            continue
                        value = row[index]
                        if _is_missing(value):
                            continue
                        if mode == "upper":
                            transformed = value.upper()
                        elif mode == "title":
                            transformed = value.title()
                        else:
                            transformed = value.lower()
                        if transformed != value:
                            row[index] = transformed
                            affected_cells += 1
                            if len(changes) < 100:
                                changes.append({"row_number": row_number, "column": header[index],
                                                "before": value, "after": transformed})
                mode_label = {"lower": "minuscules", "upper": "majuscules", "title": "Initiales"}.get(mode, mode)
                detail = f"Casse normalisée ({mode_label}) dans {affected_cells} cellule(s)."
                reason = "Uniformiser l’écriture des catégories textuelles pour éviter les doublons liés aux majuscules/minuscules."

            elif action.kind == "fill_missing_values":
                strategy = action.fill_strategy or "auto"
                fill_map: dict[int, str] = {}
                applied_strategies: set[str] = set()
                invalid_numeric_skipped = 0
                for index in positions:
                    present = [row[index] for row in rows if index < len(row) and not _is_missing(row[index])]
                    if not present:
                        continue
                    if strategy == "constant" and action.fill_value is not None:
                        if is_date_column(header[index]) and parse_date_value(action.fill_value) is None:
                            raise ValueError(
                                f"Impossible d’imputer la colonne de date « {header[index]} » avec une date invalide : {action.fill_value}."
                            )
                        fill_map[index] = action.fill_value
                        applied_strategies.add("constant")
                        continue
                    parsed_nums = [_parse_float(v) for v in present]
                    valid_nums = [n for n in parsed_nums if n is not None]
                    strictly_numeric = len(valid_nums) == len(present) and len(valid_nums) > 0
                    mostly_numeric = len(valid_nums) > 0 and (len(valid_nums) / len(present)) >= 0.8
                    if strategy in {"median", "mean"}:
                        if not valid_nums:
                            raise ValueError(
                                f"Impossible d’imputer « {header[index]} » par {strategy} : aucune valeur numérique valide."
                            )
                        invalid_numeric_skipped += len(present) - len(valid_nums)
                        val = statistics.median(valid_nums) if strategy == "median" else statistics.mean(valid_nums)
                        rounded = round(val, 6)
                        fill_map[index] = str(int(rounded)) if rounded == int(rounded) else f"{rounded:g}"
                        applied_strategies.add(strategy)
                    elif strategy == "auto" and (strictly_numeric or mostly_numeric):
                        invalid_numeric_skipped += len(present) - len(valid_nums)
                        val = statistics.median(valid_nums)
                        rounded = round(val, 6)
                        fill_map[index] = str(int(rounded)) if rounded == int(rounded) else f"{rounded:g}"
                        applied_strategies.add("median")
                    elif is_date_column(header[index]):
                        valid_dates = [v.strip() for v in present if v.strip() and parse_date_value(v) is not None]
                        if valid_dates:
                            counts = Counter(valid_dates)
                            fill_map[index] = counts.most_common(1)[0][0]
                            applied_strategies.add("mode")
                        else:
                            raise ValueError(
                                f"Impossible d’imputer la colonne de date « {header[index]} » : aucune date valide détectée."
                            )
                    else:
                        counts = Counter(v.strip() for v in present if v.strip())
                        if counts:
                            fill_map[index] = counts.most_common(1)[0][0]
                            applied_strategies.add("mode")
                for row_number, row in enumerate(rows, start=2):
                    for index, replacement in fill_map.items():
                        if index >= len(row):
                            continue
                        if _is_missing(row[index]):
                            old_val = row[index]
                            row[index] = replacement
                            affected_cells += 1
                            if len(changes) < 100:
                                changes.append({"row_number": row_number, "column": header[index],
                                                "before": old_val or "(vide)", "after": replacement})
                actual_label = ", ".join(sorted(applied_strategies)) or strategy
                skipped_note = f" ({invalid_numeric_skipped} valeur(s) non numérique(s) ignorée(s) dans le calcul)" if invalid_numeric_skipped else ""
                detail = f"{affected_cells} valeur(s) manquante(s) remplie(s) (stratégie appliquée : {actual_label}){skipped_note}."
                reason = "Compléter les valeurs absentes selon la stratégie réellement appliquée et journalisée."

            elif action.kind == "drop_missing_rows":
                kept = []
                for row_number, row in enumerate(rows, start=2):
                    has_missing = any(index >= len(row) or _is_missing(row[index]) for index in positions)
                    if not has_missing:
                        kept.append(row)
                    elif len(changes) < 100:
                        changes.append({"row_number": row_number,
                                        "values": dict(zip(header[:12], row[:12]))})
                rows = kept
                removed = before - len(rows)
                detail = f"{removed} ligne(s) contenant des valeurs manquantes supprimée(s)."
                reason = "Écarter les enregistrements incomplets afin de travailler uniquement sur des lignes renseignées."

            elif action.kind == "remove_column_duplicates":
                key_positions = positions if action.columns else list(range(len(header)))
                seen = {}
                unique = []
                for row_number, row in enumerate(rows, start=2):
                    key = tuple(row[i].strip().casefold() if i < len(row) else "" for i in key_positions)
                    if key not in seen:
                        seen[key] = row_number
                        unique.append(row)
                    elif len(changes) < 100:
                        changes.append({"row_number": row_number, "duplicate_of_row": seen[key],
                                        "values": dict(zip(header[:12], row[:12]))})
                rows = unique
                removed = before - len(rows)
                detail = f"{removed} doublon(s) partiel(s) retiré(s) sur {', '.join(columns[:4])}."
                reason = "Conserver la première occurrence pour chaque combinaison unique sur les colonnes sélectionnées."

            elif action.kind == "drop_columns":
                if not action.columns:
                    raise ValueError("Précise au moins une colonne à supprimer.")
                drop_set = set(positions)
                keep_positions = [i for i in range(len(header)) if i not in drop_set]
                if not keep_positions:
                    raise ValueError("Impossible de supprimer toutes les colonnes du dataset.")
                dropped_names = [header[i] for i in positions]
                for row_number, row in enumerate(rows, start=2):
                    for i in positions:
                        if i < len(row) and not _is_missing(row[i]):
                            affected_cells += 1
                            if len(changes) < 100:
                                changes.append({"row_number": row_number, "column": header[i],
                                                "before": row[i], "after": "(colonne supprimée)"})
                header = [header[i] for i in keep_positions]
                rows = [[row[i] if i < len(row) else "" for i in keep_positions] for row in rows]
                detail = f"{len(dropped_names)} colonne(s) supprimée(s) : {', '.join(dropped_names[:6])}."
                reason = "Écarter les colonnes trop incomplètes ou non pertinentes pour l’analyse."

            elif action.kind == "clip_outliers_iqr":
                def _fmt_num(val: float) -> str:
                    rounded = round(val, 4)
                    return str(int(rounded)) if rounded == int(rounded) else str(rounded)
                bounds_by_idx: dict[int, tuple[float, float]] = {}
                for index in positions:
                    nums = []
                    for row in rows:
                        if index < len(row) and not _is_missing(row[index]):
                            parsed = _parse_float(row[index])
                            if parsed is not None:
                                nums.append(parsed)
                    if len(nums) < 4:
                        continue
                    nums.sort()
                    q1 = nums[len(nums) // 4]
                    q3 = nums[(len(nums) * 3) // 4]
                    iqr = q3 - q1
                    if iqr <= 0:
                        continue
                    bounds_by_idx[index] = (q1 - 1.5 * iqr, q3 + 1.5 * iqr)
                for row_number, row in enumerate(rows, start=2):
                    for index, (low, high) in bounds_by_idx.items():
                        if index >= len(row) or _is_missing(row[index]):
                            continue
                        parsed = _parse_float(row[index])
                        if parsed is None:
                            continue
                        if parsed < low or parsed > high:
                            old_val = row[index]
                            clipped = _fmt_num(low if parsed < low else high)
                            row[index] = clipped
                            affected_cells += 1
                            if len(changes) < 100:
                                changes.append({"row_number": row_number, "column": header[index],
                                                "before": old_val, "after": clipped})
                detail = f"{affected_cells} valeur(s) aberrante(s) plafonnée(s) (méthode IQR)."
                reason = "Ramener les valeurs extrêmes aux bornes Q1 − 1,5·IQR et Q3 + 1,5·IQR sans supprimer de lignes."

            else:
                seen = {}
                unique = []
                for row_number, row in enumerate(rows, start=2):
                    key = tuple(row)
                    if key not in seen:
                        seen[key] = row_number
                        unique.append(row)
                    elif len(changes) < 100:
                        changes.append({"row_number": row_number, "duplicate_of_row": seen[key],
                                        "values": dict(zip(header[:12], row[:12]))})
                rows = unique
                removed = before - len(rows)
                detail = f"{removed} ligne(s) strictement dupliquée(s) retirée(s)."
                reason = "Éviter de compter plusieurs fois des lignes entièrement identiques ; les doublons partiels restent conservés."
                columns = []

            records.append(PreparationRecord(
                operation_id=uuid4().hex, actor_id=actor_id,
                created_at=datetime.now(timezone.utc).isoformat(),
                kind=action.kind, columns=columns,
                rows_before=before, rows_after=len(rows),
                affected_cells=affected_cells,
                reason=reason, detail=detail, changes=changes))

        output = io.StringIO(newline="")
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)
        content = output.getvalue().encode("utf-8")
        digest = hashlib.sha256(content).hexdigest()
        child_ref = DatasetRef(project_id=ref.project_id, dataset_id=ref.dataset_id,
                               version_id=uuid4().hex)
        serialized = [record.model_dump(mode="json") for record in records]
        self.store.save_dataset(
            child_ref, parent["name"], digest, content,
            original_content=parent["original_content"],
            parent_version_id=ref.version_id, version_kind="prepared",
            operations=serialized, source_format=parent["source_format"],
            sheet_name=parent["sheet_name"], header_row=parent["header_row"])
        return {"ref": child_ref, "parent_version_id": ref.version_id,
                "version_kind": "prepared", "sha256": digest,
                "row_count": len(rows), "operations": serialized}
