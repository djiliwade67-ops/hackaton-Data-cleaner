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


def _describe_tool_call(name: str, arguments: dict[str, Any]) -> str:
    if name == "inspect_dataset":
        return "Inspection du schéma et du profil du dataset"
    if name == "plan_charts":
        return "Diagnostic statistique et sélection des graphiques pertinents"
    if name == "execute_analysis":
        lang = str(arguments.get("language") or "python").lower()
        code = str(arguments.get("code") or "")
        if lang == "sql":
            first_line = " ".join(code.strip().splitlines())[:68]
            return f"SQL : {first_line}" if first_line else "Exécution d’une requête SQL"
        # Python : identifier précisément ce que le code réel fait
        patterns = [
            (r"sns\.heatmap|corr_mat|\.corr\(", "Matrice de corrélation (heatmap)"),
            (r"sns\.violinplot", "Graphique Violinplot (Seaborn)"),
            (r"sns\.boxplot", "Graphique Boxplot (Seaborn)"),
            (r"sns\.regplot", "Régression / nuage de points (Seaborn)"),
            (r"sns\.scatterplot|\.scatter\(", "Nuage de points (scatter)"),
            (r"sns\.histplot|\.hist\(", "Histogramme de distribution"),
            (r"sns\.lineplot|fill_between", "Courbe temporelle"),
            (r"\.pie\(", "Diagramme en anneau / camembert"),
            (r"sns\.countplot", "Graphique de comptage (countplot)"),
            (r"sns\.barplot|\.barh\(", "Graphique en barres"),
            (r"\.bar\(", "Graphique en barres verticales"),
            (r"plt\.subplots|plt\.figure", "Génération d’une figure Matplotlib"),
            (r"\.groupby\(", "Calcul d’agrégation par groupe (groupby)"),
            (r"\.describe\(", "Statistiques descriptives (describe)"),
            (r"value_counts\(", "Comptage des modalités (value_counts)"),
        ]
        found: list[str] = []
        for pattern, desc in patterns:
            if re.search(pattern, code):
                found.append(desc)
                if len(found) >= 2:
                    break
        if found:
            return f"Python : {' · '.join(found)}"
        return "Exécution de code Python sur le DataFrame"
    return f"Appel outil : {name}" if name else "Action de l’agent"


