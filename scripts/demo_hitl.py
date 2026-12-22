"""Demostración interactiva de pausa obligatoria, aprobación y publicación ficticia."""
from __future__ import annotations
import argparse
import asyncio
import os
import sys

import httpx
from dotenv import load_dotenv

load_dotenv()


async def run(url: str) -> None:
    async with httpx.AsyncClient(base_url=url, timeout=15.0) as http:
        task = await http.post("/tasks", json={
            "question": "Compará octubre y noviembre de la API de pagos y prepará un informe para publicar con fuentes.",
            "action": "publish_report",
        })
        task.raise_for_status()
        job_id = task.json()["job_id"]
        print("Trabajo crítico encolado:", job_id)
        for _ in range(150):
            await asyncio.sleep(2)
            result = await http.get(f"/tasks/{job_id}")
            result.raise_for_status()
            row = result.json()
            if row["status"] in ("WAITING_APPROVAL", "FAILED", "DONE", "REJECTED"):
                break
        else:
            raise TimeoutError("No se alcanzó la pausa HITL")
        print("Estado:", row["status"])
        if row["status"] != "WAITING_APPROVAL":
            print("Resultado:", row.get("error") or row.get("result"))
            return
        print("Vista previa:", row["approval_requested"])
        choice = input("¿Aprobar la publicación ficticia? (s/N): ").strip().lower()
        secret = os.getenv("ADMIN_APPROVAL_KEY")
        if not secret:
            raise RuntimeError("Falta ADMIN_APPROVAL_KEY en .env")
        response = await http.post(f"/tasks/{job_id}/approve",
                                   headers={"X-Approval-Key": secret},
                                   json={"approved": choice == "s"})
        response.raise_for_status()
        print("Decisión enviada:", response.json())
        for _ in range(150):
            await asyncio.sleep(2)
            response = await http.get(f"/tasks/{job_id}")
            response.raise_for_status()
            current = response.json()
            if current["status"] in ("DONE", "FAILED", "REJECTED"):
                print("Estado final:", current["status"])
                print("Publicación:", current.get("publication_status"))
                print("Resultado:", current.get("result") or current.get("error"))
                return
        raise TimeoutError("No hubo estado terminal tras reanudar")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    args = ap.parse_args()
    asyncio.run(run(args.url))
