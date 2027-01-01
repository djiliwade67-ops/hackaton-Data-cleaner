"""Validation en amont; la politique ne remplace pas l’isolation WebAssembly."""

from pathlib import Path
import re

from ..agent.contracts import ExecuteRequest
from .resource_limits import ResourceLimits


class ExecutionDenied(ValueError):
    pass


def dataset_path(path: str | Path, allowed_root: str | Path) -> Path:
    root = Path(allowed_root).resolve(strict=True)
    selected = Path(path).resolve(strict=True)
    if not selected.is_file() or not selected.is_relative_to(root):
        raise ExecutionDenied("Le dataset doit être un fichier dans le stockage autorisé.")
    if selected.stat().st_size > 250 * 1024 * 1024:
        raise ExecutionDenied("Dataset trop volumineux pour le profil de ressources actuel.")
    return selected


def validate_request(request: ExecuteRequest, limits: ResourceLimits):
    if request.timeout_seconds > limits.timeout_seconds:
        raise ExecutionDenied("Le délai demandé dépasse la limite d’exécution.")
    code = request.code.strip()
    if not code or len(code.encode("utf-8")) > 50_000:
        raise ExecutionDenied("Code vide ou trop volumineux.")
    if request.language == "sql":
        sql = re.sub(r"--[^\n]*|/\*.*?\*/", " ", code, flags=re.S).strip()
        if ";" in sql.rstrip(";") or not re.match(r"(?is)^(select|with)\b", sql):
            raise ExecutionDenied(
                "Une seule requête SELECT ou WITH est autorisée. Regroupe les étapes dans des CTE; "
                "pour une analyse en plusieurs étapes ou un graphique, utilise Python."
            )
        if re.search(r"(?i)\b(attach|detach|install|load|copy|export|import|pragma|call|create|alter|drop|delete|insert|update|httpfs)\b", sql):
            raise ExecutionDenied("Instruction SQL non autorisée.")
    return code
