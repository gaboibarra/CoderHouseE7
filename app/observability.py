"""Exportación de trazas auditables: sin pensamiento oculto ni API keys."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def public_trace(question: str, state: dict[str, Any], *, model: str) -> dict[str, Any]:
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "dataset": "FICTICIO / educativo, no producción",
        "model": model,
        "question": question,
        "route_history": state.get("route_history", []),
        "contributions": state.get("contributions", []),
        "validation": state.get("checks", {}),
        "research_sources": [doc.get("source_id") for doc in state.get("research_sources", [])],
        "analysis_result": state.get("analysis_result", {}),
        "completed": state.get("completed", False),
        "final_answer": state.get("final_answer", ""),
    }


def write_trace(data: dict[str, Any], destination: str | Path) -> Path:
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path
