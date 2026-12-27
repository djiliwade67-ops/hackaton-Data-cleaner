"""Boucle agent : inspection, analyse, exécution, vérification, réponse."""

import re
import json
import asyncio
import inspect
from dataclasses import dataclass, field
from typing import Any

from .capabilities import CapabilitySet, TOOL_SCHEMAS
from .context_builder import build_messages
from .memory import AnalyticMemory
from .model_gateway import Gateway, ModelGatewayError
from .verification import numeric_claims_supported, validate_execution

_CHART_REQUEST_RE = re.compile(
    r"\b(diagramm?e?|graphique|graphe|figure|courbe|histogramm?e?|camembert|anneau|"
    r"barres?|visualis\w*|nuage\s+de\s+points|chart|plot|histogram|scatter|donut|pie|"
    r"bar\s+chart|barplot|boxplot|violinplot|countplot|histplot|kdeplot|lineplot|"
    r"scatterplot|regplot|heatmap|pairplot|seaborn|matplotlib)\b",
    re.IGNORECASE,
)
_ASCII_CHART_RE = re.compile(r"[█▓▒░■▪]{3,}")


@dataclass
class AgentResponse:
    answer: str
    status: str
    evidence: list[dict[str, Any]] = field(default_factory=list)
    operations: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    model_usage: dict[str, dict[str, int]] = field(default_factory=dict)
    models_used: list[str] = field(default_factory=list)


class Orchestrator:
    def __init__(self, gateway: Gateway, capabilities: CapabilitySet,
                 memory: AnalyticMemory, max_steps: int = 8):
        self.gateway = gateway
        self.capabilities = capabilities
        self.memory = memory
        self.max_steps = max(1, min(max_steps, 12))

    async def run(self, question: str, inspection: dict[str, Any] | None = None):
        conversation = [{"role": t.role, "content": t.content}
                        for t in self.memory.conversation]
        messages = build_messages(question, inspection,
                                  memory=self.memory.context(),
                                  prior_results=self.memory.operations[-8:],
                                  conversation=conversation)
        evidence: list[dict[str, Any]] = []
        operations: list[dict[str, Any]] = []
        warnings: list[str] = []
        models_used: list[str] = []
        request_usage: dict[str, dict[str, int]] = {}
        wants_chart = bool(_CHART_REQUEST_RE.search(question or ""))
        chart_nudged = False
        try:
            for _ in range(self.max_steps):
                turn = await asyncio.to_thread(self.gateway.complete, messages, TOOL_SCHEMAS)
                if turn.model not in models_used:
                    models_used.append(turn.model)
                self.memory.record_model_turn(turn.model, turn.usage)
                totals = request_usage.setdefault(turn.model, {"prompt_tokens": 0,
                                                               "completion_tokens": 0,
                                                               "total_tokens": 0})
                for key in totals:
                    value = turn.usage.get(key, 0)
                    if isinstance(value, int) and value >= 0:
                        totals[key] += value
                calls = turn.tool_calls
                if not calls:
                    answer = (turn.content or "").strip()
                    if not answer:
                        raise ModelGatewayError("Le modèle a renvoyé une réponse vide.")
                    has_coded_chart = any(
                        op.get("status") == "succeeded" and bool(op.get("charts"))
                        for op in operations
                    )
                    if (wants_chart or _ASCII_CHART_RE.search(answer)) and not has_coded_chart and not chart_nudged:
                        chart_nudged = True
                        messages.append({"role": "assistant", "content": answer})
                        messages.append({
                            "role": "user",
                            "content": (
                                "Ne dessine aucun graphique en texte ou ASCII. Appelle obligatoirement "
                                "l’outil execute_analysis avec du code Python sur `df` utilisant "
                                "`seaborn` (`sns`) ou `matplotlib.pyplot` (`plt`) : "
                                "`fig, ax = plt.subplots(figsize=(8.5, 4.8))`, titre clair, "
                                "axes étiquetés, `plt.tight_layout()` (sans `plt.savefig()` ni `plt.close()`). "
                                "Puis réponds brièvement en texte seul pour expliquer la figure."
                            ),
                        })
                        continue
                    answer = "\n".join(
                        line for line in answer.splitlines()
                        if not _ASCII_CHART_RE.search(line)
                    ).strip() or "La visualisation interactive a été générée dans le panneau dédié."
                    if not numeric_claims_supported(answer, evidence):
                        warnings.append("Certains chiffres de la réponse ne figurent pas directement dans les preuves; consultez les résultats structurés pour les vérifier.")
                    failed = [operation for operation in operations if operation.get("status") == "failed"]
                    if failed:
                        warnings.append("Au moins une exécution a échoué; les résultats correspondants ne sont pas présentés comme vérifiés.")
                    self.memory.append_turn("user", question)
                    self.memory.append_turn("assistant", answer)
                    return AgentResponse(answer, "succeeded" if not warnings and not failed else "needs_review",
                                         evidence, operations, warnings,
                                         request_usage, models_used)

                messages.append({"role": "assistant", "content": turn.content or "",
                                 "tool_calls": calls})
                for call in calls:
                    fn = call.get("function") or {}
                    name = fn.get("name", "")
                    call_id = call.get("id", "")
                    try:
                        arguments = json.loads(fn.get("arguments") or "{}")
                        result = self.capabilities.call(name, arguments)
                        if inspect.isawaitable(result):
                            result = await result
                        if name == "execute_analysis":
                            from .contracts import ExecutionResult
                            result = ExecutionResult.model_validate(result)
                            result = validate_execution(result, self.capabilities.ref)
                            operation = result.model_dump(mode="json")
                            operations.append(operation)
                            evidence.append(operation)
                            self.memory.record_operation(operation)
                        elif name == "inspect_dataset":
                            if hasattr(result, "model_dump"):
                                result = result.model_dump(mode="json")
                            evidence.append({"inspection": result})
                            inspection = result
                        tool_content = self.capabilities.tool_result(result)
                    except (ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
                        tool_content = json.dumps({"status": "failed", "error": str(exc)[:300]},
                                                  ensure_ascii=False)
                    except Exception:
                        # Ne pas exposer de trace, chemin, secret ou contenu interne au modèle.
                        tool_content = json.dumps({"status": "failed",
                                                   "error": "La capacité a échoué; aucun résultat n’est disponible."},
                                                  ensure_ascii=False)
                    messages.append({"role": "tool", "tool_call_id": call_id,
                                     "content": tool_content[:20_000]})
            warnings.append("Nombre maximal d’étapes atteint.")
            return AgentResponse("L’analyse n’a pas produit de réponse finale vérifiée.",
                                 "needs_review", evidence, operations, warnings,
                                 request_usage, models_used)
        except ModelGatewayError as exc:
            return AgentResponse(str(exc), "failed", evidence, operations, warnings,
                                 request_usage, models_used)
