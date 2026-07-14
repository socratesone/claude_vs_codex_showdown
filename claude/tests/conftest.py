from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from agent_ledger.domain.models import (
    Artifact,
    Evaluation,
    Note,
    NoteKind,
    Run,
    RunBundle,
    Status,
)
from agent_ledger.storage.repository import SqliteRepository, connect

T0 = datetime(2026, 7, 1, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def repo():
    conn = connect(":memory:")
    yield SqliteRepository(conn)
    conn.close()


@pytest.fixture
def make_run():
    def _make(**overrides):
        fields = dict(project="ledger", agent="claude-x", task="build the exporter", started_at=T0)
        fields.update(overrides)
        return Run(**fields)

    return _make


@pytest.fixture
def full_bundle(make_run):
    """Run 3 with every field set and one of each child record."""
    run = make_run(
        task_type="feature",
        status=Status.SUCCEEDED,
        completed_at=T0 + timedelta(minutes=12, seconds=4),
        input_tokens=120_000,
        output_tokens=30_000,
        cost=Decimal("0.85"),
        friction=2,
    )
    run.id = 3
    return RunBundle(
        run=run,
        evaluations=[
            Evaluation(
                run_id=3,
                evaluator="rubric-v2",
                score=87,
                created_at=T0,
                criteria="correctness",
                notes="missed an edge case",
            ),
            Evaluation(run_id=3, evaluator="human", score=78, created_at=T0),
        ],
        notes=[Note(run_id=3, kind=NoteKind.ERROR, text="TypeError in exporter", created_at=T0)],
        artifacts=[Artifact(run_id=3, path="./transcripts/run3.json", created_at=T0)],
    )
