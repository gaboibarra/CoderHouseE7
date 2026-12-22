"""Envía EXACTAMENTE 5 POST concurrentes y espera resultados por polling.

No falsifica costos. Para el COSTO/token ver LangSmith, filtrando por batch_id.
El p95 impreso aquí es E2E del cliente, no la métrica de LangSmith.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import httpx

from app.policy import percentile_nearest_rank, terminal_status

QUESTION = ("Compará las tasas 5xx y la latencia p95 de la API de pagos "
            "entre octubre y noviembre de 2026, con sus fuentes y política de calidad.")


async def run(base_url: str, timeout: float, interval: float) -> None:
    batch_id = "e7_" + datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]
    jobs: list[dict] = []
    async with httpx.AsyncClient(base_url=base_url, timeout=15.0) as http:
        async def submit_one(i: int) -> dict:
            start = time.perf_counter()
            response = await http.post("/tasks", json={
                "question": QUESTION, "action": "analyze", "batch_id": batch_id,
            })
            response.raise_for_status()
            if response.status_code != 202:
                raise ValueError(f"Se esperaba HTTP 202, recibimos {response.status_code}.")
            return {"number": i, "submitted_at": start, "job_id": response.json()["job_id"],
                    "submit_latency_ms": round((time.perf_counter() - start)*1000, 2)}

        # gather dispara las cinco peticiones en paralelo; el worker las procesa
        # con su propia concurrencia (WORKER_CONCURRENCY=5 por defecto).
        jobs = await asyncio.gather(*(submit_one(i) for i in range(1, 6)))
        print("Batch para filtrar en LangSmith:", batch_id)
        for job in jobs:
            print("HTTP 202 |", job["number"], job["job_id"], "submit_ms", job["submit_latency_ms"])

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            pending = [j for j in jobs if "finished_at" not in j]
            if not pending:
                break
            async def check(job):
                res = await http.get(f"/tasks/{job['job_id']}")
                res.raise_for_status()
                return job, res.json()
            for job, row in await asyncio.gather(*(check(j) for j in pending)):
                if terminal_status(row["status"]):
                    job["finished_at"] = time.perf_counter()
                    job["status"] = row["status"]
                    job["duration_ms"] = round((job["finished_at"] - job["submitted_at"])*1000, 2)
                    job["validation"] = row.get("validation")
            await asyncio.sleep(interval)

    for job in jobs:
        job.pop("submitted_at", None)
        job.pop("finished_at", None)
        job.setdefault("status", "TIMEOUT")
    successes = [j for j in jobs if j["status"] == "DONE"]
    durations = [j["duration_ms"] for j in successes]
    output = {"batch_id":batch_id,"results":jobs, "completed":len(successes),
              "p95_e2e_ms":percentile_nearest_rank(durations) if durations else None,
              "p95_submit_ms":percentile_nearest_rank([j["submit_latency_ms"] for j in jobs])}
    destination = Path("results") / f"carga_{batch_id}.json"
    destination.parent.mkdir(exist_ok=True)
    destination.write_text(json.dumps(output, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nFinalizados: {len(successes)}/5 | p95 HTTP POST: {output['p95_submit_ms']} ms")
    print("p95 E2E cliente (nearest-rank):", output["p95_e2e_ms"], "ms")
    print("Costo por ejecución y latencia de trazas: capturar en LangSmith, NO inferirlos de estos tiempos.")
    print("Reporte local:", destination)
    if len(successes) != 5:
        raise SystemExit("La corrida no terminó con cinco resultados DONE; revisá worker y trazas.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Cinco solicitudes concurrentes de CoderHouse E7")
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--timeout", type=float, default=300)
    parser.add_argument("--interval", type=float, default=2)
    options = parser.parse_args()
    asyncio.run(run(options.url, options.timeout, options.interval))
