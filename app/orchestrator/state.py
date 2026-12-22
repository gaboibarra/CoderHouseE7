"""Contrato de estado compartido entre los nodos del orquestador.

Cada especialista devuelve solamente las claves que modifica. El reducer
operator.add acumula el historial de contribuciones sin pisar otras entradas.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, Literal, NotRequired, TypedDict

from langgraph.graph import MessagesState


NextAgent = Literal["research", "analysis", "synthesis"]


class Contribution(TypedDict):
    agent: str
    event: str
    detail: dict[str, Any]


class OrchestratorState(MessagesState):
    # MessagesState ya aporta 'messages' y su reducer add_messages.
    question: str
    job_id: NotRequired[str]
    action: NotRequired[Literal["analyze", "publish_report"]]
    approval_granted: NotRequired[bool]
    publication_status: NotRequired[str]
    next_agent: NotRequired[NextAgent]
    research_summary: NotRequired[str]
    research_sources: NotRequired[list[dict[str, Any]]]
    analysis_summary: NotRequired[str]
    analysis_result: NotRequired[dict[str, Any]]
    checks: NotRequired[dict[str, Any]]
    supervisor_count: NotRequired[int]
    research_count: NotRequired[int]
    analysis_count: NotRequired[int]
    completed: NotRequired[bool]
    final_answer: NotRequired[str]
    contributions: Annotated[list[Contribution], operator.add]
    route_history: Annotated[list[str], operator.add]
