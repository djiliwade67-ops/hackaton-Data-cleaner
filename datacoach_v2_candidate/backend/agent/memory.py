"""État analytique de reprise; les dépôts durables sont injectés par storage/."""

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class ConversationTurn:
    role: str
    content: str


@dataclass
class AnalyticMemory:
    project_id: str
    dataset_id: str | None = None
    version_id: str | None = None
    semantic_map: dict[str, Any] = field(default_factory=dict)
    filters: list[dict[str, Any]] = field(default_factory=list)
    operations: list[dict[str, Any]] = field(default_factory=list)
    discoveries: list[dict[str, Any]] = field(default_factory=list)
    conversation: list[ConversationTurn] = field(default_factory=list)
    model_usage: dict[str, dict[str, int]] = field(default_factory=dict)
    models_used: list[str] = field(default_factory=list)

    def append_turn(self, role: str, content: str):
        if role not in {"user", "assistant"}:
            raise ValueError("Rôle de conversation invalide.")
        self.conversation.append(ConversationTurn(role, content[:6000]))
        self.conversation = self.conversation[-200:]

    def record_operation(self, operation: dict[str, Any]):
        """Garde un historique borné de preuves liées à la version active."""
        if operation.get("ref", {}).get("version_id") != self.version_id:
            raise ValueError("Impossible de mémoriser une opération d’une autre version.")
        self.operations.append(operation)
        self.operations = self.operations[-30:]
        filters = operation.get("filters") or []
        if filters:
            self.filters = (self.filters + filters)[-30:]

    def context(self):
        return {
            "project_id": self.project_id,
            "dataset_id": self.dataset_id,
            "version_id": self.version_id,
            "semantic_map": self.semantic_map,
            "filters": self.filters[-20:],
            "operations": self.operations[-8:],
            "discoveries": self.discoveries[-8:],
        }

    def record_model_turn(self, model: str, usage: dict[str, int]):
        model = model[:120]
        if model not in self.models_used:
            self.models_used.append(model)
            self.models_used = self.models_used[-12:]
        totals = self.model_usage.setdefault(model, {"prompt_tokens": 0,
                                                      "completion_tokens": 0,
                                                      "total_tokens": 0})
        for key in totals:
            value = usage.get(key, 0)
            if isinstance(value, int) and value >= 0:
                totals[key] += value
        if len(self.model_usage) > 12:
            oldest = next(iter(self.model_usage))
            if oldest != model:
                self.model_usage.pop(oldest, None)


class MemoryRepository(Protocol):
    def load(self, project_id: str, dataset_id: str | None) -> Any: ...
    def save(self, memory: AnalyticMemory) -> Any: ...


class VolatileMemoryRepository:
    """Dépôt en mémoire pour développement; ne prétend pas être persistant."""

    def __init__(self):
        self._items: dict[tuple[str, str | None], AnalyticMemory] = {}

    def load(self, project_id, dataset_id):
        return self._items.get((project_id, dataset_id))

    def save(self, memory):
        self._items[(memory.project_id, memory.dataset_id)] = memory
