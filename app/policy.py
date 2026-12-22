"""Política determinística para operaciones con efectos laterales.

El usuario NO puede saltear la aprobación enviando un campo 'critical=false'.
La clasificación se obtiene de la operación a ejecutar.
"""
from __future__ import annotations
from typing import Literal

Action = Literal["analyze", "publish_report"]


def needs_approval(action: Action) -> bool:
    return action == "publish_report"


def terminal_status(status: str) -> bool:
    return status in {"DONE", "FAILED", "REJECTED"}


def percentile_nearest_rank(values: list[float], percentile: float = 95.0) -> float:
    """Calcula percentil nearest-rank, explicado en el README para n=5."""
    import math
    if not values:
        raise ValueError("Se necesita al menos una observación.")
    if not 0 < percentile <= 100:
        raise ValueError("El percentil debe estar entre 0 y 100.")
    ordered = sorted(values)
    index = math.ceil(percentile / 100 * len(ordered)) - 1
    return ordered[index]
