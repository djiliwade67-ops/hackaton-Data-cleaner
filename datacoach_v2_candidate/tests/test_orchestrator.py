"""Tests des parcours agent avec un modèle et un moteur d’exécution simulés."""

import hashlib
import json
import unittest

from backend.agent.capabilities import CapabilitySet
from backend.agent.memory import AnalyticMemory
from backend.agent.model_gateway import ModelTurn
from backend.agent.orchestrator import Orchestrator, _execution_retry_guidance
from backend.data.contracts import DatasetRef


REF = DatasetRef(project_id="p1", dataset_id="d1", version_id="v1")


def execution_result(code, *, results=None, status="succeeded", error=None, filters=None, charts=None):
    return {
        "operation_id": f"op-{hashlib.sha256(code.encode()).hexdigest()[:12]}",
        "ref": REF.model_dump(mode="json"),
        "language": "python",
        "status": status,
        "code": code,
        "code_sha256": hashlib.sha256(code.encode()).hexdigest(),
        "parameters": {},
        "filters": filters or [],
        "units": {},
        "exclusions": [],
        "results": results,
        "charts": charts or [],
        "kpis": [],
        "warnings": [],
        "duration_ms": 4,
        "resources": {},
        "error": error,
    }


def tool_turn(code, *, filters=None, language="python"):
    arguments = {"language": language, "code": code}
    if filters is not None:
        arguments["filters"] = filters
    return ModelTurn(None, [{
        "id": "tool-1", "type": "function",
        "function": {"name": "execute_analysis", "arguments": json.dumps(arguments)},
    }], "test-model", {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2})


class SequenceGateway:
    def __init__(self, turns):
        self.turns = list(turns)
        self.messages = []

    def complete(self, messages, tools=None):
        self.messages.append(json.loads(json.dumps(messages)))
        return self.turns.pop(0)


