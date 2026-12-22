"""Búsqueda y cómputo determinísticos sobre un corpus de demostración.

Esta capa NO necesita OpenAI ni LangGraph: facilita pruebas unitarias rápidas.
Los informes son FICTICIOS, no métricas de una empresa real.
"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parents[2]
DATA_FILE = BASE_DIR / "data" / "knowledge_base.json"


def load_documents(path: Path = DATA_FILE) -> list[dict[str, Any]]:
    documents = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(documents, list):
        raise ValueError("La base documental debe ser una lista JSON.")
    ids = [item["source_id"] for item in documents]
    if len(ids) != len(set(ids)):
        raise ValueError("Hay source_id duplicados en la base.")
    return documents


def tokenize(value: str) -> set[str]:
    """Normaliza tildes y palabras; ignora conectores frecuentes."""
    normalized = unicodedata.normalize("NFKD", value.lower())
    plain = "".join(char for char in normalized if not unicodedata.combining(char))
    stopwords = {"de", "del", "el", "la", "y", "en", "los", "las", "por", "para", "como", "que", "un", "una", "con", "al", "entre", "su"}
    return {term for term in re.findall(r"[a-z0-9]+", plain) if len(term) > 1 and term not in stopwords}


def search_documents(query: str, limit: int = 4) -> dict[str, Any]:
    """Simula una búsqueda documental relevante; NO consulta Internet."""
    if not query.strip():
        return {"ok": False, "error": "La consulta no puede estar vacía.", "results": []}
    if not 1 <= limit <= 10:
        return {"ok": False, "error": "limit debe estar entre 1 y 10.", "results": []}
    terms = tokenize(query)
    scored: list[tuple[int, dict[str, Any]]] = []
    for document in load_documents():
        header = tokenize(" ".join([document["source_id"], document["title"], document["category"], " ".join(document.get("tags", []))]))
        body = tokenize(document["content"])
        score = len(terms & header) * 3 + len(terms & body)
        if score:
            scored.append((score, document))
    scored.sort(key=lambda pair: (-pair[0], pair[1]["source_id"]))
    return {
        "ok": True,
        "query": query,
        "results": [
            {
                "source_id": doc["source_id"],
                "title": doc["title"],
                "category": doc["category"],
                "content": doc["content"],
                "metrics": doc.get("metrics", {}),
            }
            for _, doc in scored[:limit]
        ],
    }


def compare_reports(before_id: str, after_id: str) -> dict[str, Any]:
    """Calcula KPI sin permitir que el LLM invente cantidades o fuentes."""
    indexed = {doc["source_id"]: doc for doc in load_documents()}
    if before_id == after_id:
        return {"ok": False, "error": "Los IDs de los períodos deben ser diferentes."}
    if before_id not in indexed or after_id not in indexed:
        return {"ok": False, "error": "Uno de los documentos solicitados no existe."}

    before = indexed[before_id].get("metrics")
    after = indexed[after_id].get("metrics")
    if not before or not after:
        return {"ok": False, "error": "Los documentos seleccionados no son informes numéricos."}
    if before["requests"] <= 0 or after["requests"] <= 0:
        return {"ok": False, "error": "El número de solicitudes debe ser positivo."}

    error_before = 100 * before["errors_5xx"] / before["requests"]
    error_after = 100 * after["errors_5xx"] / after["requests"]
    p95_before = float(before["p95_latency_ms"])
    p95_after = float(after["p95_latency_ms"])
    policy = next(doc for doc in indexed.values() if doc.get("category") == "policy")
    thresholds = policy["thresholds"]

    return {
        "ok": True,
        "source_ids": [before_id, after_id, policy["source_id"]],
        "before": {
            "period": before["period"], "requests": before["requests"],
            "errors_5xx": before["errors_5xx"],
            "error_rate_pct": round(error_before, 3), "p95_latency_ms": p95_before,
        },
        "after": {
            "period": after["period"], "requests": after["requests"],
            "errors_5xx": after["errors_5xx"],
            "error_rate_pct": round(error_after, 3), "p95_latency_ms": p95_after,
        },
        "change": {
            "error_rate_percentage_points": round(error_after - error_before, 3),
            "error_rate_relative_pct": round((error_after - error_before) / error_before * 100, 2) if error_before else None,
            "p95_latency_ms": round(p95_after - p95_before, 2),
            "p95_latency_relative_pct": round((p95_after - p95_before) / p95_before * 100, 2) if p95_before else None,
        },
        "quality_policy": {
            "max_error_rate_pct": thresholds["max_error_rate_pct"],
            "max_p95_latency_ms": thresholds["max_p95_latency_ms"],
            "after_meets_both": error_after <= thresholds["max_error_rate_pct"] and p95_after <= thresholds["max_p95_latency_ms"],
        },
    }


def validate_shared_state(state: dict[str, Any]) -> dict[str, Any]:
    """Rúbrica verificable: analiza evidencias, no prosa persuasiva del LLM."""
    sources = state.get("research_sources") or []
    calculation = state.get("analysis_result") or {}
    ids = {item.get("source_id") for item in sources}
    has_research = len(ids) >= 2
    has_analysis = calculation.get("ok") is True
    # El cálculo debe provenir íntegramente de documentos realmente encontrados.
    source_ids = calculation.get("source_ids", [])
    sources_match = bool(has_analysis and len(source_ids) >= 3 and set(source_ids).issubset(ids))
    checks = {
        "research_ok": has_research,
        "analysis_ok": has_analysis,
        "source_match": sources_match,
        "ready": has_research and has_analysis and sources_match,
    }
    checks["issues"] = [key for key in ("research_ok", "analysis_ok", "source_match") if not checks[key]]
    return checks
