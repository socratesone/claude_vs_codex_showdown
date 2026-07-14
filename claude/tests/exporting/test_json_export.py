"""JSON export is the lossless, nested format."""
import json

from agent_ledger.domain.models import RunBundle
from agent_ledger.exporting.json_export import export_json


def test_empty_export_is_an_empty_array():
    assert json.loads(export_json([])) == []


def test_one_object_per_run_with_nested_children(full_bundle):
    (data,) = json.loads(export_json([full_bundle]))
    assert data["id"] == 3
    assert [e["evaluator"] for e in data["evaluations"]] == ["rubric-v2", "human"]
    assert data["evaluations"][0]["score"] == 87
    assert data["evaluations"][0]["criteria"] == "correctness"
    assert data["notes"][0]["kind"] == "error"
    assert data["notes"][0]["text"] == "TypeError in exporter"
    assert data["artifacts"][0]["path"] == "./transcripts/run3.json"


def test_cost_is_a_string_so_decimals_survive(full_bundle):
    (data,) = json.loads(export_json([full_bundle]))
    assert data["cost"] == "0.85"
    assert isinstance(data["cost"], str)


def test_datetimes_are_iso_8601_utc(full_bundle):
    (data,) = json.loads(export_json([full_bundle]))
    assert data["started_at"] == "2026-07-01T12:00:00+00:00"
    assert data["completed_at"] == "2026-07-01T12:12:04+00:00"
    assert data["evaluations"][0]["created_at"] == "2026-07-01T12:00:00+00:00"


def test_derived_fields_are_included(full_bundle):
    (data,) = json.loads(export_json([full_bundle]))
    assert data["duration_seconds"] == 724
    assert data["eval_score_avg"] == 82.5
    assert data["eval_count"] == 2


def test_missing_values_export_as_null_and_empty_lists(make_run):
    run = make_run()
    run.id = 1
    (data,) = json.loads(export_json([RunBundle(run=run)]))
    assert data["task_type"] is None
    assert data["completed_at"] is None
    assert data["duration_seconds"] is None
    assert data["cost"] is None
    assert data["friction"] is None
    assert data["eval_score_avg"] is None
    assert data["eval_count"] == 0
    assert data["evaluations"] == [] and data["notes"] == [] and data["artifacts"] == []


def test_unicode_survives_unescaped(make_run):
    run = make_run(task="café ☕ export")
    run.id = 1
    text = export_json([RunBundle(run=run)])
    assert "café ☕ export" in text
