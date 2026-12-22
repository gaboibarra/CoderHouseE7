"""Integración del StateGraph con dobles: ejecuta las aristas sin APIs.

Se ejecuta cuando las dependencias de LangGraph están instaladas.
No sustituye la demo REAL de OpenAI, que debe generar el usuario.
"""

import json

import pytest

pytest.importorskip("langgraph")
pytest.importorskip("langchain_core")
from langchain_core.messages import AIMessage, ToolMessage

from app.graph import build_graph
from app.orchestrator.services import compare_reports, search_documents
from app.orchestrator.settings import Settings


class FakeRouter:
    def __init__(self, decisions):
        self.decisions = list(decisions)

    async def ainvoke(self, _messages):
        next_agent = self.decisions.pop(0)
        return type("Decision", (), {"next_agent": next_agent, "reason": "decisión de prueba"})()


class FakeResearch:
    async def ainvoke(self, _input, config=None):
        query = "octubre noviembre 2026 api pagos errores 5xx latencia p95 política calidad"
        payload = search_documents(query)
        return {"messages": [
            ToolMessage(content=json.dumps(payload), tool_call_id="search-1", name="search_internal_documents"),
            AIMessage(content="Documentos de octubre, noviembre y política recuperados."),
        ]}


class FakeAnalyst:
    async def ainvoke(self, _input, config=None):
        payload = compare_reports("api-pagos-2026-10", "api-pagos-2026-11")
        return {"messages": [
            ToolMessage(content=json.dumps(payload), tool_call_id="math-1", name="calculate_kpi_comparison"),
            AIMessage(content="Cálculo de KPIs y política realizado."),
        ]}


class FakeSynthesis:
    async def ainvoke(self, _messages):
        return AIMessage(content="Comparación demostrativa con citas. Datos ficticios.")


@pytest.mark.asyncio
async def test_hierarchical_delegation():
    # El mock simula decisiones LLM; el grafo condicional y validación son reales.
    app = build_graph(
        settings=Settings(),
        supervisor_model=FakeRouter(["research", "analysis", "synthesis"]),
        research_agent=FakeResearch(), analyst_agent=FakeAnalyst(),
        synthesis_model=FakeSynthesis(),
    )
    state = await app.ainvoke({
        "question": "Comparar octubre y noviembre",
        "messages": [], "contributions": [], "route_history": [],
    }, config={"recursion_limit": 30})
    assert state["checks"]["ready"] is True
    assert state["completed"] is True
    assert state["route_history"] == [
        "supervisor -> research", "supervisor -> analysis", "supervisor -> synthesis", "synthesis -> END",
    ]
    assert {c["agent"] for c in state["contributions"]} >= {
        "supervisor", "research", "analysis", "validation", "synthesis",
    }


@pytest.mark.asyncio
async def test_supervisor_cannot_finalize_without_evidence():
    app = build_graph(
        settings=Settings(),
        supervisor_model=FakeRouter(["synthesis", "synthesis", "synthesis"]),
        research_agent=FakeResearch(), analyst_agent=FakeAnalyst(),
        synthesis_model=FakeSynthesis(),
    )
    state = await app.ainvoke({
        "question": "Comparar octubre y noviembre", "messages": [],
        "contributions": [], "route_history": [],
    }, config={"recursion_limit": 30})
    assert state["completed"] is True
    assert state["route_history"][:3] == [
        "supervisor -> research", "supervisor -> analysis", "supervisor -> synthesis",
    ]
