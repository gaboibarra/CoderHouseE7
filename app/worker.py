"""Worker duradero con Redis Streams, consumidor asíncrono y reanudación HITL.

API y worker son procesos distintos. Redis Streams conserva tareas ante reinicios.
Las tareas pendientes pueden reclamarse con XAUTOCLAIM tras un crash.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import socket
from typing import Any

from langgraph.checkpoint.redis.aio import AsyncRedisSaver
from langgraph.types import Command
from redis.asyncio import Redis

from app.config import AppConfig
from app.graph import build_graph
from app.jobs import JobStore
from app.orchestrator.settings import Settings
from app.policy import terminal_status

logger = logging.getLogger("coderhouse.e7.worker")


class Worker:
    def __init__(self, store: JobStore, graph: Any, cfg: AppConfig):
        self.store, self.graph, self.cfg = store, graph, cfg

    async def process(self, job_id: str, kind: str) -> None:
        row = await self.store.get(job_id)
        if row is None:
            logger.warning("Job inexistente: %s", job_id)
            return
        if terminal_status(row["status"]) or row["status"] == "WAITING_APPROVAL":
            return
        if kind == "start" and row["status"] == "QUEUED_RESUME":
            return
        if kind == "resume" and row["status"] not in ("QUEUED_RESUME", "RUNNING"):
            return

        # Un thread_id único por trabajo: aget_state recupera checkpoints de Redis.
        config = {
            "configurable": {"thread_id": job_id},
            "recursion_limit": Settings().recursion_limit,
            "run_name": "E7_orquestador",
            "tags": ["coderhouse-e7", row["action"], "load-test" if row.get("batch_id") else "interactive"],
            "metadata": {"job_id": job_id, "batch_id": row.get("batch_id") or "manual", "action": row["action"]},
        }
        try:
            await self.store.update(job_id, "RUNNING")
            snapshot = await self.graph.aget_state(config)

            if kind == "resume":
                # El valor fue guardado al encolar la aprobación (sin posibilidad de cambiarlo).
                raw = await self.store.redis.hget(f"e7:job:{job_id}", "approval_decision")
                if raw not in ("approved", "rejected"):
                    raise RuntimeError("La decisión humana no está disponible en Redis.")
                if not snapshot.next or "approval" not in snapshot.next:
                    # Puede ocurrir si el worker completó la reanudación y cayó antes del HSET.
                    if not snapshot.values or "approval_granted" not in snapshot.values:
                        raise RuntimeError("Checkpoint inválido para reanudar la aprobación.")
                    state = snapshot.values
                else:
                    state = await self.graph.ainvoke(Command(resume={"approved": raw == "approved"}), config)
            else:
                if snapshot.values and snapshot.values.get("job_id") == job_id:
                    # Recuperación tras caída de worker: el grafo checkpointed puede continuar.
                    if snapshot.next and "approval" in snapshot.next:
                        state = snapshot.values
                    elif snapshot.next:
                        state = await self.graph.ainvoke(None, config)
                    else:
                        state = snapshot.values
                else:
                    state = await self.graph.ainvoke({
                        "job_id": job_id,
                        "action": row["action"],
                        "question": row["question"],
                        "messages": [],
                        "contributions": [],
                        "route_history": [],
                    }, config)

            snapshot = await self.graph.aget_state(config)
            current = snapshot.values or state
            if snapshot.next and "approval" in snapshot.next:
                interrupts = list(snapshot.interrupts or [])
                prompt = interrupts[0].value if interrupts else {
                    "kind": "human_approval", "job_id": job_id, "action": row["action"],
                    "preview": current.get("final_answer", "")[:1200],
                }
                await self.store.update(
                    job_id, "WAITING_APPROVAL", approval_requested=prompt,
                    validation=current.get("checks", {}), route_history=current.get("route_history", []),
                    result=current.get("final_answer", ""),
                )
                logger.info("Job %s suspendido para HITL", job_id)
                return

            if row["action"] == "publish_report":
                if current.get("approval_granted") is False:
                    final_status = "REJECTED"
                elif current.get("publication_status") == "published":
                    final_status = "DONE"
                else:
                    raise RuntimeError("La ejecución crítica terminó sin publicación ni rechazo.")
            else:
                # Un análisis sin evidencia es una respuesta parcial, no un error de worker.
                final_status = "DONE"

            await self.store.update(job_id, final_status,
                                    result=current.get("final_answer", ""),
                                    validation=current.get("checks", {}),
                                    route_history=current.get("route_history", []),
                                    publication_status=current.get("publication_status", ""),
                                    approval_requested={})
            logger.info("Job %s completado: %s", job_id, final_status)
        except Exception as exc:
            logger.exception("Falló la ejecución %s", job_id)
            # No dejar un job bloqueado en RUNNING por errores en segundo plano.
            await self.store.update(job_id, "FAILED", error=f"{type(exc).__name__}: {str(exc)[:300]}")

    async def consume(self, index: int) -> None:
        consumer = f"{socket.gethostname()}-{os.getpid()}-{index}"
        cycles = 0
        while True:
            try:
                # Recuperar mensajes del consumidor que murió antes de XACK.
                if cycles % 6 == 0:
                    reclaimed = await self.store.redis.xautoclaim(
                        self.cfg.stream_name, self.cfg.worker_group, consumer,
                        min_idle_time=self.cfg.claim_idle_ms, start_id="0-0", count=5,
                    )
                    for msg_id, payload in reclaimed[1]:
                        await self._handle(msg_id, payload)
                cycles += 1
                data = await self.store.redis.xreadgroup(
                    self.cfg.worker_group, consumer,
                    {self.cfg.stream_name: ">"}, count=1, block=2000,
                )
                for _, events in data:
                    for msg_id, payload in events:
                        await self._handle(msg_id, payload)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Error del consumidor %s; reintentando", consumer)
                await asyncio.sleep(2)

    async def _handle(self, msg_id: str, payload: dict[str, str]) -> None:
        # Un lock Redis evita ejecutar dos veces un mismo thread si XAUTOCLAIM
        # recupera un mensaje mientras todavía lo procesa un consumidor lento.
        job_id = payload["job_id"]
        lock_key = f"e7:lock:{job_id}"
        token = f"{os.getpid()}-{id(asyncio.current_task())}"
        acquired = await self.store.redis.set(lock_key, token, nx=True, ex=900)
        if not acquired:
            return  # No ACK: otro consumidor puede recuperarlo si el dueño cae.
        try:
            await self.process(job_id, payload.get("kind", "start"))
            # Solo confirmar después de persistir la transición del trabajo.
            await self.store.redis.xack(self.cfg.stream_name, self.cfg.worker_group, msg_id)
        except Exception:
            logger.exception("No se pudo gestionar el mensaje %s", msg_id)
        finally:
            # Desbloquear solo si seguimos siendo propietarios del lock.
            await self.store.redis.eval(
                'if redis.call("GET", KEYS[1]) == ARGV[1] then '
                'return redis.call("DEL", KEYS[1]) else return 0 end',
                1, lock_key, token,
            )


async def run_worker() -> None:
    cfg = AppConfig()
    cfg.validate(require_approval_key=False)
    Settings().validate()
    redis = Redis.from_url(cfg.redis_url, decode_responses=True)
    try:
        await redis.ping()
        store = JobStore(redis, cfg)
        await store.ensure_group()
        async with AsyncRedisSaver.from_conn_string(cfg.redis_url) as saver:
            await saver.asetup()

            async def publish_report(job_id: str, answer: str) -> dict[str, Any]:
                # Herramienta con efecto lateral SIMULADO. SET NX la hace idempotente
                # frente a reintentos o reanudaciones del grafo tras una caída.
                key = f"e7:published:{job_id}"
                inserted = await redis.set(key, answer, nx=True)
                return {"job_id": job_id, "destination": key,
                        "published": bool(inserted), "already_published": not bool(inserted)}

            graph = build_graph(checkpointer=saver, publish_callback=publish_report)
            worker = Worker(store, graph, cfg)
            logger.info("Worker iniciado con %d consumidores", cfg.worker_concurrency)
            async with asyncio.TaskGroup() as tg:
                for i in range(cfg.worker_concurrency):
                    tg.create_task(worker.consume(i))
    finally:
        await redis.aclose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
    asyncio.run(run_worker())
