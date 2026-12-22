"""Integra grafo + pausa HITL con memoria en proceso y LLMs simulados.

No requiere Redis ni OpenAI, pero sí las dependencias de LangGraph.
En la prueba operativa debe repetirse con AsyncRedisSaver real.
"""
import pytest
pytest.importorskip("langgraph")

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from app.graph import build_graph
from app.orchestrator.settings import Settings
from tests.test_workflow_mock import FakeRouter, FakeResearch, FakeAnalyst, FakeSynthesis


async def build_test_graph(publish_callback):
    return build_graph(
        settings=Settings(),
        supervisor_model=FakeRouter(["research", "analysis", "synthesis"]),
        research_agent=FakeResearch(),
        analyst_agent=FakeAnalyst(),
        synthesis_model=FakeSynthesis(),
        checkpointer=InMemorySaver(),
        publish_callback=publish_callback,
    )


def input_state(job_id, action):
    return {"job_id": job_id, "action": action,
            "question": "Comparar octubre y noviembre de la API de pagos",
            "messages": [], "contributions": [], "route_history": []}


@pytest.mark.asyncio
async def test_critical_task_stops_before_publish():
    published = []
    async def publish(job, text):
        published.append(job)
        return {"ok": True}
    graph = await build_test_graph(publish)
    cfg = {"configurable": {"thread_id": "hitl-pause"}, "recursion_limit": 30}
    await graph.ainvoke(input_state("hitl-pause", "publish_report"), cfg)
    snap = await graph.aget_state(cfg)
    assert "approval" in snap.next
    assert snap.values["checks"]["ready"] is True
    assert not published  # No hubo efecto lateral sin aprobación.


@pytest.mark.asyncio
async def test_approved_task_publishes():
    published = []
    async def publish(job, text):
        published.append((job, text))
        return {"ok": True}
    graph = await build_test_graph(publish)
    cfg = {"configurable": {"thread_id": "hitl-approved"}, "recursion_limit": 30}
    await graph.ainvoke(input_state("hitl-approved", "publish_report"), cfg)
    state = await graph.ainvoke(Command(resume={"approved": True}), cfg)
    assert state["approval_granted"] is True
    assert state["publication_status"] == "published"
    assert len(published) == 1
    assert (await graph.aget_state(cfg)).next == ()


@pytest.mark.asyncio
async def test_rejected_task_does_not_publish():
    published = []
    async def publish(job, text):
        published.append(job)
        return {"ok": True}
    graph = await build_test_graph(publish)
    cfg = {"configurable": {"thread_id": "hitl-rejected"}, "recursion_limit": 30}
    await graph.ainvoke(input_state("hitl-rejected", "publish_report"), cfg)
    state = await graph.ainvoke(Command(resume={"approved": False}), cfg)
    assert state["approval_granted"] is False
    assert not published


@pytest.mark.asyncio
async def test_analyze_skips_approval():
    published = []
    async def publish(job, text):
        published.append(job)
        return {"ok": True}
    graph = await build_test_graph(publish)
    cfg = {"configurable": {"thread_id": "hitl-normal"}, "recursion_limit": 30}
    state = await graph.ainvoke(input_state("hitl-normal", "analyze"), cfg)
    assert state["completed"] is True
    assert (await graph.aget_state(cfg)).next == ()
    assert not published
