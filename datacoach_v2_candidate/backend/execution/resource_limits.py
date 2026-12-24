"""Limites prévues pour l’exécution navigateur isolée."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ResourceLimits:
    timeout_seconds: int = 20
    memory_bytes: int = 512 * 1024 * 1024
    cpu_seconds: int = 20
    pids: int = 64
    temporary_bytes: int = 64 * 1024 * 1024
    output_bytes: int = 1_000_000
