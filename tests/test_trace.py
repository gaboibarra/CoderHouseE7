"""La traza es un registro de acciones, no una cadena de pensamiento."""

import json

from app.observability import public_trace, write_trace


def test_trace_exports_auditable_fields(tmp_path):
    data = public_trace("consulta", {
        "route_history": ["supervisor -> research", "supervisor -> analysis"],
        "contributions": [{"agent": "research", "event": "search", "detail": {"source_ids": ["A"]}}],
        "checks": {"ready": False},
        "research_sources": [{"source_id": "A"}],
        "completed": False,
    }, model="modelo-ejemplo")
    output = write_trace(data, tmp_path / "trace.json")
    loaded = json.loads(output.read_text(encoding="utf-8"))
    assert loaded["route_history"][1] == "supervisor -> analysis"
    assert loaded["dataset"].startswith("FICTICIO")
    assert "api_key" not in loaded
