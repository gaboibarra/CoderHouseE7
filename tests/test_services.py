"""Pruebas sin consumo de API: datos y fórmulas verificables."""

from app.orchestrator.services import compare_reports, load_documents, search_documents, tokenize


def test_dataset_has_unique_ids():
    docs = load_documents()
    assert len(docs) == 6
    assert len({item["source_id"] for item in docs}) == len(docs)


def test_search_retrieves_both_periods_and_policy():
    result = search_documents(
        "Investigá reportes de octubre y noviembre 2026 API pagos, errores 5xx, latencia p95 y política de calidad"
    )
    found = {doc["source_id"] for doc in result["results"]}
    assert {"api-pagos-2026-10", "api-pagos-2026-11", "politica-calidad-api-pagos"} <= found


def test_search_accent_normalization():
    assert tokenize("POLÍTICA") == tokenize("politica")


def test_search_empty_query_returns_error():
    assert search_documents("  ")["ok"] is False


def test_search_limit_validated():
    assert search_documents("pagos", 0)["ok"] is False


def test_calculation_rates_and_deltas():
    result = compare_reports("api-pagos-2026-10", "api-pagos-2026-11")
    assert result["ok"] is True
    assert result["before"]["error_rate_pct"] == 1.5
    assert result["after"]["error_rate_pct"] == 0.6
    assert result["change"]["error_rate_percentage_points"] == -0.9
    assert result["change"]["error_rate_relative_pct"] == -60.0
    assert result["change"]["p95_latency_ms"] == -120.0
    assert result["change"]["p95_latency_relative_pct"] == -16.9


def test_quality_policy():
    result = compare_reports("api-pagos-2026-10", "api-pagos-2026-11")
    assert result["quality_policy"]["after_meets_both"] is True


def test_invalid_ids_do_not_invent():
    assert compare_reports("fake", "api-pagos-2026-11")["ok"] is False


def test_same_id_rejected():
    assert compare_reports("api-pagos-2026-10", "api-pagos-2026-10")["ok"] is False


def test_non_numeric_document_rejected():
    assert compare_reports("guia-idempotencia", "api-pagos-2026-11")["ok"] is False
