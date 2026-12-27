"""Authentification par jetons injectés et autorisation projet/dataset."""

import hashlib
import hmac
import json
import os
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit
from typing import Any, Protocol

from ..data.contracts import DatasetRef


SESSION_TTL_SECONDS = 86400 * 7  # 7 days
_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32


def hash_password(password: str) -> str:
    """Hash un mot de passe avec scrypt (stdlib) et sel aléatoire."""
    if not isinstance(password, str) or len(password) < 8:
        raise ValueError("Le mot de passe doit contenir au moins 8 caractères.")
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"), salt=salt,
        n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=_SCRYPT_DKLEN,
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Vérifie un mot de passe en temps constant contre une empreinte scrypt."""
    if not isinstance(password, str) or not isinstance(stored_hash, str):
        return False
    parts = stored_hash.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    try:
        n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
        salt = bytes.fromhex(parts[4])
        expected = bytes.fromhex(parts[5])
        derived = hashlib.scrypt(
            password.encode("utf-8"), salt=salt,
            n=n, r=r, p=p, dklen=len(expected),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(derived, expected)


def generate_session_token() -> str:
    """Génère un jeton de session opaque aléatoire."""
    return secrets.token_urlsafe(32)


def hash_session_token(token: str) -> str:
    """Retourne l’empreinte SHA-256 hex d’un jeton de session."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def session_expiry_iso(ttl_seconds: int = SESSION_TTL_SECONDS) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds)).isoformat()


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


class CompositeIdentityProvider:
    """Authentifie d’abord via les sessions utilisateur en base, puis via le fournisseur de secours (jetons locaux)."""

    def __init__(self, store, fallback: IdentityProvider | None = None):
        self.store = store
        self.fallback = fallback
        self.allowed_origins = set(getattr(fallback, "allowed_origins", set()))

    def _authenticate_db_token(self, token: str | None) -> str | None:
        if not token or len(token) < 20:
            return None
        session_id = hash_session_token(token)
        row = self.store.get_auth_session(session_id)
        if not row or row.get("revoked_at") is not None or not row.get("is_active", 1):
            return None
        try:
            expires_at = datetime.fromisoformat(row["expires_at"])
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
        except (ValueError, TypeError):
            return None
        if expires_at <= datetime.now(timezone.utc):
            return None
        return row["user_id"]

    @staticmethod
    def extract_token(request: Any) -> str | None:
        value = request.headers.get("authorization", "")
        scheme, _, token = value.partition(" ")
        if scheme.casefold() == "bearer" and token.strip():
            return token.strip()
        return request.cookies.get("datacoach_session")

    def authenticate_token(self, token: str | None) -> str | None:
        user_id = self._authenticate_db_token(token)
        if user_id:
            return user_id
        if self.fallback is not None and hasattr(self.fallback, "authenticate_token"):
            return self.fallback.authenticate_token(token)
        return None

    def authenticate(self, request: Any) -> str | None:
        token = self.extract_token(request)
        user_id = self._authenticate_db_token(token)
        if user_id:
            return user_id
        if self.fallback is not None:
            return self.fallback.authenticate(request)
        return None

    def authenticate_ws(self, websocket: Any) -> str | None:
        origin = websocket.headers.get("origin", "")
        if self.allowed_origins and origin not in self.allowed_origins:
            return None
        user_id = self._authenticate_db_token(websocket.cookies.get("datacoach_session"))
        if user_id:
            return user_id
        if self.fallback is not None:
            return self.fallback.authenticate_ws(websocket)
        return None


class ProjectAuthorizer:
    def __init__(self, store):
        self.store = store

    def __call__(self, user_id: str, ref: DatasetRef, write: bool = False):
        return self.store.authorize(user_id, ref, write=write)

