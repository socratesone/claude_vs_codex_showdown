"""SQLite implementation of the run repository."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

from agent_run_ledger.domain import (
    Artifact,
    EntryKind,
    Evaluation,
    Run,
    RunEntry,
    RunFilter,
    RunStatus,
    format_timestamp,
    parse_timestamp,
)
from agent_run_ledger.repository import RepositoryError

SCHEMA_VERSION = 1

_SCHEMA_STATEMENTS = (
    """
    CREATE TABLE runs (
        id INTEGER PRIMARY KEY,
        project TEXT NOT NULL CHECK (length(trim(project)) > 0),
        model TEXT NOT NULL CHECK (length(trim(model)) > 0),
        task_type TEXT NOT NULL CHECK (length(trim(task_type)) > 0),
        task TEXT NOT NULL CHECK (length(trim(task)) > 0),
        started_at TEXT NOT NULL,
        completed_at TEXT,
        input_tokens INTEGER CHECK (input_tokens IS NULL OR input_tokens >= 0),
        output_tokens INTEGER CHECK (output_tokens IS NULL OR output_tokens >= 0),
        cost_micros INTEGER CHECK (cost_micros IS NULL OR cost_micros >= 0),
        status TEXT NOT NULL CHECK (
            status IN ('incomplete', 'succeeded', 'failed', 'cancelled')
        ),
        friction_score INTEGER CHECK (
            friction_score IS NULL OR friction_score BETWEEN 1 AND 5
        ),
        CHECK (
            (status = 'incomplete' AND completed_at IS NULL)
            OR
            (status != 'incomplete' AND completed_at IS NOT NULL)
        )
    )
    """,
    """
    CREATE TABLE evaluations (
        id INTEGER PRIMARY KEY,
        run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
        evaluator TEXT NOT NULL CHECK (length(trim(evaluator)) > 0),
        criterion TEXT NOT NULL CHECK (length(trim(criterion)) > 0),
        score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 100),
        notes TEXT,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE entries (
        id INTEGER PRIMARY KEY,
        run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
        kind TEXT NOT NULL CHECK (kind IN ('note', 'error')),
        text TEXT NOT NULL CHECK (length(trim(text)) > 0),
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE artifacts (
        id INTEGER PRIMARY KEY,
        run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
        path TEXT NOT NULL CHECK (length(trim(path)) > 0),
        created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX runs_started_at_idx ON runs(started_at DESC, id DESC)",
    "CREATE INDEX runs_project_idx ON runs(project)",
    "CREATE INDEX runs_model_idx ON runs(model)",
    "CREATE INDEX runs_task_type_idx ON runs(task_type)",
    "CREATE INDEX evaluations_run_id_idx ON evaluations(run_id)",
    "CREATE INDEX entries_run_id_idx ON entries(run_id)",
    "CREATE INDEX artifacts_run_id_idx ON artifacts(run_id)",
)


class SQLiteRunRepository:
    """Persist complete run aggregates in a local SQLite database."""

    def __init__(self, database: str | Path) -> None:
        self._database = str(Path(database).expanduser())
        try:
            Path(self._database).parent.mkdir(parents=True, exist_ok=True)
            self._initialize_schema()
        except (OSError, sqlite3.Error) as error:
            raise RepositoryError(f"cannot initialize database: {error}") from error

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self._database)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            yield connection
        finally:
            connection.close()

    def _initialize_schema(self) -> None:
        with self._connection() as connection:
            version = int(connection.execute("PRAGMA user_version").fetchone()[0])
            if version > SCHEMA_VERSION:
                raise RepositoryError(
                    f"database schema version {version} is newer than supported version "
                    f"{SCHEMA_VERSION}"
                )
            if version == SCHEMA_VERSION:
                return

            with connection:
                for statement in _SCHEMA_STATEMENTS:
                    connection.execute(statement)
                connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def create_run(self, run: Run) -> Run:
        if run.id is not None:
            raise RepositoryError("a new run cannot already have an id")
        if run.evaluations or run.entries or run.artifacts:
            raise RepositoryError("create child records after creating the run")

        try:
            with self._connection() as connection, connection:
                cursor = connection.execute(
                    """
                    INSERT INTO runs (
                        project, model, task_type, task, started_at, completed_at,
                        input_tokens, output_tokens, cost_micros, status, friction_score
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    self._run_values(run),
                )
                run_id = self._last_inserted_id(cursor)
        except sqlite3.Error as error:
            raise RepositoryError(f"cannot create run: {error}") from error

        return self.get_run(run_id)

    def update_run(self, run: Run) -> Run:
        if run.id is None:
            raise RepositoryError("cannot update a run without an id")

        try:
            with self._connection() as connection, connection:
                cursor = connection.execute(
                    """
                    UPDATE runs SET
                        project = ?, model = ?, task_type = ?, task = ?, started_at = ?,
                        completed_at = ?, input_tokens = ?, output_tokens = ?, cost_micros = ?,
                        status = ?, friction_score = ?
                    WHERE id = ?
                    """,
                    (*self._run_values(run), run.id),
                )
                if cursor.rowcount == 0:
                    raise RepositoryError(f"run {run.id} was not found")
        except sqlite3.Error as error:
            raise RepositoryError(f"cannot update run {run.id}: {error}") from error

        return self.get_run(run.id)

    def get_run(self, run_id: int) -> Run:
        try:
            with self._connection() as connection:
                row = connection.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
                if row is None:
                    raise RepositoryError(f"run {run_id} was not found")
                return self._load_run(connection, row)
        except sqlite3.Error as error:
            raise RepositoryError(f"cannot read run {run_id}: {error}") from error

    def list_runs(self, run_filter: RunFilter) -> list[Run]:
        clauses: list[str] = []
        parameters: list[object] = []
        self._add_equal_filter(clauses, parameters, "r.project", run_filter.project)
        self._add_equal_filter(clauses, parameters, "r.model", run_filter.model)
        self._add_equal_filter(clauses, parameters, "r.task_type", run_filter.task_type)
        self._add_equal_filter(
            clauses,
            parameters,
            "r.status",
            run_filter.status.value if run_filter.status is not None else None,
        )
        if run_filter.started_from is not None:
            clauses.append("r.started_at >= ?")
            parameters.append(format_timestamp(run_filter.started_from))
        if run_filter.started_to is not None:
            clauses.append("r.started_at <= ?")
            parameters.append(format_timestamp(run_filter.started_to))
        if run_filter.min_evaluation is not None:
            clauses.append("(SELECT AVG(e.score) FROM evaluations AS e WHERE e.run_id = r.id) >= ?")
            parameters.append(run_filter.min_evaluation)
        if run_filter.max_friction is not None:
            clauses.append("r.friction_score <= ?")
            parameters.append(run_filter.max_friction)

        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        query = f"SELECT r.* FROM runs AS r{where} ORDER BY r.started_at DESC, r.id DESC"
        try:
            with self._connection() as connection:
                rows = connection.execute(query, parameters).fetchall()
                return [self._load_run(connection, row) for row in rows]
        except sqlite3.Error as error:
            raise RepositoryError(f"cannot list runs: {error}") from error

    def add_evaluation(self, evaluation: Evaluation) -> Evaluation:
        if evaluation.id is not None:
            raise RepositoryError("a new evaluation cannot already have an id")
        try:
            with self._connection() as connection, connection:
                cursor = connection.execute(
                    """
                    INSERT INTO evaluations (
                        run_id, evaluator, criterion, score, notes, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        evaluation.run_id,
                        evaluation.evaluator,
                        evaluation.criterion,
                        evaluation.score,
                        evaluation.notes,
                        format_timestamp(evaluation.created_at),
                    ),
                )
                return replace(evaluation, id=self._last_inserted_id(cursor))
        except sqlite3.Error as error:
            raise RepositoryError(f"cannot add evaluation: {error}") from error

    def add_entry(self, entry: RunEntry) -> RunEntry:
        if entry.id is not None:
            raise RepositoryError("a new entry cannot already have an id")
        try:
            with self._connection() as connection, connection:
                cursor = connection.execute(
                    """
                    INSERT INTO entries (run_id, kind, text, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        entry.run_id,
                        entry.kind.value,
                        entry.text,
                        format_timestamp(entry.created_at),
                    ),
                )
                return replace(entry, id=self._last_inserted_id(cursor))
        except sqlite3.Error as error:
            raise RepositoryError(f"cannot add entry: {error}") from error

    def add_artifact(self, artifact: Artifact) -> Artifact:
        if artifact.id is not None:
            raise RepositoryError("a new artifact cannot already have an id")
        try:
            with self._connection() as connection, connection:
                cursor = connection.execute(
                    """
                    INSERT INTO artifacts (run_id, path, created_at)
                    VALUES (?, ?, ?)
                    """,
                    (artifact.run_id, artifact.path, format_timestamp(artifact.created_at)),
                )
                return replace(artifact, id=self._last_inserted_id(cursor))
        except sqlite3.Error as error:
            raise RepositoryError(f"cannot add artifact: {error}") from error

    @staticmethod
    def _run_values(run: Run) -> tuple[object, ...]:
        return (
            run.project,
            run.model,
            run.task_type,
            run.task,
            format_timestamp(run.started_at),
            format_timestamp(run.completed_at) if run.completed_at is not None else None,
            run.input_tokens,
            run.output_tokens,
            run.cost_micros,
            run.status.value,
            run.friction_score,
        )

    @staticmethod
    def _last_inserted_id(cursor: sqlite3.Cursor) -> int:
        inserted_id = cursor.lastrowid
        if inserted_id is None:
            raise RepositoryError("SQLite did not return an inserted row id")
        return inserted_id

    @staticmethod
    def _add_equal_filter(
        clauses: list[str], parameters: list[object], column: str, value: object | None
    ) -> None:
        if value is not None:
            clauses.append(f"{column} = ?")
            parameters.append(value)

    def _load_run(self, connection: sqlite3.Connection, row: sqlite3.Row) -> Run:
        run_id = int(row["id"])
        evaluations = tuple(
            self._evaluation_from_row(child)
            for child in connection.execute(
                "SELECT * FROM evaluations WHERE run_id = ? ORDER BY created_at, id", (run_id,)
            )
        )
        entries = tuple(
            self._entry_from_row(child)
            for child in connection.execute(
                "SELECT * FROM entries WHERE run_id = ? ORDER BY created_at, id", (run_id,)
            )
        )
        artifacts = tuple(
            self._artifact_from_row(child)
            for child in connection.execute(
                "SELECT * FROM artifacts WHERE run_id = ? ORDER BY created_at, id", (run_id,)
            )
        )
        return Run(
            id=run_id,
            project=str(row["project"]),
            model=str(row["model"]),
            task_type=str(row["task_type"]),
            task=str(row["task"]),
            started_at=parse_timestamp(str(row["started_at"])),
            completed_at=(
                parse_timestamp(str(row["completed_at"]))
                if row["completed_at"] is not None
                else None
            ),
            input_tokens=row["input_tokens"],
            output_tokens=row["output_tokens"],
            cost_micros=row["cost_micros"],
            status=RunStatus(str(row["status"])),
            friction_score=row["friction_score"],
            evaluations=evaluations,
            entries=entries,
            artifacts=artifacts,
        )

    @staticmethod
    def _evaluation_from_row(row: sqlite3.Row) -> Evaluation:
        return Evaluation(
            id=int(row["id"]),
            run_id=int(row["run_id"]),
            evaluator=str(row["evaluator"]),
            criterion=str(row["criterion"]),
            score=int(row["score"]),
            notes=str(row["notes"]) if row["notes"] is not None else None,
            created_at=parse_timestamp(str(row["created_at"])),
        )

    @staticmethod
    def _entry_from_row(row: sqlite3.Row) -> RunEntry:
        return RunEntry(
            id=int(row["id"]),
            run_id=int(row["run_id"]),
            kind=EntryKind(str(row["kind"])),
            text=str(row["text"]),
            created_at=parse_timestamp(str(row["created_at"])),
        )

    @staticmethod
    def _artifact_from_row(row: sqlite3.Row) -> Artifact:
        return Artifact(
            id=int(row["id"]),
            run_id=int(row["run_id"]),
            path=str(row["path"]),
            created_at=parse_timestamp(str(row["created_at"])),
        )
