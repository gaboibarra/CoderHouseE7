"""Especialista analista: cálculos y comparación, sin búsqueda abierta."""

from __future__ import annotations

from langchain.agents import create_agent
from langchain_core.tools import tool

from app.orchestrator.services import compare_reports


@tool
def calculate_kpi_comparison(before_id: str, after_id: str) -> str:
    """Calcula matemáticamente el cambio de métricas entre dos reportes.

    Usá los source_id EXACTOS que el investigador obtuvo, en orden temporal.
    Devuelve tasas de errores 5xx, latencia p95, variaciones y verificación
    de la política de calidad. No permite inventar datos de entrada.
    """
    import json

    return json.dumps(compare_reports(before_id, after_id), ensure_ascii=False)


def create_analyst_agent(model):
    return create_agent(
        model=model,
        tools=[calculate_kpi_comparison],
        system_prompt=(
            "Sos el agente ANALISTA. Tu especialidad es cálculo auditable. "
            "Solo trabajás con los source_id que te pase el supervisor desde la investigación. "
            "Debés llamar a calculate_kpi_comparison con IDs exactos del reporte anterior y posterior. "
            "Explicá diferencias porcentuales y en puntos porcentuales sin confundirlas. "
            "No inventes documentos ni valores. Si los IDs faltan, reportá la falta de evidencia."
        ),
    )
