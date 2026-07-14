"""Persistence: schema creation, exact round-trips, foreign-key integrity, filtering SQL."""
import sqlite3
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from agent_ledger.domain.filters import RunFilter
from agent_ledger.domain.models import Artifact, Evaluation, Note, NoteKind, Status
from agent_ledger.storage.repository import SqliteRepository, connect

T0 = datetime(2026, 7, 1, 12, 0, 0, tzinfo=timezone.utc)


class TestConnect:
    def test_schema_creation_is_idempotent_across_connections(self, tmp_path):
        path = tmp_path / "ledger.db"
        connect(path).close()
        conn = connect(path)
        tables = {
            row["name"]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        conn.close()
        assert {"runs", "evaluations", "notes", "artifacts"} <= tables

    def test_connect_creates_missing_parent_directories(self, tmp_path):
        path = tmp_path / "deeply" / "nested" / "ledger.db"
        connect(path).close()
        assert path.exists()

    def test_schema_version_is_stamped(self):
        conn = connect(":memory:")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        conn.close()
        assert version == 1


class TestRunRoundTrip:
    def test_ids_are_assigned_sequentially(self, repo, make_run):
        assert repo.insert_run(make_run()).id == 1
        assert repo.insert_run(make_run()).id == 2

    def test_fully_populated_run_round_trips_exactly(self, repo, make_run):
        stored = repo.insert_run(
            make_run(
                task_type="feature",
                status=Status.SUCCEEDED,
                completed_at=T0 + timedelta(minutes=12, seconds=4),
                input_tokens=120_000,
                output_tokens=30_000,
                cost=Decimal("0.1"),
                friction=2,
            )
        )
        loaded = repo.get_run(stored.id)
        assert loaded == stored
        assert isinstance(loaded.cost, Decimal) and loaded.cost == Decimal("0.1")
        assert loaded.started_at.tzinfo == timezone.utc
        assert loaded.completed_at.tzinfo == timezone.utc

    def test_minimal_run_round_trips_with_nones_intact(self, repo, make_run):
        loaded = repo.get_run(repo.insert_run(make_run()).id)
        assert loaded.status is Status.RUNNING
        assert loaded.completed_at is None
        assert loaded.task_type is None
        assert loaded.input_tokens is None
        assert loaded.output_tokens is None
        assert loaded.cost is None
        assert loaded.friction is None

    def test_int64_scale_token_counts_survive(self, repo, make_run):
        big = 9_007_199_254_740_993  # beyond float53 precision
        loaded = repo.get_run(repo.insert_run(make_run(input_tokens=big)).id)
        assert loaded.input_tokens == big

    def test_missing_run_is_none(self, repo):
        assert repo.get_run(999) is None

    def test_update_run_persists_changes(self, repo, make_run):
        run = repo.insert_run(make_run())
        run.cost = Decimal("1.23")
        run.friction = 4
        run.validate()
        repo.update_run(run)
        loaded = repo.get_run(run.id)
        assert loaded.cost == Decimal("1.23")
        assert loaded.friction == 4

    def test_runs_persist_across_connections(self, tmp_path, make_run):
        path = tmp_path / "ledger.db"
        conn = connect(path)
        run_id = SqliteRepository(conn).insert_run(make_run()).id
        conn.close()
        conn = connect(path)
        loaded = SqliteRepository(conn).get_run(run_id)
        conn.close()
        assert loaded is not None and loaded.project == "ledger"


class TestChildRecords:
    def test_evaluations_round_trip_in_insertion_order(self, repo, make_run):
        run = repo.insert_run(make_run())
        first = repo.insert_evaluation(
            Evaluation(run_id=run.id, evaluator="rubric-v1", score=80, created_at=T0)
        )
        second = repo.insert_evaluation(
            Evaluation(
                run_id=run.id,
                evaluator="human",
                score=90,
                created_at=T0,
                criteria="speed",
                notes="solid",
            )
        )
        assert repo.evaluations_for(run.id) == [first, second]
        assert [e.id for e in (first, second)] == [1, 2]

    def test_notes_round_trip_with_kinds(self, repo, make_run):
        run = repo.insert_run(make_run())
        note = repo.insert_note(Note(run_id=run.id, kind=NoteKind.NOTE, text="ok", created_at=T0))
        error = repo.insert_note(
            Note(run_id=run.id, kind=NoteKind.ERROR, text="rate limited", created_at=T0)
        )
        loaded = repo.notes_for(run.id)
        assert loaded == [note, error]
        assert [n.kind for n in loaded] == [NoteKind.NOTE, NoteKind.ERROR]

    def test_artifacts_round_trip(self, repo, make_run):
        run = repo.insert_run(make_run())
        artifact = repo.insert_artifact(
            Artifact(run_id=run.id, path="./transcripts/run1.json", created_at=T0)
        )
        assert repo.artifacts_for(run.id) == [artifact]

    def test_children_are_scoped_to_their_run(self, repo, make_run):
        first = repo.insert_run(make_run())
        second = repo.insert_run(make_run())
        repo.insert_note(Note(run_id=first.id, kind=NoteKind.NOTE, text="a", created_at=T0))
        repo.insert_note(Note(run_id=second.id, kind=NoteKind.NOTE, text="b", created_at=T0))
        assert [n.text for n in repo.notes_for(first.id)] == ["a"]
        assert [n.text for n in repo.notes_for(second.id)] == ["b"]

    def test_orphan_children_are_rejected_by_foreign_keys(self, repo):
        with pytest.raises(sqlite3.IntegrityError):
            repo.insert_evaluation(
                Evaluation(run_id=999, evaluator="rubric-v1", score=50, created_at=T0)
            )

    def test_deleting_a_run_cascades_to_children_via_raw_sql(self, make_run):
        conn = connect(":memory:")
        repo = SqliteRepository(conn)
        run = repo.insert_run(make_run())
        repo.insert_note(Note(run_id=run.id, kind=NoteKind.NOTE, text="x", created_at=T0))
        repo.insert_evaluation(
            Evaluation(run_id=run.id, evaluator="rubric-v1", score=70, created_at=T0)
        )
        conn.execute("DELETE FROM runs WHERE id = ?", (run.id,))
        assert repo.notes_for(run.id) == []
        assert repo.evaluations_for(run.id) == []
        conn.close()


class TestListRunsFiltering:
    @pytest.fixture
    def three_runs(self, repo, make_run):
        first = repo.insert_run(
            make_run(project="alpha", agent="claude", task_type="feature", started_at=T0)
        )
        second = repo.insert_run(
            make_run(project="beta", agent="gpt", started_at=T0 + timedelta(hours=1))
        )
        third = repo.insert_run(
            make_run(
                project="alpha",
                agent="gpt",
                task_type="bugfix",
                started_at=T0 + timedelta(hours=2),
                status=Status.FAILED,
                completed_at=T0 + timedelta(hours=3),
            )
        )
        return first, second, third

    def ids(self, repo, run_filter):
        return [run.id for run in repo.list_runs(run_filter)]

    def test_empty_filter_returns_all_newest_first(self, repo, three_runs):
        first, second, third = three_runs
        assert self.ids(repo, RunFilter()) == [third.id, second.id, first.id]

    def test_filter_by_project(self, repo, three_runs):
        first, _, third = three_runs
        assert self.ids(repo, RunFilter(project="alpha")) == [third.id, first.id]

    def test_filter_by_agent(self, repo, three_runs):
        _, second, third = three_runs
        assert self.ids(repo, RunFilter(agent="gpt")) == [third.id, second.id]

    def test_filter_by_status(self, repo, three_runs):
        first, second, third = three_runs
        assert self.ids(repo, RunFilter(status=Status.FAILED)) == [third.id]
        assert self.ids(repo, RunFilter(status=Status.RUNNING)) == [second.id, first.id]

    def test_filter_by_task_type(self, repo, three_runs):
        _, _, third = three_runs
        assert self.ids(repo, RunFilter(task_type="bugfix")) == [third.id]

    def test_since_bound_is_inclusive(self, repo, three_runs):
        _, second, third = three_runs
        assert self.ids(repo, RunFilter(since=T0 + timedelta(hours=1))) == [third.id, second.id]

    def test_until_bound_is_exclusive(self, repo, three_runs):
        first, second, _ = three_runs
        assert self.ids(repo, RunFilter(until=T0 + timedelta(hours=2))) == [second.id, first.id]

    def test_filters_combine_with_and(self, repo, three_runs):
        first, _, _ = three_runs
        assert self.ids(repo, RunFilter(project="alpha", task_type="feature")) == [first.id]

    def test_limit_applies_after_newest_first_ordering(self, repo, three_runs):
        _, second, third = three_runs
        assert self.ids(repo, RunFilter(limit=2)) == [third.id, second.id]

    def test_inverted_time_window_returns_nothing(self, repo, three_runs):
        window = RunFilter(since=T0 + timedelta(hours=2), until=T0)
        assert self.ids(repo, window) == []

    def test_simultaneous_starts_break_ties_by_newest_id(self, repo, make_run):
        first = repo.insert_run(make_run(started_at=T0))
        second = repo.insert_run(make_run(started_at=T0))
        assert self.ids(repo, RunFilter()) == [second.id, first.id]
