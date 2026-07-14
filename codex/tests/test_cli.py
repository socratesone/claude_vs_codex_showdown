from __future__ import annotations

import csv
import json
from pathlib import Path

from click.testing import CliRunner, Result

from agent_run_ledger.cli import cli


def invoke(runner: CliRunner, database: Path, *arguments: str) -> Result:
    return runner.invoke(cli, ["--database", str(database), *arguments])


def create_run(
    runner: CliRunner,
    database: Path,
    *,
    project: str = "ledger",
    agent_model: str = "gpt-5",
    task_type: str = "coding",
    task: str = "Build the feature",
) -> Result:
    return invoke(
        runner,
        database,
        "create",
        "--project",
        project,
        "--agent-model",
        agent_model,
        "--task-type",
        task_type,
        "--task",
        task,
        "--started-at",
        "2026-07-13T10:00:00-06:00",
    )


def assert_success(result: Result) -> None:
    assert result.exit_code == 0, result.output


def test_complete_command_workflow_and_machine_exports(tmp_path: Path) -> None:
    runner = CliRunner()
    database = tmp_path / "ledger.db"

    first = create_run(runner, database, task_type="  Code   Review ")
    assert_success(first)
    assert "Created run 1" in first.output

    second = create_run(
        runner,
        database,
        agent_model="claude",
        task_type="research",
        task="Compare designs",
    )
    assert_success(second)

    assert_success(
        invoke(
            runner,
            database,
            "update",
            "1",
            "--input-tokens",
            "1200",
            "--output-tokens",
            "800",
            "--cost-usd",
            "0.042500",
            "--friction",
            "2",
        )
    )
    assert_success(
        invoke(
            runner,
            database,
            "evaluate",
            "1",
            "--evaluator",
            "human",
            "--criterion",
            "correctness",
            "--score",
            "90",
            "--notes",
            "Solid, with commas\nand Unicode: café",
        )
    )
    assert_success(
        invoke(
            runner,
            database,
            "evaluate",
            "1",
            "--evaluator",
            "critic",
            "--criterion",
            "maintainability",
            "--score",
            "80",
        )
    )
    assert_success(invoke(runner, database, "add-note", "1", "Useful note"))
    assert_success(invoke(runner, database, "add-error", "1", "Recovered error"))

    relative_artifact = Path("artifacts") / "report.json"
    assert_success(invoke(runner, database, "add-artifact", "1", str(relative_artifact)))
    assert_success(
        invoke(
            runner,
            database,
            "complete",
            "1",
            "--at",
            "2026-07-13T18:00:00-06:00",
        )
    )
    assert_success(
        invoke(
            runner,
            database,
            "fail",
            "2",
            "--at",
            "2026-07-13T18:05:00-06:00",
        )
    )

    listed = invoke(runner, database, "list", "--task-type", "CODE REVIEW")
    assert_success(listed)
    assert "gpt-5" in listed.output
    assert "85" in listed.output
    assert "claude" not in listed.output

    compared = invoke(runner, database, "compare", "1", "2")
    assert_success(compared)
    assert "B - A" in compared.output
    assert "input tokens" in compared.output.lower()
    assert "succeeded" in compared.output
    assert "failed" in compared.output

    stats = invoke(runner, database, "stats", "--by", "model")
    assert_success(stats)
    assert "gpt-5" in stats.output
    assert "claude" in stats.output

    json_result = invoke(runner, database, "export", "--format", "json")
    assert_success(json_result)
    payload = json.loads(json_result.output)
    assert payload["schema_version"] == 1
    assert len(payload["runs"]) == 2
    exported_first = next(run for run in payload["runs"] if run["id"] == 1)
    assert exported_first["estimated_cost_usd"] == "0.042500"
    assert exported_first["evaluation_score"] == 85.0
    assert len(exported_first["evaluations"]) == 2
    assert len(exported_first["entries"]) == 2
    assert Path(exported_first["artifacts"][0]["path"]).is_absolute()

    csv_directory = tmp_path / "csv"
    csv_result = invoke(
        runner,
        database,
        "export",
        "--format",
        "csv",
        "--output",
        str(csv_directory),
        "--project",
        "ledger",
    )
    assert_success(csv_result)
    assert {path.name for path in csv_directory.iterdir()} == {
        "runs.csv",
        "evaluations.csv",
        "entries.csv",
        "artifacts.csv",
    }
    with (csv_directory / "runs.csv").open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    assert [row["id"] for row in rows] == ["1", "2"]


