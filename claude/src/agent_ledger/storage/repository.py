from __future__ import annotations

import sqlite3
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from agent_ledger.domain.filters import RunFilter
from agent_ledger.domain.models import Artifact, Evaluation, Note, Run
from agent_ledger.storage.schema import create_schema


def connect(path: str | Path) -> sqlite3.Connection:
    if str(path) != ":memory:":
        Path(path).expanduser().parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    create_schema(conn)
    return conn


def _to_db_datetime(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat()


def _from_db_datetime(value: str | None) -> datetime | None:
    return None if value is None else datetime.fromisoformat(value)


def _to_db_cost(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def _from_db_cost(value: str | None) -> Decimal | None:
    return None if value is None else Decimal(value)


def _where(f: RunFilter) -> tuple[str, list]:
    """The single executable definition of RunFilter semantics."""
    criteria = (
        ("project = ?", f.project),
        ("agent = ?", f.agent),
        ("status = ?", None if f.status is None else f.status.value),
        ("task_type = ?", f.task_type),
        ("started_at >= ?", None if f.since is None else f.since.isoformat()),
        ("started_at < ?", None if f.until is None else f.until.isoformat()),
    )
    clauses = [sql for sql, value in criteria if value is not None]
    params: list = [value for _, value in criteria if value is not None]
    sql = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    sql += " ORDER BY started_at DESC, id DESC"
    if f.limit is not None:
        sql += " LIMIT ?"
        params.append(f.limit)
    return sql, params


def _run_from_row(row: sqlite3.Row) -> Run:
    return Run(
        project=row["project"],
        agent=row["agent"],
        task=row["task"],
        task_type=row["task_type"],
        status=row["status"],
        started_at=_from_db_datetime(row["started_at"]),
        completed_at=_from_db_datetime(row["completed_at"]),
        input_tokens=row["input_tokens"],
        output_tokens=row["output_tokens"],
        cost=_from_db_cost(row["cost"]),
        friction=row["friction"],
        id=row["id"],
    )


def _evaluation_from_row(row: sqlite3.Row) -> Evaluation:
    return Evaluation(
        run_id=row["run_id"],
        evaluator=row["evaluator"],
        score=row["score"],
        created_at=_from_db_datetime(row["created_at"]),
        criteria=row["criteria"],
        notes=row["notes"],
        id=row["id"],
    )


def _note_from_row(row: sqlite3.Row) -> Note:
    return Note(
        run_id=row["run_id"],
        kind=row["kind"],
        text=row["text"],
        created_at=_from_db_datetime(row["created_at"]),
        id=row["id"],
    )


def _artifact_from_row(row: sqlite3.Row) -> Artifact:
    return Artifact(
        run_id=row["run_id"],
        path=row["path"],
        created_at=_from_db_datetime(row["created_at"]),
        id=row["id"],
    )


class SqliteRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def insert_run(self, run: Run) -> Run:
        cursor = self._conn.execute(
            """INSERT INTO runs (project, agent, task, task_type, status, started_at,
                                 completed_at, input_tokens, output_tokens, cost, friction)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            self._run_values(run),
        )
        self._conn.commit()
        run.id = cursor.lastrowid
        return run

    def update_run(self, run: Run) -> None:
        self._conn.execute(
            """UPDATE runs SET project = ?, agent = ?, task = ?, task_type = ?, status = ?,
                               started_at = ?, completed_at = ?, input_tokens = ?,
                               output_tokens = ?, cost = ?, friction = ?
               WHERE id = ?""",
            (*self._run_values(run), run.id),
        )
        self._conn.commit()

    def get_run(self, run_id: int) -> Run | None:
        row = self._conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        return None if row is None else _run_from_row(row)

    def list_runs(self, run_filter: RunFilter) -> list[Run]:
        clause, params = _where(run_filter)
        rows = self._conn.execute(f"SELECT * FROM runs{clause}", params)
        return [_run_from_row(row) for row in rows]

    @staticmethod
    def _run_values(run: Run) -> tuple:
        return (
            run.project,
            run.agent,
            run.task,
            run.task_type,
            run.status.value,
            _to_db_datetime(run.started_at),
            _to_db_datetime(run.completed_at),
            run.input_tokens,
            run.output_tokens,
            _to_db_cost(run.cost),
            run.friction,
        )

    def insert_evaluation(self, evaluation: Evaluation) -> Evaluation:
        cursor = self._conn.execute(
            """INSERT INTO evaluations (run_id, evaluator, criteria, score, notes, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                evaluation.run_id,
                evaluation.evaluator,
                evaluation.criteria,
                evaluation.score,
                evaluation.notes,
                _to_db_datetime(evaluation.created_at),
            ),
        )
        self._conn.commit()
        evaluation.id = cursor.lastrowid
        return evaluation

    def evaluations_for(self, run_id: int) -> list[Evaluation]:
        rows = self._conn.execute(
            "SELECT * FROM evaluations WHERE run_id = ? ORDER BY id", (run_id,)
        )
        return [_evaluation_from_row(row) for row in rows]

    def insert_note(self, note: Note) -> Note:
        cursor = self._conn.execute(
            "INSERT INTO notes (run_id, kind, text, created_at) VALUES (?, ?, ?, ?)",
            (note.run_id, note.kind.value, note.text, _to_db_datetime(note.created_at)),
        )
        self._conn.commit()
        note.id = cursor.lastrowid
        return note

    def notes_for(self, run_id: int) -> list[Note]:
        rows = self._conn.execute("SELECT * FROM notes WHERE run_id = ? ORDER BY id", (run_id,))
        return [_note_from_row(row) for row in rows]

    def insert_artifact(self, artifact: Artifact) -> Artifact:
        cursor = self._conn.execute(
            "INSERT INTO artifacts (run_id, path, created_at) VALUES (?, ?, ?)",
            (artifact.run_id, artifact.path, _to_db_datetime(artifact.created_at)),
        )
        self._conn.commit()
        artifact.id = cursor.lastrowid
        return artifact

    def artifacts_for(self, run_id: int) -> list[Artifact]:
        rows = self._conn.execute(
            "SELECT * FROM artifacts WHERE run_id = ? ORDER BY id", (run_id,)
        )
        return [_artifact_from_row(row) for row in rows]
