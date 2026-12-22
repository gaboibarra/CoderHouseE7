"""Topología jerárquica Supervisor -> especialistas -> Validación -> Supervisor.

El supervisor es un LLM con salida estructurada, no un if/else sobre la
pregunta. Las comprobaciones determinísticas evitan finalizar sin evidencia.
"""

from __future__ import annotations

import json
from typing import Any, Literal

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import BaseModel, Field

from app.orchestrator.agents.analyst_agent import create_analyst_agent
from app.orchestrator.agents.research_agent import create_research_agent
from app.orchestrator.services import validate_shared_state
from app.orchestrator.settings import Settings
from app.orchestrator.state import OrchestratorState


class SupervisorDecision(BaseModel):
    """Decisión tipada para aristas condicionales de LangGraph."""

    next_agent: Literal["research", "analysis", "synthesis"] = Field(
        description="Especialista al cual delegar o síntesis final si los resultados ya bastan."
    )
    reason: str = Field(description="Justificación breve de la delegación, sin razonamiento privado.")


def _text(message: Any) -> str:
    content = getattr(message, "content", "")
    return content if isinstance(content, str) else str(content)


def _last_answer(messages: list[Any]) -> str:
    for message in reversed(messages):
        if isinstance(message, AIMessage) and _text(message).strip():
            return _text(message).strip()
    return "El especialista no produjo un resumen textual."


def _tool_payloads(messages: list[Any]) -> list[dict[str, Any]]:
    """Recupera SOLO resultados visibles de herramientas; no cadenas de pensamiento."""
    payloads = []
    for message in messages:
        if isinstance(message, ToolMessage):
            try:
                parsed = json.loads(_text(message))
                if isinstance(parsed, dict):
                    payloads.append(parsed)
            except (ValueError, TypeError):
                continue
    return payloads


