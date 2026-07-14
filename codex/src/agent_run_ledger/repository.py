"""Persistence boundary for the run ledger domain."""

from typing import Protocol

from agent_run_ledger.domain import (
    Artifact,
    Evaluation,
    LedgerError,
    Run,
    RunEntry,
    RunFilter,
)


class RepositoryError(LedgerError):
    """Raised when run data cannot be persisted or retrieved."""


class RunRepository(Protocol):
    """Operations required by the application's use cases."""

    def create_run(self, run: Run) -> Run: ...

    def update_run(self, run: Run) -> Run: ...

    def get_run(self, run_id: int) -> Run: ...

    def list_runs(self, run_filter: RunFilter) -> list[Run]: ...

    def add_evaluation(self, evaluation: Evaluation) -> Evaluation: ...

    def add_entry(self, entry: RunEntry) -> RunEntry: ...

    def add_artifact(self, artifact: Artifact) -> Artifact: ...
