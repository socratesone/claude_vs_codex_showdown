"""List and detail views: behavioral substring assertions, not golden screens."""
from datetime import datetime, timezone

from agent_ledger.domain.models import RunBundle, Status
from agent_ledger.reporting.views import render_run_detail, render_run_list

T0 = datetime(2026, 7, 1, 12, 0, 0, tzinfo=timezone.utc)


class TestRunList:
    def test_empty_list_says_so(self):
        assert render_run_list([]) == "No runs match."

    def test_columns_and_values_appear(self, full_bundle):
        text = render_run_list([full_bundle])
        header, row = text.splitlines()
        for title in ["ID", "PROJECT", "AGENT", "STATUS", "STARTED", "DURATION", "COST", "EVAL"]:
            assert title in header
        assert "succeeded" in row
        assert "2026-07-01 12:00" in row
        assert "12m 04s" in row
        assert "0.85" in row
        assert "82.5 (2)" in row

    def test_missing_metrics_render_as_dashes(self, make_run):
        run = make_run()
        run.id = 1
        row = render_run_list([RunBundle(run=run)]).splitlines()[1]
        assert "—" in row

    def test_long_tasks_are_truncated_with_an_ellipsis(self, make_run):
        run = make_run(task="x" * 60)
        run.id = 1
        text = render_run_list([RunBundle(run=run)])
        assert "…" in text
        assert "x" * 60 not in text

    def test_zero_duration_is_not_mistaken_for_missing(self, make_run):
        run = make_run(status=Status.CANCELLED, completed_at=T0)
        run.id = 1
        row = render_run_list([RunBundle(run=run)]).splitlines()[1]
        assert "0s" in row


class TestRunDetail:
    def test_all_fields_and_sections_appear(self, full_bundle):
        text = render_run_detail(full_bundle)
        assert "Run 3: succeeded" in text
        assert "project:" in text and "ledger" in text
        assert "task type:" in text and "feature" in text
        assert "2026-07-01 12:00 UTC" in text
        assert "duration:" in text and "12m 04s" in text
        assert "input tokens:" in text and "120,000" in text
        assert "cost:" in text and "0.85" in text
        assert "eval score:" in text and "82.5 (2)" in text
        assert "Evaluations (2):" in text
        assert "87 by rubric-v2 (correctness) — missed an edge case" in text
        assert "78 by human" in text
        assert "Notes (1):" in text
        assert "[error]" in text and "TypeError in exporter" in text
        assert "Artifacts (1):" in text
        assert "./transcripts/run3.json" in text

    def test_running_run_dashes_completion_fields(self, make_run):
        run = make_run()
        run.id = 1
        text = render_run_detail(RunBundle(run=run))
        assert "completed:" in text
        assert "duration:" in text
        assert "—" in text
        assert "Evaluations (0):" in text
