"""Import JSON tabulaire vers la représentation CSV canonique du workspace."""

import csv
import io
import json

MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_ROWS = 1_000_000
MAX_COLUMNS = 500
WRAPPER_KEYS = ("data", "records", "ventes", "sales")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Le JSON contient une clé répétée : {key}.")
        result[key] = value
    return result


def _cell(value):
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    return str(value)


def _record_array(value):
    return isinstance(value, list) and bool(value) and all(isinstance(row, dict) for row in value)


def canonicalize_json(raw: bytes) -> tuple[list[str], bytes, int]:
    if not raw or len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("Le JSON est vide ou dépasse 50 Mo.")
    try:
        value = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_object,
                           parse_constant=lambda item: (_ for _ in ()).throw(
                               ValueError(f"Valeur JSON non finie interdite : {item}.")))
    except UnicodeDecodeError as exc:
        raise ValueError("Le JSON doit être encodé en UTF-8.") from exc
    except json.JSONDecodeError as exc:
        raise ValueError("JSON invalide : vérifie les guillemets, virgules et crochets.") from exc

    if isinstance(value, dict):
        wrappers = [key for key in WRAPPER_KEYS if key in value]
        if len(wrappers) > 1:
            raise ValueError("Le JSON contient plusieurs enveloppes tabulaires possibles.")
        if wrappers:
            value = value[wrappers[0]]
        elif not any(isinstance(item, (dict, list)) for item in value.values()):
            value = [value]
        else:
            candidates = [item for item in value.values() if _record_array(item)]
            if len(candidates) == 1:
                value = candidates[0]
            elif len(candidates) > 1:
                raise ValueError("Le JSON contient plusieurs tableaux d’objets; indique 'data' ou 'records' pour choisir.")
            else:
                raise ValueError("JSON non tabulaire : utilise un tableau d’objets ou une enveloppe 'data', 'records' ou 'ventes'.")

    if not isinstance(value, list) or not value:
        raise ValueError("Le JSON doit contenir au moins un objet dans un tableau.")
    if len(value) > MAX_ROWS:
        raise ValueError("Le JSON dépasse la limite d’un million de lignes.")
    if not all(isinstance(row, dict) for row in value):
        raise ValueError("Chaque ligne JSON doit être un objet avec des colonnes nommées.")

    headers = []
    for row in value:
        for key in row:
            if not isinstance(key, str) or not key.strip():
                raise ValueError("Le JSON contient un nom de colonne vide ou invalide.")
            if key not in headers:
                headers.append(key)
                if len(headers) > MAX_COLUMNS:
                    raise ValueError("Le JSON dépasse la limite de 500 colonnes.")
    if not headers:
        raise ValueError("Le JSON ne contient aucune colonne.")
    if any(len(name) > 200 for name in headers):
        raise ValueError("Un nom de colonne dépasse 200 caractères.")

    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(headers)
    for row in value:
        writer.writerow([_cell(row.get(header)) for header in headers])
    canonical = output.getvalue().encode("utf-8")
    if len(canonical) > MAX_UPLOAD_BYTES:
        raise ValueError("Le JSON normalisé dépasse 50 Mo.")
    return headers, canonical, len(value)
