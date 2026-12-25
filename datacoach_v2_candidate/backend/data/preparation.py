"""Transformations CSV explicites créant une version enfant immuable."""

import csv
import hashlib
import io
from datetime import datetime, timezone
from uuid import uuid4

from .contracts import DatasetRef, PreparationAction, PreparationRecord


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
            if action.kind == "trim_text":
                selected = set(action.columns or header)
                unknown = selected.difference(header)
                if unknown:
                    raise ValueError("Une colonne de normalisation n’existe pas dans cette version.")
                positions = {index for index, name in enumerate(header) if name in selected}
                affected = 0
                for row_number, row in enumerate(rows, start=2):
                    for index in positions:
                        value = row[index]
                        trimmed = value.strip()
                        if trimmed != value:
                            row[index] = trimmed
                            affected += 1
                            if len(changes) < 100:
                                changes.append({"row_number": row_number, "column": header[index],
                                                "before": value, "after": trimmed})
                detail = f"Espaces en bordure retirés dans {affected} cellule(s)."
                reason = "Uniformiser les valeurs textuelles en retirant les espaces au début et à la fin, sans modifier le contenu interne."
                columns = [header[index] for index in sorted(positions)]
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
                affected = before - len(rows)
                detail = f"{affected} ligne(s) strictement dupliquée(s) retirée(s)."
                reason = "Éviter de compter plusieurs fois des lignes entièrement identiques ; les doublons partiels restent conservés."
                columns = []
            records.append(PreparationRecord(
                operation_id=uuid4().hex, actor_id=actor_id,
                created_at=datetime.now(timezone.utc).isoformat(),
                kind=action.kind, columns=columns,
                rows_before=before, rows_after=len(rows),
                affected_cells=affected if action.kind == "trim_text" else 0,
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
