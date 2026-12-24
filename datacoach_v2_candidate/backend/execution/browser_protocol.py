"""Contrat et broker éphémère API ↔ worker Python du navigateur."""

import asyncio
import hashlib
from typing import Any, Awaitable, Callable
from uuid import uuid4

from ..agent.contracts import Contract, ExecuteRequest, ExecutionResult


class ExecutionTask(Contract):
    operation_id: str
    request: ExecuteRequest
    code_sha256: str


class ExecutionSubmission(Contract):
    operation_id: str
    result: ExecutionResult


def create_task(request: ExecuteRequest):
    return ExecutionTask(
        operation_id=uuid4().hex,
        request=request,
        code_sha256=hashlib.sha256(request.code.encode("utf-8")).hexdigest(),
    )


def validate_submission(task: ExecutionTask, result: ExecutionResult):
    if result.operation_id != task.operation_id:
        raise ValueError("Identifiant d’opération inattendu.")
    if result.ref != task.request.ref:
        raise ValueError("Référence projet/dataset/version inattendue.")
    if result.language != task.request.language:
        raise ValueError("Langage d’exécution inattendu.")
    if result.code != task.request.code or result.code_sha256 != task.code_sha256:
        raise ValueError("Le code retourné ne correspond pas à la tâche envoyée.")
    if result.status == "succeeded" and result.filters != task.request.filters:
        raise ValueError("Les filtres appliqués ne correspondent pas à la tâche.")
    return result


class BrowserExecutionBroker:
    """Attend une réponse liée à une tâche unique; la route API fournit le canal.

    `publish` transmet task.model_dump(mode="json") au client autorisé du projet.
    Le dépôt est volontairement éphémère; les opérations persistées appartiennent
    à backend/storage/.
    """

    def __init__(self, publish: Callable[[dict[str, Any]], Awaitable[None]], max_pending: int = 32):
        self.publish = publish
        self.max_pending = max(1, min(max_pending, 128))
        self._pending: dict[str, tuple[ExecutionTask, asyncio.Future]] = {}
        self._lock = asyncio.Lock()

    async def execute(self, request: ExecuteRequest):
        task = create_task(request)
        loop = asyncio.get_running_loop()
        future = loop.create_future()
        async with self._lock:
            if len(self._pending) >= self.max_pending:
                raise RuntimeError("Trop d’analyses navigateur sont déjà en attente.")
            self._pending[task.operation_id] = (task, future)
        try:
            await self.publish(task.model_dump(mode="json"))
            result = await asyncio.wait_for(future, timeout=request.timeout_seconds + 15)
            return result.model_dump(mode="json")
        except asyncio.TimeoutError as exc:
            raise TimeoutError("Le worker navigateur n’a pas répondu à temps.") from exc
        finally:
            async with self._lock:
                self._pending.pop(task.operation_id, None)

    async def submit(self, submission: ExecutionSubmission):
        async with self._lock:
            pending = self._pending.get(submission.operation_id)
        if pending is None:
            raise KeyError("Opération absente, expirée ou déjà terminée.")
        task, future = pending
        result = validate_submission(task, submission.result)
        if future.done():
            raise ValueError("Cette opération a déjà reçu un résultat.")
        future.set_result(result)
        return {"accepted": True, "operation_id": task.operation_id}
