"""CSV export is the flat, one-row-per-run analysis format."""
import csv
import io

from agent_ledger.domain.models import RunBundle
from agent_ledger.exporting.csv_export import CSV_COLUMNS, export_csv

EXPECTED_COLUMNS = [
    "id",
    "project",
    "agent",
    "task",
    "task_type",
    "status",
    "started_at",
    "completed_at",
    "duration_seconds",
    "input_tokens",
    "output_tokens",
    "cost",
    "friction",
    "eval_score_avg",
    "eval_count",
    "note_count",
    "error_count",
    "artifact_count",
]


def parse(text):
    rows = list(csv.reader(io.StringIO(text)))
    header, records = rows[0], rows[1:]
    return [dict(zip(header, record)) for record in records]


def test_header_order_is_exact():
    assert CSV_COLUMNS == EXPECTED_COLUMNS
    assert export_csv([]) == ",".join(EXPECTED_COLUMNS) + "\n"


def test_one_row_per_run_with_derived_columns(full_bundle):
    (record,) = parse(export_csv([full_bundle]))
    assert record["id"] == "3"
    assert record["status"] == "succeeded"
    assert record["duration_seconds"] == "724"
    assert record["cost"] == "0.85"
    assert record["eval_score_avg"] == "82.5"
    assert record["eval_count"] == "2"
    assert record["note_count"] == "0"
    assert record["error_count"] == "1"
    assert record["artifact_count"] == "1"


def test_missing_values_are_empty_cells(make_run):
    run = make_run()
    run.id = 1
    (record,) = parse(export_csv([RunBundle(run=run)]))
    assert record["task_type"] == ""
    assert record["completed_at"] == ""
    assert record["cost"] == ""
    assert record["friction"] == ""
    assert record["eval_score_avg"] == ""


def test_commas_quotes_and_newlines_in_task_round_trip(make_run):
    tricky = 'say "hello, world"\nthen fail'
    run = make_run(task=tricky)
    run.id = 1
    (record,) = parse(export_csv([RunBundle(run=run)]))
    assert record["task"] == tricky


def test_line_endings_are_unix(full_bundle):
    text = export_csv([full_bundle])
    assert "\r" not in text
    assert text.endswith("\n")
