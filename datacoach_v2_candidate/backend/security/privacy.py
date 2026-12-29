"""Masquage local d'identifiants avant les appels à un fournisseur IA."""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any


_SENSITIVE_WORDS = {
    "nom", "prenom", "name", "firstname", "lastname", "surname",
    "fullname", "email", "mail", "telephone", "phone", "mobile",
    "adresse", "address", "birth", "naissance", "dob", "passport",
    "passeport", "ssn", "iban", "account", "compte", "carte", "card",
    "cni", "cin", "identite", "identity", "socialsecurity", "client",
    "customer", "person", "personne", "utilisateur", "user",
}
_PERSONAL_ID_PREFIXES = (
    "client", "customer", "user", "utilisateur", "person", "personne",
    "patient", "employee", "employe", "member", "membre", "contact",
    "account", "compte", "owner", "buyer", "seller", "student",
    "etudiant", "citizen", "citoyen", "subscriber", "abonne", "profile",
    "profil", "national", "tax", "fiscal", "passport", "passeport",
    "cni", "cin", "ssn", "nif", "ninea",
)
_EMAIL_RE = re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b")
_CARD_RE = re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")
# Exiger au moins neuf chiffres pour éviter de confondre les montants formatés
# (par ex. "270 350 FCFA") avec un téléphone. Les téléphones sénégalais
# et les numéros internationaux usuels dépassent ce seuil.
_PHONE_RE = re.compile(r"(?<!\w)(?:\+\d{1,3}[\s().-]?)?(?:\d[\s().-]?){8,14}\d(?!\w)")
_MAX_VALUES = 5_000


def _normalized_words(value: str) -> list[str]:
    plain = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode().lower()
    return re.findall(r"[a-z0-9]+", plain)


def _is_sensitive_column(name: str) -> bool:
    words = _normalized_words(name)
    joined = "".join(words)
    if any(word in _SENSITIVE_WORDS for word in words):
        return True
    # Cibler uniquement les identifiants de personnes/comptes (client_id, user_id, etc.)
    # afin d'éviter les faux positifs sur des IDs de référence publics (market_id, commodity_id, product_id).
    if joined.endswith("id") and len(joined) > 2:
        prefix = joined[:-2]
        return any(prefix == token or prefix.startswith(token) for token in _PERSONAL_ID_PREFIXES)
    return False


