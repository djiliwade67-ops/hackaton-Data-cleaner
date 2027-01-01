"""Vérification légère des résultats avant de les présenter comme preuves."""

import re
import unicodedata
from typing import Any

from .contracts import DatasetRef, ExecutionResult

_NUMBER = re.compile(r"(?<![\w])[-+]?(?:\d{1,3}(?:[ ,.]\d{3})+|\d+)(?:[.,]\d+)?(?:e[-+]?\d+)?\s*%?(?![\w])", re.I)


def _numbers(value: Any):
    if isinstance(value, bool) or value is None:
        return []
    if isinstance(value, (int, float)):
        return [(float(value), False)]
    if isinstance(value, str):
        result = []
        for token in _NUMBER.findall(value):
            is_percent = token.strip().endswith("%")
            cleaned = token.strip().rstrip("%").replace(" ", "").replace("\u00a0", "").replace("\u202f", "")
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
                result.append((number, is_percent))
            except ValueError:
                pass
        return result
    if isinstance(value, dict):
        return [number for item in value.values() for number in _numbers(item)]
    if isinstance(value, (list, tuple)):
        return [number for item in value for number in _numbers(item)]
    return []


def _label_tokens(text: Any) -> set[str]:
    if not isinstance(text, str):
        return set()
    normalized = unicodedata.normalize("NFKD", text.casefold())
    normalized = "".join(char for char in normalized if not unicodedata.combining(char))
    words = re.findall(r"[a-z0-9]+", normalized)
    aliases = {"moyenne": "mean", "average": "mean", "avg": "mean", "somme": "total",
               "part": "share", "taux": "share", "proportion": "share", "pourcentage": "share",
               "percentage": "share", "percent": "share", "nombre": "count", "effectif": "count",
               "observation": "count", "observations": "count", "enregistrement": "count",
               "enregistrements": "count", "passager": "count", "passagers": "count",
               "lignes": "count", "rows": "count", "revenus": "revenue", "revenu": "revenue",
               "ventes": "sales", "vente": "sales", "montant": "amount", "median": "median",
               "minimum": "minimum", "maximum": "maximum"}
    stop = {"a", "au", "aux", "de", "des", "du", "en", "et", "la", "le", "les", "un", "une",
            "dans", "pour", "par", "sur", "est", "sont", "que", "qui", "the", "and", "of", "in",
            "for", "is", "value", "result", "results", "point", "points", "x", "y", "unit", "label"}
    return {aliases.get(word, word) for word in words if word not in stop}


def _labelled_numbers(value: Any, labels: set[str] | None = None):
    labels = labels or set()
    if isinstance(value, bool) or value is None:
        return []
    if isinstance(value, (int, float)):
        return [(float(value), False, labels)]
    if isinstance(value, str):
        if _NUMBER.fullmatch(value.strip()):
            return [(number, is_percent, labels) for number, is_percent in _numbers(value)]
        return []
    if isinstance(value, dict):
        descriptions = set(labels)
        for key in ("label", "title", "name", "metric", "x_label", "y_label", "unit"):
            descriptions |= _label_tokens(value.get(key))
        found = []
        ignored = {"code", "duration_ms", "resources", "parameters", "ref", "filters", "exclusions",
                   "warnings", "operation_id", "status", "label", "title", "name", "metric", "x_label",
                   "y_label", "unit"}
        for key, item in value.items():
            if key in ignored:
                continue
            found.extend(_labelled_numbers(item, descriptions | _label_tokens(str(key))))
        return found
    if isinstance(value, (list, tuple)):
        return [entry for item in value for entry in _labelled_numbers(item, labels)]
    return []


def _answer_claims(answer: str):
    claims = []
    for match in _NUMBER.finditer(answer):
        start = max(answer.rfind(mark, 0, match.start()) for mark in ".!?;\n") + 1
        ends = [position for mark in ".!?;\n" if (position := answer.find(mark, match.end())) >= 0]
        end = min(ends) if ends else len(answer)
        claims.extend((number, is_percent, _label_tokens(answer[start:end]))
                      for number, is_percent in _numbers(match.group()))
    return claims