class Orchestrator:
    def __init__(self, gateway: Gateway, capabilities: CapabilitySet,
                 memory: AnalyticMemory, max_steps: int = 6, privacy_filter=None):
        self.gateway = gateway
        self.capabilities = capabilities
        self.memory = memory
        self.max_steps = max(1, min(max_steps, 12))
        self.privacy_filter = privacy_filter

    async def _emit(self, on_event, payload: dict[str, Any]) -> None:
        if not on_event:
            return
        try:
            res = on_event(payload)
            if inspect.isawaitable(res):
                await res
        except Exception:
            pass

    async def run(self, question: str, inspection: dict[str, Any] | None = None, on_event=None):
        conversation = [{"role": t.role, "content": t.content}
                        for t in self.memory.conversation]
        messages = build_messages(question, inspection,
                                  memory=self.memory.context(),
                                  prior_results=self.memory.operations[-8:],
                                  conversation=conversation)
        evidence: list[dict[str, Any]] = []
        operations: list[dict[str, Any]] = []
        warnings: list[str] = []
        if self.privacy_filter and self.privacy_filter.has_sensitive_columns:
            warnings.append(
                f"{len(self.privacy_filter.sensitive_columns)} colonne(s) personnelle(s) détectée(s); "
                "les valeurs sont filtrées localement avant les appels au modèle."
            )
        if self.privacy_filter and self.privacy_filter.warning_reason:
            warnings.append(self.privacy_filter.warning_reason)
        models_used: list[str] = []
        request_usage: dict[str, dict[str, int]] = {}
        wants_chart = bool(_CHART_REQUEST_RE.search(question or ""))
        chart_nudged = False
        failed_execution_count = 0
        last_execution_error = ""
        recovered_execution_error = False
        try:
            for step_idx in range(self.max_steps):
                if step_idx > 0:
                    await self._emit(on_event, {
                        "id": f"llm_{step_idx}",
                        "label": "Analyse des résultats obtenus",
                        "status": "active",
                    })
                outbound_messages = (self.privacy_filter.redact_object(messages)
                                     if self.privacy_filter else messages)
                turn = await asyncio.to_thread(self.gateway.complete, outbound_messages, TOOL_SCHEMAS)
                if step_idx > 0:
                    await self._emit(on_event, {
                        "id": f"llm_{step_idx}",
                        "label": "Analyse des résultats obtenus",
                        "status": "done",
                    })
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
                    if self.privacy_filter:
                        answer = self.privacy_filter.redact_text(answer)
                    if not answer:
                        raise ModelGatewayError("Le modèle a renvoyé une réponse vide.")
                    has_coded_chart = any(
                        op.get("status") == "succeeded" and bool(op.get("charts"))
                        for op in operations
                    )
                    failed_chart_attempt = any(
                        op.get("status") == "failed"
                        and re.search(r"plt\.|sns\.|charts\.append", str(op.get("code") or ""))
                        for op in operations
                    )
                    if ((wants_chart or _ASCII_CHART_RE.search(answer)) and not has_coded_chart
                            and not failed_chart_attempt and not chart_nudged):
                        chart_nudged = True
                        await self._emit(on_event, {
                            "id": "chart_nudge",
                            "label": "Demande d’une figure Matplotlib / Seaborn réelle",
                            "status": "active",
                        })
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
                        await self._emit(on_event, {
                            "id": "chart_nudge",
                            "label": "Demande d’une figure Matplotlib / Seaborn réelle",
                            "status": "done",
                        })
                        continue
                    answer = "\n".join(
                        line for line in answer.splitlines()
                        if not _ASCII_CHART_RE.search(line)
                    ).strip() or "La visualisation interactive a été générée dans le panneau dédié."
                    if evidence:
                        await self._emit(on_event, {
                            "id": "verify_numbers",
                            "label": "Vérification des chiffres avec les sorties réelles",
                            "status": "active",
                        })
                    if not numeric_claims_supported(answer, evidence):
                        warnings.append("Certains chiffres de la réponse ne figurent pas directement dans les preuves; consultez les résultats structurés pour les vérifier.")
                    if evidence:
                        await self._emit(on_event, {
                            "id": "verify_numbers",
                            "label": "Vérification des chiffres avec les sorties réelles",
                            "status": "done",
                        })
                    if recovered_execution_error and failed_execution_count == 0:
                        warnings.append("Une tentative a échoué puis a été corrigée; la réponse finale repose sur une exécution réussie.")
                    blocking_warnings = [warning for warning in warnings
                                         if not warning.startswith("Une tentative a échoué puis a été corrigée;")]
                    stored_question = (self.privacy_filter.redact_text(question)
                                       if self.privacy_filter else question)
                    self.memory.append_turn("user", stored_question)
                    self.memory.append_turn("assistant", answer)
                    return AgentResponse(answer, "succeeded" if not blocking_warnings else "needs_review",
                                         evidence, operations, warnings,
                                         request_usage, models_used)

                messages.append({"role": "assistant", "content": turn.content or "",
                                 "tool_calls": calls})
                for call_idx, call in enumerate(calls):
                    fn = call.get("function") or {}
                    name = fn.get("name", "")
                    call_id = call.get("id", "")
                    event_id = call_id or f"tool_{step_idx}_{call_idx}"
                    try:
                        arguments = json.loads(fn.get("arguments") or "{}")
                    except (ValueError, TypeError, json.JSONDecodeError):
                        arguments = {}
                    step_label = _describe_tool_call(name, arguments)
                    await self._emit(on_event, {
                        "id": event_id,
                        "label": step_label,
                        "status": "active",
                    })
                    try:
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
                            op_status = operation.get("status")
                            duration_ms = operation.get("duration_ms")
                            detail = ""
                            if op_status == "failed":
                                err = operation.get("error") or {}
                                detail = str(err.get("message") or "échec d’exécution")[:120]
                                failed_execution_count += 1
                                last_execution_error = detail
                            elif isinstance(duration_ms, (int, float)) and duration_ms > 0:
                                if failed_execution_count:
                                    recovered_execution_error = True
                                failed_execution_count = 0
                                last_execution_error = ""
                                detail = f"{duration_ms / 1000:.1f} s" if duration_ms >= 1000 else f"{int(duration_ms)} ms"
                            else:
                                if failed_execution_count:
                                    recovered_execution_error = True
                                failed_execution_count = 0
                                last_execution_error = ""
                            await self._emit(on_event, {
                                "id": event_id,
                                "label": step_label,
                                "status": "error" if op_status == "failed" else "done",
                                "detail": detail,
                            })
                        elif name == "inspect_dataset":
                            if hasattr(result, "model_dump"):
                                result = result.model_dump(mode="json")
                            evidence.append({"inspection": result})
                            inspection = result
                            cols_n = len(result.get("schema") or []) if isinstance(result, dict) else 0
                            await self._emit(on_event, {
                                "id": event_id,
                                "label": step_label,
                                "status": "done",
                                "detail": f"{cols_n} col." if cols_n else "",
                            })
                        else:
                            await self._emit(on_event, {
                                "id": event_id,
                                "label": step_label,
                                "status": "done",
                            })
                        safe_result = (self.privacy_filter.redact_tool_result(result)
                                       if self.privacy_filter else result)
                        tool_content = self.capabilities.tool_result(safe_result)
                    except (ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
                        await self._emit(on_event, {
                            "id": event_id,
                            "label": step_label,
                            "status": "error",
                            "detail": str(exc)[:120],
                        })
                        tool_content = json.dumps({"status": "failed", "error": str(exc)[:300]},
                                                  ensure_ascii=False)
                    except Exception:
                        await self._emit(on_event, {
                            "id": event_id,
                            "label": step_label,
                            "status": "error",
                            "detail": "La capacité a échoué.",
                        })
                        # Ne pas exposer de trace, chemin, secret ou contenu interne au modèle.
                        tool_content = json.dumps({"status": "failed",
                                                   "error": "La capacité a échoué; aucun résultat n’est disponible."},
                                                  ensure_ascii=False)
                    messages.append({"role": "tool", "tool_call_id": call_id,
                                     "content": tool_content[:20_000]})
                    if name == "execute_analysis" and failed_execution_count >= 2:
                        warnings.append("Deux exécutions Python ont échoué; arrêt des relances pour éviter une boucle.")
                        answer = ("Je n’ai pas pu vérifier cette analyse après deux tentatives. "
                                  f"Dernière erreur : {last_execution_error or 'exécution Python échouée'}. "
                                  "Simplifie le graphique ou vérifie les formats des colonnes concernées.")
                        stored_question = (self.privacy_filter.redact_text(question)
                                           if self.privacy_filter else question)
                        self.memory.append_turn("user", stored_question)
                        self.memory.append_turn("assistant", answer)
                        return AgentResponse(answer, "needs_review", evidence, operations,
                                             warnings, request_usage, models_used)
            warnings.append("Nombre maximal d’étapes atteint.")
            answer = ("L’analyse a atteint sa limite d’étapes sans résultat final vérifié. "
                      + (f"Dernière erreur d’exécution : {last_execution_error}." if last_execution_error else ""))
            return AgentResponse(answer,
                                 "needs_review", evidence, operations, warnings,
                                 request_usage, models_used)
        except ModelGatewayError as exc:
            return AgentResponse(str(exc), "failed", evidence, operations, warnings,
                                 request_usage, models_used)
