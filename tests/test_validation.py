"""Pruebas de control de procedencia entre el investigador y el analista."""

from app.orchestrator.services import compare_reports, search_documents, validate_shared_state


QUERY = "octubre noviembre 2026 api pagos errores 5xx latencia p95 política calidad"


def test_empty_state_is_not_ready():
    result = validate_shared_state({})
    assert result["ready"] is False
    assert "research_ok" in result["issues"]


def test_research_alone_is_not_enough():
    sources = search_documents(QUERY)["results"]
    result = validate_shared_state({"research_sources": sources})
    assert result["research_ok"] is True
    assert result["analysis_ok"] is False


def test_matching_evidence_allows_synthesis():
    result = validate_shared_state({
        "research_sources": search_documents(QUERY)["results"],
        "analysis_result": compare_reports("api-pagos-2026-10", "api-pagos-2026-11"),
    })
    assert result["ready"] is True


def test_unretrieved_policy_blocks_synthesis():
    sources = [d for d in search_documents(QUERY)["results"] if d["category"] != "policy"]
    result = validate_shared_state({
        "research_sources": sources,
        "analysis_result": compare_reports("api-pagos-2026-10", "api-pagos-2026-11"),
    })
    assert result["source_match"] is False
    assert result["ready"] is False


def test_hallucinated_analysis_blocked():
    result = validate_shared_state({
        "research_sources": search_documents(QUERY)["results"],
        "analysis_result": {"ok": False, "error": "sin datos"},
    })
    assert result["analysis_ok"] is False