def numeric_claims_supported(answer: str, evidence: list[dict[str, Any]]) -> bool:
    supported = []
    for item in evidence:
        if not isinstance(item, dict) or item.get("status") != "succeeded":
            continue
        for key in ("results", "kpis", "charts"):
            supported.extend(_labelled_numbers(item.get(key)))
    claims = _answer_claims(answer)
    if claims and not supported:
        return False
    distinct_values = {round(value, 12) for value, _, _ in supported}

    def matches(claim: float, claim_is_percent: bool, value: float, value_is_percent: bool) -> bool:
        claim_forms = (claim, claim / 100) if claim_is_percent else (claim,)
        value_forms = (value, value / 100) if value_is_percent else (value,)
        return any(abs(candidate - proven) <= max(1e-8, abs(proven) * 1e-8)
                   for candidate in claim_forms for proven in value_forms)

    for claim, claim_is_percent, claim_labels in claims:
        for value, value_is_percent, value_labels in supported:
            if not matches(claim, claim_is_percent, value, value_is_percent):
                continue
            if claim_labels and value_labels and claim_labels & value_labels:
                break
            if not value_labels and len(distinct_values) == 1:
                break
        else:
            return False
    return True


_CAUSAL_CLAIM = re.compile(
    r"\b(?:cause(?:s|d)?|caus(?:e|es|ed|al|ale|aux|ales|é|ée|és|ées)|"
    r"provoqu(?:e|ent|é|ée|és|ées)|entra(?:î|i)ne(?:nt|d|s)?|"
    r"explique(?:nt|d|s)?|résult(?:e|ent|at|ats) de|"
    r"(?:à cause de|en raison de|dû à|due to|because of)|"
    r"caused by|leads? to|results? in|drives?)\b",
    re.IGNORECASE,
)
_CAUSAL_CAVEAT = re.compile(
    r"\b(?:ne\s+permet(?:tent)?\s+pas\s+de\s+(?:conclure|démontrer|prouver|déterminer)"
    r"|(?:pas|aucune?)\s+(?:de\s+)?(?:conclusion|preuve)\s+causal|"
    r"(?:no|not)\s+(?:causal\s+)?(?:conclusion|evidence|proof)|"
    r"cannot\s+(?:establish|prove|show)\s+(?:a\s+)?caus)",
    re.IGNORECASE,
)


def sanitize_answer(answer: str, evidence: list[dict[str, Any]]) -> tuple[str, list[str]]:
    """Retire les phrases contenant des chiffres non prouvés ou une causalité affirmée."""
    if not answer.strip():
        return answer, []
    pieces = re.split(r"(?<=[.!?;])\s+|\n+", answer.strip())
    kept: list[str] = []
    reasons: set[str] = set()
    for piece in pieces:
        candidate = piece.strip()
        if not candidate:
            continue
        if _CAUSAL_CLAIM.search(candidate) and not _CAUSAL_CAVEAT.search(candidate):
            reasons.add("causal")
            continue
        if _answer_claims(candidate) and not numeric_claims_supported(candidate, evidence):
            reasons.add("numeric")
            continue
        kept.append(candidate)
    if reasons and not kept:
        kept.append("Je ne peux pas confirmer cette affirmation à partir des preuves d’exécution disponibles.")
    return "\n".join(kept), sorted(reasons)


def validate_execution(result: ExecutionResult, expected_ref: DatasetRef) -> ExecutionResult:
    if result.ref != expected_ref:
        raise ValueError("La preuve d’exécution appartient à une autre version du dataset.")
    if result.status == "succeeded" and result.error is not None:
        raise ValueError("Une exécution réussie ne peut pas contenir une erreur.")
    if result.status == "failed" and result.error is None:
        raise ValueError("Une exécution échouée doit fournir une erreur structurée.")
    return result