def build_graph(
    *,
    settings: Settings | None = None,
    supervisor_model: Any = None,
    research_agent: Any = None,
    analyst_agent: Any = None,
    synthesis_model: Any = None,
    checkpointer: Any = None,
    publish_callback: Any = None,
):
    """Inyección opcional de dobles de prueba: permite tests sin usar APIs."""
    cfg = settings or Settings()
    if any(x is None for x in (supervisor_model, research_agent, analyst_agent, synthesis_model)):
        llm = ChatOpenAI(model=cfg.model, temperature=0)
        supervisor_model = supervisor_model or llm.with_structured_output(SupervisorDecision)
        research_agent = research_agent or create_research_agent(llm)
        analyst_agent = analyst_agent or create_analyst_agent(llm)
        synthesis_model = synthesis_model or llm

    async def supervisor_node(state: OrchestratorState) -> dict[str, Any]:
        count = state.get("supervisor_count", 0) + 1
        checks = state.get("checks") or validate_shared_state(state)
        if count > cfg.max_supervisor_decisions:
            destination: Literal["research", "analysis", "synthesis"] = "synthesis"
            reason = "Presupuesto de decisiones agotado; respuesta parcial explícita."
        else:
            payload = {
                "solicitud": state["question"],
                "resumen_investigador": state.get("research_summary", ""),
                "documentos_ids": [doc["source_id"] for doc in state.get("research_sources", [])],
                "resumen_analista": state.get("analysis_summary", ""),
                "validacion": checks,
                "intentos": {
                    "research": state.get("research_count", 0),
                    "analysis": state.get("analysis_count", 0),
                },
            }
            decision: SupervisorDecision = await supervisor_model.ainvoke([
                SystemMessage(content=(
                    "Sos SUPERVISOR de un equipo de dos especialistas. Elegí DINÁMICAMENTE el próximo nodo. "
                    "Solo 'research' puede buscar documentos; 'analysis' puede calcular KPIs; "
                    "'synthesis' redacta la conclusión FINAL. "
                    "La rúbrica exige research_ok, analysis_ok y source_match verdaderos para sintetizar. "
                    "Si falta información, delegá al especialista correspondiente o pedí refinamiento. "
                    "Cuando ready=true, finalizá en synthesis. "
                    "No asumas que el texto libre prueba cálculos; usá el campo validacion."
                )),
                HumanMessage(content=json.dumps(payload, ensure_ascii=False)),
            ])
            destination = decision.next_agent
            reason = decision.reason

            # Guardrails de seguridad, NO clasificación por palabras de la consulta.
            if destination == "synthesis" and not checks["ready"]:
                # El orden importa: source_match es False hasta que exista
                # un resultado del analista. No debemos volver a investigar
                # indefinidamente cuando ya contamos con los documentos.
                if not checks["research_ok"]:
                    destination = "research"
                    reason = "Cierre rechazado: faltan documentos recuperados."
                elif not checks["analysis_ok"]:
                    destination = "analysis"
                    reason = "Cierre rechazado: falta el cálculo del analista."
                else:
                    # Hay cálculo, pero sus fuentes no están suficientemente
                    # respaldadas por la evidencia del investigador.
                    calculated_ids = set(state.get("analysis_result", {}).get("source_ids", []))
                    retrieved_ids = {
                        document["source_id"]
                        for document in state.get("research_sources", [])
                        if document.get("source_id")
                    }
                    # Si la evidencia no contiene todas las fuentes usadas,
                    # re-investigar; si las fuentes están pero el cálculo es
                    # inválido, pedir al analista que lo rehaga.
                    destination = "research" if calculated_ids - retrieved_ids else "analysis"
                    reason = "Cierre rechazado: falta validar la procedencia del cálculo."
            if destination == "analysis" and not checks["research_ok"]:
                destination = "research"
                reason = "El análisis necesita documentos identificados previamente."
            attempts = state.get(f"{destination}_count", 0)
            if destination != "synthesis" and attempts >= cfg.max_specialist_attempts:
                destination = "synthesis"
                reason = "Se agotó el máximo de refinamientos; se informará respuesta incompleta."

        return {
            "supervisor_count": count,
            "next_agent": destination,
            "route_history": [f"supervisor -> {destination}"],
            "contributions": [{"agent": "supervisor", "event": "routing", "detail": {
                "destination": destination, "reason": reason, "decision_number": count,
            }}],
        }

    def supervisor_route(state: OrchestratorState) -> Literal["research", "analysis", "synthesis"]:
        return state["next_agent"]

    async def research_node(state: OrchestratorState) -> dict[str, Any]:
        prompt = (
            f"Solicitud: {state['question']}\n"
            "Buscá al menos los reportes de los dos períodos y la política de calidad. "
            "Usá la herramienta; no estimés datos."
        )
        result = await research_agent.ainvoke(
            {"messages": [HumanMessage(content=prompt)]},
            config={"recursion_limit": 12},
        )
        messages = result["messages"]
        found: dict[str, dict[str, Any]] = {
            item["source_id"]: item for item in state.get("research_sources", [])
        }
        for payload in _tool_payloads(messages):
            if payload.get("ok"):
                for item in payload.get("results", []):
                    if item.get("source_id"):
                        found[item["source_id"]] = item
        summary = _last_answer(messages)
        return {
            "research_summary": summary,
            "research_sources": list(found.values()),
            "research_count": state.get("research_count", 0) + 1,
            "contributions": [{"agent": "research", "event": "search", "detail": {
                "source_ids": list(found), "tool_messages": len(_tool_payloads(messages)),
                "summary": summary,
            }}],
        }

    async def analysis_node(state: OrchestratorState) -> dict[str, Any]:
        sources = state.get("research_sources", [])
        if len(sources) < 2:
            return {
                "analysis_summary": "No hay suficientes documentos recuperados para calcular.",
                "analysis_count": state.get("analysis_count", 0) + 1,
                "contributions": [{"agent": "analysis", "event": "missing_input", "detail": {
                    "message": "Faltan documentos de investigación.",
                }}],
            }
        compact = [
            {"source_id": item["source_id"], "title": item["title"],
             "metrics": item.get("metrics", {})}
            for item in sources
        ]
        result = await analyst_agent.ainvoke(
            {"messages": [HumanMessage(content=(
                f"Pregunta original: {state['question']}\n"
                "Esta es la evidencia REAL recuperada por el investigador:\n"
                f"{json.dumps(compact, ensure_ascii=False)}\n"
                "Llamá a calculate_kpi_comparison con el ID del período ANTERIOR y POSTERIOR. "
                "No uses identificadores ajenos a la evidencia."
            ))]},
            config={"recursion_limit": 12},
        )
        payloads = _tool_payloads(result["messages"])
        calculations = [item for item in payloads if item.get("ok") is True and "change" in item]
        calculations_result = calculations[-1] if calculations else {}
        summary = _last_answer(result["messages"])
        return {
            "analysis_summary": summary,
            "analysis_result": calculations_result,
            "analysis_count": state.get("analysis_count", 0) + 1,
            "contributions": [{"agent": "analysis", "event": "calculation", "detail": {
                "computed": bool(calculations_result), "source_ids": calculations_result.get("source_ids", []),
                "tool_messages": len(payloads), "summary": summary,
            }}],
        }

    async def validation_node(state: OrchestratorState) -> dict[str, Any]:
        checks = validate_shared_state(state)
        return {
            "checks": checks,
            "contributions": [{"agent": "validation", "event": "rubric", "detail": checks}],
        }

    async def synthesis_node(state: OrchestratorState) -> dict[str, Any]:
        checks = validate_shared_state(state)
        if not checks["ready"]:
            answer = (
                "No se pudo completar la comparación con evidencia suficiente. "
                f"Faltan estas verificaciones: {', '.join(checks['issues'])}. "
                "No se inventan resultados para sustituir datos ausentes."
            )
        else:
            evidence = {
                "question": state["question"],
                "research_source_ids": [doc["source_id"] for doc in state.get("research_sources", [])],
                "calculation": state["analysis_result"],
            }
            response = await synthesis_model.ainvoke([
                SystemMessage(content=(
                    "Redactá una respuesta final en español para una audiencia técnica. "
                    "Usá EXCLUSIVAMENTE el cálculo provisto y cita los source_id entre corchetes. "
                    "Indicá tasas 5xx en %, diferencias en puntos porcentuales, latencia p95 "
                    "y cumplimiento de la política. Aclarar que son DATOS FICTICIOS de laboratorio. "
                    "No incluyas información que no esté en la evidencia."
                )),
                HumanMessage(content=json.dumps(evidence, ensure_ascii=False)),
            ])
            answer = _text(response)
        return {
            "completed": checks["ready"],
            "final_answer": answer,
            "messages": [AIMessage(content=answer)],
            "route_history": ["synthesis -> approval" if state.get("action") == "publish_report" else "synthesis -> END"],
            "contributions": [{"agent": "synthesis", "event": "final", "detail": {
                "validated": checks["ready"], "answer": answer,
            }}],
        }

    # Punto de control HITL: SOLO cuando la acción solicita un efecto externo.
    # No se delega a un booleano enviado por el usuario: la política determina
    # el riesgo a partir de una operación enumerada, no de la redacción del prompt.
    def after_synthesis(state: OrchestratorState) -> Literal["approval", "end"]:
        return "approval" if (
            state.get("action", "analyze") == "publish_report"
            and validate_shared_state(state)["ready"]
        ) else "end"

    def approval_node(state: OrchestratorState) -> dict[str, Any]:
        # LangGraph persiste el checkpoint antes de suspender el grafo. La ejecución
        # SOLO se reanuda mediante Command(resume={"approved": bool}).
        decision = interrupt({
            "kind": "human_approval",
            "job_id": state.get("job_id"),
            "action": "publish_report",
            "question": state.get("question"),
            "ready": bool(state.get("checks", {}).get("ready")),
            "preview": state.get("final_answer", "")[:1200],
        })
        approved = isinstance(decision, dict) and decision.get("approved") is True
        return {
            "approval_granted": approved,
            "route_history": ["approval -> publish" if approved else "approval -> END (rechazada)"],
            "contributions": [{"agent": "approval", "event": "decision", "detail": {"approved": approved}}],
        }

    def after_approval(state: OrchestratorState) -> Literal["publish", "end"]:
        return "publish" if state.get("approval_granted") is True else "end"

    async def publish_node(state: OrchestratorState) -> dict[str, Any]:
        # Defensa en profundidad: nunca publicar sin aprobación y evidencia válida.
        if state.get("approval_granted") is not True:
            raise PermissionError("Publicación sin autorización humana explícita.")
        if not validate_shared_state(state)["ready"]:
            raise ValueError("La publicación requiere evidencia y análisis validados.")
        if publish_callback is None:
            raise RuntimeError("No se configuró la herramienta de publicación segura.")
        receipt = await publish_callback(state["job_id"], state["final_answer"])
        return {
            "publication_status": "published",
            "route_history": ["publish -> END"],
            "contributions": [{"agent": "publish", "event": "publish_report", "detail": receipt}],
        }

    builder = StateGraph(OrchestratorState)
    builder.add_node("supervisor", supervisor_node)
    builder.add_node("research", research_node)
    builder.add_node("analysis", analysis_node)
    builder.add_node("validation", validation_node)
    builder.add_node("synthesis", synthesis_node)
    builder.add_node("approval", approval_node)
    builder.add_node("publish", publish_node)
    builder.add_edge(START, "supervisor")
    builder.add_conditional_edges("supervisor", supervisor_route, {
        "research": "research", "analysis": "analysis", "synthesis": "synthesis",
    })
    builder.add_edge("research", "validation")
    builder.add_edge("analysis", "validation")
    builder.add_edge("validation", "supervisor")
    builder.add_conditional_edges("synthesis", after_synthesis, {
        "approval": "approval", "end": END,
    })
    builder.add_conditional_edges("approval", after_approval, {
        "publish": "publish", "end": END,
    })
    builder.add_edge("publish", END)
    return builder.compile(checkpointer=checkpointer)