@dataclass
class LocalPrivacyFilter:
    """Pseudonymise les données personnelles avant leur envoi au modèle."""

    sensitive_columns: list[str] = field(default_factory=list)
    values: list[str] = field(default_factory=list)
    value_tokens: dict[str, str] = field(default_factory=dict)
    warning_reason: str | None = None
    _word_values: re.Pattern[str] | None = field(default=None, repr=False)
    _literal_values: re.Pattern[str] | None = field(default=None, repr=False)

    @staticmethod
    def _value_key(value: str) -> str:
        # Identifiants textuels (notamment les courriels) ne doivent pas recevoir
        # des pseudonymes différents selon la casse ou les espaces en bordure.
        return unicodedata.normalize("NFC", value).strip().casefold()

    def _token_for(self, value: str) -> str:
        key = self._value_key(value)
        if key not in self.value_tokens:
            self.value_tokens[key] = f"[VALEUR_{len(self.value_tokens) + 1:04d}]"
        return self.value_tokens[key]

    @classmethod
    def from_csv_bytes(cls, content: bytes) -> "LocalPrivacyFilter":
        guard = cls()
        try:
            text = content.decode("utf-8-sig")
            reader = csv.DictReader(io.StringIO(text, newline=""))
            if not reader.fieldnames:
                raise ValueError("en-tête CSV absent")
            guard.sensitive_columns = [name for name in reader.fieldnames if _is_sensitive_column(name)]
            if not guard.sensitive_columns:
                return guard
            values: list[str] = []
            seen: set[str] = set()
            for row in reader:
                for column in guard.sensitive_columns:
                    value = (row.get(column) or "").strip()
                    if not value:
                        continue
                    key = guard._value_key(value)
                    if key in seen:
                        continue
                    if len(values) >= _MAX_VALUES:
                        guard.warning_reason = (
                            "Le fichier contient beaucoup de valeurs personnelles. "
                            "Les colonnes identifiantes des résultats structurés seront pseudonymisées; "
                            "vérifie les sorties avant de partager l’analyse."
                        )
                        break
                    seen.add(key)
                    values.append(value)
                    guard._token_for(value)
                if guard.warning_reason:
                    break
            guard.values = sorted(values, key=len, reverse=True)
            word_values = [value for value in guard.values if value.isalnum()]
            literal_values = [value for value in guard.values if not value.isalnum()]
            if word_values:
                alternatives = "|".join(re.escape(value) for value in word_values)
                guard._word_values = re.compile(
                    r"(?<!\w)(?:" + alternatives + r")(?!\w)", re.IGNORECASE
                )
            if literal_values:
                alternatives = "|".join(re.escape(value) for value in literal_values)
                guard._literal_values = re.compile(alternatives)
        except (UnicodeDecodeError, csv.Error, ValueError):
            guard.warning_reason = (
                "Le fichier n’a pas pu être entièrement vérifié. Les motifs connus "
                "(courriels et numéros) seront masqués, mais vérifie les données avant partage."
            )
        return guard

    @property
    def has_sensitive_columns(self) -> bool:
        return bool(self.sensitive_columns)

    def redact_text(self, value: str) -> str:
        text = _EMAIL_RE.sub(lambda match: self._token_for(match.group(0)), value)
        text = _CARD_RE.sub(lambda match: self._token_for(match.group(0)), text)
        text = _PHONE_RE.sub(lambda match: self._token_for(match.group(0)), text)
        if self._word_values:
            text = self._word_values.sub(lambda match: self._token_for(match.group(0)), text)
        if self._literal_values:
            text = self._literal_values.sub(lambda match: self._token_for(match.group(0)), text)
        return text

    def redact_tool_result(self, value: Any) -> Any:
        """Retire les champs sensibles des résultats structurés avant leur renvoi au modèle."""
        if hasattr(value, "model_dump"):
            value = value.model_dump(mode="json")
        if not self.sensitive_columns:
            return self.redact_object(value)
        sensitive_names = {"".join(_normalized_words(name))
                           for name in self.sensitive_columns}

        def clean(item: Any, pseudonymize_strings: bool = False) -> Any:
            if isinstance(item, str):
                return self._token_for(item) if pseudonymize_strings else self.redact_text(item)
            if isinstance(item, list):
                return [clean(child, pseudonymize_strings) for child in item]
            if isinstance(item, tuple):
                return [clean(child, pseudonymize_strings) for child in item]
            if not isinstance(item, dict):
                return item

            columns = item.get("columns")
            sensitive_indexes = set()
            if isinstance(columns, list):
                sensitive_indexes = {
                    index for index, column in enumerate(columns)
                    if "".join(_normalized_words(str(column))) in sensitive_names
                }
            result: dict[str, Any] = {}
            for key, child in item.items():
                key_name = "".join(_normalized_words(str(key)))
                if key_name in sensitive_names:
                    if isinstance(child, (dict, list, tuple)):
                        result[key] = clean(child, True)
                    else:
                        result[key] = self._token_for(str(child)) if child is not None else None
                elif key == "rows" and sensitive_indexes and isinstance(child, list):
                    result[key] = [
                        [self._token_for(str(cell)) if index in sensitive_indexes and cell is not None
                         else None if index in sensitive_indexes
                         else clean(cell, False)
                         for index, cell in enumerate(row)] if isinstance(row, list)
                        else clean(row, False)
                        for row in child
                    ]
                elif key == "output":
                    result[key] = "[TEXTE LIBRE MASQUE]"
                elif key in {"charts", "kpis"}:
                    # Préserver les nombres agrégés des KPI et des graphiques.
                    # redact_text masque toujours les identifiants connus, tandis
                    # que pseudonymize_strings=True transformerait aussi les montants.
                    result[key] = clean(child, False)
                elif key == "results" and isinstance(child, (str, list, tuple)):
                    result[key] = clean(child, True)
                elif key == "results" and isinstance(child, dict) and not (
                    isinstance(child.get("columns"), list) and isinstance(child.get("rows"), list)
                ):
                    result[key] = clean(child, True)
                else:
                    result[key] = clean(child, pseudonymize_strings)
            return result

        return clean(value)

    def redact_object(self, value: Any) -> Any:
        if isinstance(value, str):
            return self.redact_text(value)
        if isinstance(value, list):
            return [self.redact_object(item) for item in value]
        if isinstance(value, tuple):
            return tuple(self.redact_object(item) for item in value)
        if isinstance(value, dict):
            return {self.redact_text(str(key)): self.redact_object(item)
                    for key, item in value.items()}
        return value
