"""Accès fournisseur commun. Aucun appelant ne dépend d’un SDK fournisseur."""

from dataclasses import dataclass
import json
import os
import time
from typing import Any, Protocol

import httpx


class ModelGatewayError(RuntimeError):
    """Erreur publique sans corps HTTP ni secret fournisseur."""

    def __init__(self, message: str, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


@dataclass(frozen=True)
class ModelTurn:
    content: str | None
    tool_calls: list[dict[str, Any]]
    model: str
    usage: dict[str, int]


class Gateway(Protocol):
    def complete(self, messages: list[dict[str, Any]],
                 tools: list[dict[str, Any]] | None = None) -> ModelTurn: ...


PROVIDERS = {
    "groq": ("https://api.groq.com/openai/v1/chat/completions", "GROQ_API_KEY"),
    "deepseek": ("https://api.deepseek.com/chat/completions", "DEEPSEEK_API_KEY"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", "GEMINI_API_KEY"),
    "qwen": ("https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions", "DASHSCOPE_API_KEY"),
    "claude": ("https://api.anthropic.com/v1/messages", "ANTHROPIC_API_KEY"),
    "ollama": ("http://localhost:11434/v1/chat/completions", None),
}


@dataclass(frozen=True)
class GatewayConfig:
    provider: str
    model: str
    fallback_model: str | None = None
    timeout_seconds: float = 45
    connect_timeout_seconds: float = 10

    @classmethod
    def from_env(cls):
        provider = os.getenv("DATACOACH_PROVIDER", "").strip().lower()
        model = os.getenv("DATACOACH_MODEL", "").strip()
        fallback = os.getenv("DATACOACH_FALLBACK_MODEL", "").strip() or None
        timeout = float(os.getenv("DATACOACH_MODEL_TIMEOUT", "45"))
        if not 1 <= timeout <= 180:
            raise ModelGatewayError("DATACOACH_MODEL_TIMEOUT doit être entre 1 et 180 secondes.")
        if provider not in PROVIDERS:
            raise ModelGatewayError("Fournisseur IA absent ou non pris en charge.")
        if not model:
            raise ModelGatewayError("DATACOACH_MODEL doit préciser le modèle choisi.")
        return cls(provider, model, fallback, timeout)


class ProviderGateway:
    """Adaptateur commun pour Chat Completions et Messages API de Claude."""

    def __init__(self, config: GatewayConfig, client: httpx.Client | None = None):
        if config.provider not in PROVIDERS:
            raise ValueError("Fournisseur non pris en charge.")
        self.config = config
        self.url, key_name = PROVIDERS[config.provider]
        key = os.getenv(key_name, "").strip() if key_name else ""
        if key_name and not key:
            raise ModelGatewayError(f"Clé absente : {key_name}.")
        self.headers = ({"x-api-key": key, "anthropic-version": "2023-06-01"}
                        if config.provider == "claude" and key
                        else {"Authorization": f"Bearer {key}"} if key else {})
        self._client = client

    def _request(self, model, messages, tools):
        headers = self.headers
        if self.config.provider == "claude":
            system = "\n\n".join(m.get("content", "") for m in messages if m.get("role") == "system")
            anthropic_messages = []
            for message in messages:
                role = message.get("role")
                if role == "system":
                    continue
                if role == "tool":
                    anthropic_messages.append({"role": "user", "content": [{
                        "type": "tool_result", "tool_use_id": message.get("tool_call_id", ""),
                        "content": message.get("content", "")}]})
                    continue
                content = message.get("content") or ""
                if role == "assistant" and message.get("tool_calls"):
                    blocks = ([{"type": "text", "text": content}] if content else [])
                    for call in message["tool_calls"]:
                        fn = call.get("function") or {}
                        try:
                            tool_input = json.loads(fn.get("arguments") or "{}")
                        except (TypeError, ValueError):
                            tool_input = {}
                        blocks.append({"type": "tool_use", "id": call.get("id", ""),
                                       "name": fn.get("name", ""), "input": tool_input})
                    content = blocks
                anthropic_messages.append({"role": role, "content": content})
            payload = {"model": model, "max_tokens": 4096, "messages": anthropic_messages}
            if system:
                payload["system"] = system
            if tools:
                payload["tools"] = [{"name": tool["function"]["name"],
                                     "description": tool["function"].get("description", ""),
                                     "input_schema": tool["function"].get("parameters", {"type": "object"})}
                                    for tool in tools]
        else:
            payload = {"model": model, "messages": messages}
            if tools:
                payload.update(tools=tools, tool_choice="auto")
        try:
            if self._client is None:
                with httpx.Client(timeout=httpx.Timeout(
                        self.config.timeout_seconds,
                        connect=self.config.connect_timeout_seconds)) as client:
                    response = client.post(self.url, headers=headers, json=payload)
            else:
                response = self._client.post(self.url, headers=headers, json=payload,
                                             timeout=httpx.Timeout(
                                                 self.config.timeout_seconds,
                                                 connect=self.config.connect_timeout_seconds))
            response.raise_for_status()
            body = response.json()
            if self.config.provider == "claude":
                content_blocks = body.get("content") or []
                content = "\n".join(block.get("text", "") for block in content_blocks
                                    if block.get("type") == "text") or None
                tool_calls = [{"id": block.get("id", ""), "type": "function",
                               "function": {"name": block.get("name", ""),
                                            "arguments": json.dumps(block.get("input") or {}, ensure_ascii=False)}}
                              for block in content_blocks if block.get("type") == "tool_use"]
                usage_in = body.get("usage") or {}
                usage = {"prompt_tokens": int(usage_in.get("input_tokens", 0)),
                         "completion_tokens": int(usage_in.get("output_tokens", 0))}
                usage["total_tokens"] = usage["prompt_tokens"] + usage["completion_tokens"]
                return ModelTurn(content, tool_calls, model, usage)
            message = body["choices"][0]["message"]
            usage_in = body.get("usage") or {}
            usage = {k: int(usage_in[k]) for k in ("prompt_tokens", "completion_tokens", "total_tokens")
                     if isinstance(usage_in.get(k), (int, float))}
            return ModelTurn(message.get("content"), message.get("tool_calls") or [],
                             model, usage)
        except httpx.TimeoutException as exc:
            raise ModelGatewayError("Le fournisseur IA a dépassé le délai prévu.", retryable=True) from exc
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status == 429:
                raise ModelGatewayError("Quota ou limite de débit du fournisseur atteint.", retryable=True) from exc
            if status in (401, 403):
                raise ModelGatewayError("Accès fournisseur refusé; vérifiez la configuration de la clé.") from exc
            raise ModelGatewayError(f"Le fournisseur IA est temporairement indisponible (HTTP {status}).",
                                    retryable=status >= 500) from exc
        except httpx.HTTPError as exc:
            raise ModelGatewayError("Connexion au fournisseur impossible.", retryable=True) from exc
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise ModelGatewayError("Réponse du fournisseur IA illisible ou connexion impossible.") from exc

    def complete(self, messages, tools=None):
        primary_error = None
        for attempt in range(3):
            try:
                return self._request(self.config.model, messages, tools)
            except ModelGatewayError as exc:
                primary_error = exc
                if not exc.retryable or attempt == 2:
                    break
                time.sleep(0.4 * (2 ** attempt))
        fallback = self.config.fallback_model
        if primary_error and primary_error.retryable and fallback and fallback != self.config.model:
            return self._request(fallback, messages, tools)
        if primary_error is not None:
            raise primary_error
        raise ModelGatewayError("Le fournisseur IA est indisponible.", retryable=True)
