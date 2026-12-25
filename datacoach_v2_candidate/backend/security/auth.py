"""Authentification par jetons injectés et autorisation projet/dataset."""

import hashlib
import hmac
import json
import os
from urllib.parse import urlsplit
from typing import Any, Protocol

from ..data.contracts import DatasetRef


class IdentityProvider(Protocol):
    def authenticate(self, request: Any) -> str | None: ...
    def authenticate_ws(self, websocket: Any) -> str | None: ...


class TokenIdentityProvider:
    """Vérifie des jetons serveur; aucun jeton ni en-tête n’est journalisé."""

    def __init__(self, token_to_user: dict[str, str], allowed_origins: set[str]):
        if not token_to_user:
            raise ValueError("Configure au moins un jeton d’accès.")
        self._digests = [(hashlib.sha256(token.encode("utf-8")).digest(), user_id)
                         for token, user_id in token_to_user.items()
                         if len(token) >= 32 and user_id]
        if not self._digests:
            raise ValueError("Chaque jeton configuré doit contenir au moins 32 caractères.")
        self.allowed_origins = {self._validate_origin(origin) for origin in allowed_origins}
        if not self.allowed_origins:
            raise ValueError("Configure DATACOACH_ALLOWED_ORIGINS pour le WebSocket.")

    @staticmethod
    def _validate_origin(origin: str):
        parsed = urlsplit(origin)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.path \
                or parsed.query or parsed.fragment:
            raise ValueError("Origine autorisée invalide.")
        return f"{parsed.scheme}://{parsed.netloc}"

    @classmethod
    def from_env(cls):
        raw = os.getenv("DATACOACH_ACCESS_TOKENS_JSON", "")
        try:
            entries = json.loads(raw)
        except (TypeError, ValueError) as exc:
            raise ValueError("DATACOACH_ACCESS_TOKENS_JSON doit être un tableau JSON.") from exc
        if not isinstance(entries, list):
            raise ValueError("DATACOACH_ACCESS_TOKENS_JSON doit être un tableau JSON.")
        mapping = {}
        for item in entries:
            if isinstance(item, dict) and isinstance(item.get("token"), str) \
                    and isinstance(item.get("user_id"), str):
                mapping[item["token"]] = item["user_id"]
        origins = {value.strip() for value in os.getenv("DATACOACH_ALLOWED_ORIGINS", "").split(",")
                   if value.strip()}
        return cls(mapping, origins)

    def _user(self, token: str | None):
        if not token:
            return None
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        user_id = None
        for expected, candidate in self._digests:
            if hmac.compare_digest(digest, expected):
                user_id = candidate
        return user_id

    def authenticate_token(self, token: str | None):
        """Valide un jeton serveur pour le bootstrap de session locale."""
        return self._user(token)

    def authenticate(self, request):
        value = request.headers.get("authorization", "")
        scheme, _, token = value.partition(" ")
        if scheme.casefold() == "bearer" and token.strip():
            return self._user(token.strip())
        return self._user(request.cookies.get("datacoach_session"))

    def authenticate_ws(self, websocket):
        # Refuse le cross-site WebSocket; le token reste en cookie, jamais en URL.
        origin = websocket.headers.get("origin", "")
        if origin not in self.allowed_origins:
            return None
        return self._user(websocket.cookies.get("datacoach_session"))


class ProjectAuthorizer:
    def __init__(self, store):
        self.store = store

    def __call__(self, user_id: str, ref: DatasetRef, write: bool = False):
        return self.store.authorize(user_id, ref, write=write)