class OrchestratorTests(unittest.IsolatedAsyncioTestCase):
    def make_orchestrator(self, turns, execute, *, max_steps=6):
        gateway = SequenceGateway(turns)
        memory = AnalyticMemory(project_id=REF.project_id, dataset_id=REF.dataset_id,
                                version_id=REF.version_id)
        capabilities = CapabilitySet(REF, lambda _request: {"schema": []}, execute)
        return Orchestrator(gateway, capabilities, memory, max_steps=max_steps), gateway, memory

    async def test_chart_request_without_figure_triggers_one_real_figure_execution(self):
        chart = {"chart_type": "matplotlib", "title": "Prix par région", "figure_svg": "<svg/>"}
        calls = []

        def execute(request):
            calls.append(request)
            return execution_result(request.code, results={"rows": 2}, charts=[chart])

        gateway_turns = [
            ModelTurn("Voici le graphique demandé.", [], "test-model", {}),
            tool_turn("fig, ax = plt.subplots()\nax.set_title('Prix par région')", filters=[]),
            ModelTurn("Le graphique compare les prix par région.", [], "test-model", {}),
        ]
        orchestrator, gateway, _memory = self.make_orchestrator(gateway_turns, execute)
        events = []

        response = await orchestrator.run("Trace un graphique des prix par région.", on_event=events.append)

        self.assertEqual(response.status, "succeeded")
        self.assertEqual(len(calls), 1)
        self.assertTrue(any(event.get("id") == "chart_nudge" for event in events))
        self.assertEqual(len(response.evidence), 1)
        self.assertTrue(any(message.get("role") == "tool" for message in gateway.messages[-1]))

    async def test_filter_arguments_reach_execution_and_are_recorded_as_evidence(self):
        filters = [{"column": "commodity", "operator": "contains", "value": "Millet"}]
        received = []

        def execute(request):
            received.extend(rule.model_dump() for rule in request.filters)
            return execution_result(request.code, results={"rows": 9484}, filters=received)

        gateway = SequenceGateway([
            tool_turn("result = {'rows': int(len(df))}", filters=filters),
            ModelTurn("Le filtre retient 9 484 observations.", [], "test-model", {}),
        ])
        orchestrator = Orchestrator(
            gateway, CapabilitySet(REF, lambda _request: {}, execute),
            AnalyticMemory(project_id="p1", dataset_id="d1", version_id="v1"),
        )

        response = await orchestrator.run("Combien d’observations pour Millet ?")

        self.assertEqual(response.status, "succeeded")
        self.assertEqual(received, filters)
        self.assertEqual(response.evidence[0]["filters"], filters)

    async def test_unsupported_numeric_answer_is_marked_for_review(self):
        def execute(request):
            return execution_result(request.code, results={"mean": 15})

        gateway = SequenceGateway([
            tool_turn("result = {'mean': 15}"),
            ModelTurn("La moyenne est de 16.", [], "test-model", {}),
        ])
        orchestrator = Orchestrator(
            gateway, CapabilitySet(REF, lambda _request: {}, execute),
            AnalyticMemory(project_id="p1", dataset_id="d1", version_id="v1"),
        )

        response = await orchestrator.run("Quelle est la moyenne ?")

        self.assertEqual(response.status, "needs_review")
        self.assertNotIn("16", response.answer)
        self.assertTrue(any("affirmation chiffrée" in warning for warning in response.warnings))

    async def test_unsupported_causal_sentence_is_removed_from_final_answer(self):
        def execute(request):
            return execution_result(request.code, results={"mean": 15})

        gateway = SequenceGateway([
            tool_turn("result = {'mean': 15}"),
            ModelTurn("La moyenne est de 15. Cette hausse est causée par la sécheresse.", [], "test-model", {}),
        ])
        orchestrator = Orchestrator(
            gateway, CapabilitySet(REF, lambda _request: {}, execute),
            AnalyticMemory(project_id="p1", dataset_id="d1", version_id="v1"),
        )

        response = await orchestrator.run("Quelle est la moyenne et pourquoi ?")

        self.assertEqual(response.status, "needs_review")
        self.assertIn("La moyenne est de 15.", response.answer)
        self.assertNotIn("causée par la sécheresse", response.answer)
        self.assertTrue(any("causale" in warning for warning in response.warnings))

    async def test_model_gets_execution_error_then_can_retry_with_corrected_code(self):
        attempts = []

        def execute(request):
            attempts.append(request.code)
            if len(attempts) == 1:
                return execution_result(request.code, status="failed",
                    error={"code": "python_execution_error", "message": "KeyError: date"})
            return execution_result(request.code, results={"rows": 2})

        gateway = SequenceGateway([
            tool_turn("result = df['date'].mean()"),
            tool_turn("result = {'rows': int(len(df))}"),
            ModelTurn("Le dataset contient 2 lignes.", [], "test-model", {}),
        ])
        orchestrator = Orchestrator(
            gateway, CapabilitySet(REF, lambda _request: {}, execute),
            AnalyticMemory(project_id="p1", dataset_id="d1", version_id="v1"),
        )

        response = await orchestrator.run("Analyse ce dataset.")

        self.assertEqual(len(attempts), 2)
        self.assertEqual(response.status, "succeeded")
        self.assertTrue(any("corrigée" in warning for warning in response.warnings))
        self.assertEqual(response.evidence[-1]["status"], "succeeded")
        self.assertIn("KeyError: date", gateway.messages[1][-1]["content"])
        self.assertIn("interpréteur neuf", gateway.messages[1][-1]["content"])

    async def test_two_consecutive_execution_failures_stop_the_retry_loop(self):
        attempts = []

        def execute(request):
            attempts.append(request.code)
            return execution_result(request.code, status="failed",
                error={"code": "python_execution_error", "message": "ValueError: colonne absente"})

        gateway = SequenceGateway([
            tool_turn("result = df['missing'].mean()"),
            tool_turn("result = df['also_missing'].mean()"),
            ModelTurn("Cette réponse ne doit pas être appelée.", [], "test-model", {}),
        ])
        orchestrator = Orchestrator(
            gateway, CapabilitySet(REF, lambda _request: {}, execute),
            AnalyticMemory(project_id="p1", dataset_id="d1", version_id="v1"),
        )

        response = await orchestrator.run("Analyse les colonnes.")

        self.assertEqual(len(attempts), 2)
        self.assertEqual(response.status, "needs_review")
        self.assertIn("après deux tentatives", response.answer)

    def test_retry_guidance_targets_dataframe_slices_and_sql_statement_errors(self):
        slice_hint = _execution_retry_guidance("python", "KeyError: slice(None, 8, None)")
        sql_hint = _execution_retry_guidance("sql", "Une seule requête SELECT ou WITH est autorisée.")
        self.assertIn("frame.iloc", slice_hint)
        self.assertIn("une seule instruction", sql_hint)
        self.assertIn("Python", sql_hint)

    def test_retry_guidance_explains_fresh_python_scope_for_name_errors(self):
        hint = _execution_retry_guidance("python", "NameError: name 'sub' is not defined")
        self.assertIn("interpréteur neuf", hint)
        self.assertIn("bloc complet", hint)


if __name__ == "__main__":
    unittest.main()
