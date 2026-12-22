"""Especialista investigador: consulta documentos; no realiza cálculos."""

from __future__ import annotations

from langchain.agents import create_agent
from langchain_core.tools import tool

from app.orchestrator.services import search_documents


@tool
def search_internal_documents(query: str) -> str:
    """Busca reportes, políticas y documentos internos del laboratorio.

    Úsala para descubrir IDs de documentos fuente y recuperar sus datos.
    Recibe una pregunta descriptiva en español. Los datos son SIMULADOS y
    locales: no busca en Internet ni afirma conocer una empresa real.
    """
    import json

    return json.dumps(search_documents(query), ensure_ascii=False)


def create_research_agent(model):
    return create_agent(
        model=model,
        tools=[search_internal_documents],
        system_prompt=(
            "Sos el agente INVESTIGADOR. Tu único dominio es localizar evidencia documental. "
            "Debés llamar a search_internal_documents para buscar reportes y política del servicio. "
            "Incluí en tu resumen los source_id y los períodos que encontraste. "
            "No calcules tasas ni inventes fuentes; si no encontrás evidencia, informalo. "
            "Las cifras pertenecen a un ejemplo educativo ficticio."
        ),
    )