def test_update_can_clear_nullable_telemetry(tmp_path: Path) -> None:
    runner = CliRunner()
    database = tmp_path / "ledger.db"
    assert_success(create_run(runner, database))
    assert_success(
        invoke(
            runner,
            database,
            "update",
            "1",
            "--input-tokens",
            "1",
            "--output-tokens",
            "2",
            "--cost-usd",
            "3.000000",
            "--friction",
            "4",
        )
    )
    assert_success(
        invoke(
            runner,
            database,
            "update",
            "1",
            "--clear-input-tokens",
            "--clear-output-tokens",
            "--clear-cost",
            "--clear-friction",
        )
    )

    exported = invoke(runner, database, "export", "--format", "json")
    assert_success(exported)
    run = json.loads(exported.output)["runs"][0]
    assert run["input_tokens"] is None
    assert run["output_tokens"] is None
    assert run["estimated_cost_usd"] is None
    assert run["friction_score"] is None


def test_terminal_transition_is_idempotent_but_immutable(tmp_path: Path) -> None:
    runner = CliRunner()
    database = tmp_path / "ledger.db"
    assert_success(
        create_run(
            runner,
            database,
            task="Historical run",
        )
    )
    completed_at = "2026-07-13T18:00:00-06:00"
    assert_success(invoke(runner, database, "complete", "1", "--at", completed_at))
    assert_success(invoke(runner, database, "complete", "1"))

    changed = invoke(runner, database, "fail", "1")
    assert changed.exit_code == 1
    assert "terminal" in changed.output.lower()


def test_cli_rejects_bad_values_and_missing_runs(tmp_path: Path) -> None:
    runner = CliRunner()
    database = tmp_path / "ledger.db"

    naive_time = create_run(runner, database)
    assert_success(naive_time)
    invalid_timestamp = invoke(
        runner,
        database,
        "complete",
        "1",
        "--at",
        "2026-07-13T18:00:00",
    )
    assert invalid_timestamp.exit_code == 2

    excessive_precision = invoke(
        runner,
        database,
        "update",
        "1",
        "--cost-usd",
        "0.0000001",
    )
    assert excessive_precision.exit_code == 2

    conflicting_patch = invoke(
        runner,
        database,
        "update",
        "1",
        "--input-tokens",
        "5",
        "--clear-input-tokens",
    )
    assert conflicting_patch.exit_code == 2

    missing = invoke(runner, database, "add-note", "999", "No such run")
    assert missing.exit_code == 1
    assert "999" in missing.output
    assert "traceback" not in missing.output.lower()


def test_database_precedence_and_help_do_not_touch_default_location(tmp_path: Path) -> None:
    runner = CliRunner()
    environment_database = tmp_path / "environment.db"
    flag_database = tmp_path / "flag.db"
    xdg_home = tmp_path / "xdg"
    environment = {
        "AGENT_LEDGER_DB": str(environment_database),
        "XDG_DATA_HOME": str(xdg_home),
    }

    help_result = runner.invoke(cli, ["--help"], env=environment)
    assert_success(help_result)
    assert not environment_database.exists()
    assert not xdg_home.exists()

    from_environment = runner.invoke(
        cli,
        [
            "create",
            "--project",
            "env",
            "--agent-model",
            "model",
            "--task-type",
            "test",
            "--task",
            "Use environment",
        ],
        env=environment,
    )
    assert_success(from_environment)
    assert environment_database.exists()

    from_flag = runner.invoke(
        cli,
        [
            "--database",
            str(flag_database),
            "create",
            "--project",
            "flag",
            "--agent-model",
            "model",
            "--task-type",
            "test",
            "--task",
            "Use flag",
        ],
        env=environment,
    )
    assert_success(from_flag)
    assert flag_database.exists()


def test_default_database_uses_xdg_data_home(tmp_path: Path) -> None:
    runner = CliRunner()
    xdg_home = tmp_path / "xdg"
    result = runner.invoke(
        cli,
        [
            "create",
            "--project",
            "default",
            "--agent-model",
            "model",
            "--task-type",
            "test",
            "--task",
            "Use XDG",
        ],
        env={"XDG_DATA_HOME": str(xdg_home), "AGENT_LEDGER_DB": ""},
    )
    assert_success(result)
    assert (xdg_home / "agent-run-ledger" / "ledger.db").exists()
