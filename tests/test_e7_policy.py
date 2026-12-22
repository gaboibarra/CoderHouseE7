"""Pruebas puras, sin Redis ni APIs externas."""
import pytest
from app.policy import needs_approval, percentile_nearest_rank, terminal_status
from app.schemas import TaskCreate


def test_analyze_does_not_require_approval():
    assert not needs_approval("analyze")


def test_publish_requires_approval():
    assert needs_approval("publish_report")


def test_percentile_nearest_rank_five_items():
    assert percentile_nearest_rank([100, 50, 70, 90, 30]) == 100


def test_percentile_one_item():
    assert percentile_nearest_rank([123.4]) == 123.4


def test_percentile_requires_data():
    with pytest.raises(ValueError):
        percentile_nearest_rank([])


def test_status_terminal():
    assert terminal_status("DONE")
    assert terminal_status("FAILED")
    assert terminal_status("REJECTED")
    assert not terminal_status("WAITING_APPROVAL")


def test_task_schema_validation():
    task = TaskCreate(question="Comparar octubre y noviembre en la API", action="publish_report")
    assert task.action == "publish_report"
    with pytest.raises(Exception):
        TaskCreate(question="a")


def test_task_batch_id_validated():
    with pytest.raises(Exception):
        TaskCreate(question="Comparar octubre y noviembre", batch_id="no vale con espacios")
