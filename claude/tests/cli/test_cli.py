"""End-to-end command behavior through main(argv) against a temp-file database."""
import json
import sys

import pytest

from agent_ledger.cli.main import entry, main

CREATE = ("create", "--project", "ledger", "--agent", "claude-x", "--task", "build the exporter")


@pytest.fixture
def db_path(tmp_path):
    return str(tmp_path / "ledger.db")


@pytest.fixture
def cli(db_path, capsys):
    def run(*argv):
        code = main([*argv, "--db", db_path])
        out, err = capsys.readouterr()
        return code, out, err

    return run


class TestCreate:
    def test_create_confirms_with_the_new_id(self, cli):
        code, out, err = cli(*CREATE)
        assert (code, err) == (0, "")
        assert out.strip() == "Created run 1"
        assert cli(*CREATE)[1].strip() == "Created run 2"

    def test_create_accepts_all_optional_fields(self, cli):
        code, _, _ = cli(
            *CREATE,
            "--task-type", "feature",
            "--started-at", "2026-07-01T12:00:00Z",
            "--cost", "0.85",
            "--input-tokens", "100",
            "--output-tokens", "50",
            "--friction", "2",
        )
        assert code == 0

    def test_missing_required_flag_is_a_usage_error(self, db_path, capsys):
        with pytest.raises(SystemExit) as excinfo:
            main(["create", "--project", "p", "--db", db_path])
        assert excinfo.value.code == 2
        assert "usage" in capsys.readouterr().err

    @pytest.mark.parametrize(
        "extra",
        [
            ("--friction", "abc"),
            ("--cost", "abc"),
            ("--started-at", "not-a-date"),
            ("--input-tokens", "1.5"),
        ],
    )
    def test_malformed_values_are_usage_errors(self, db_path, capsys, extra):
        with pytest.raises(SystemExit) as excinfo:
            main([*CREATE, "--db", db_path, *extra])
        assert excinfo.value.code == 2
        capsys.readouterr()

    def test_domain_rule_violations_exit_one(self, cli):
        code, out, err = cli(*CREATE, "--friction", "9")
        assert code == 1
        assert out == ""
        assert err.startswith("error:")
        assert "friction" in err


class TestShow:
    def test_show_renders_the_run_detail(self, cli):
        cli(*CREATE)
        code, out, _ = cli("show", "1")
        assert code == 0
        assert "Run 1: running" in out
        assert "ledger" in out

    def test_show_unknown_run_exits_one_with_stderr(self, cli):
        code, out, err = cli("show", "999")
        assert code == 1
        assert out == ""
        assert "error: run 999 not found" in err


class TestList:
    def test_empty_ledger_lists_nothing(self, cli):
        code, out, _ = cli("list")
        assert code == 0
        assert "No runs match." in out

    def test_list_shows_created_runs_and_filters_by_project(self, cli):
        cli(*CREATE)
        cli("create", "--project", "other", "--agent", "gpt", "--task", "different work")
        _, everything, _ = cli("list")
        assert "ledger" in everything and "other" in everything
        _, filtered, _ = cli("list", "--project", "other")
        assert "other" in filtered and "claude-x" not in filtered

    def test_list_filters_by_status(self, cli):
        cli(*CREATE)
        assert "claude-x" in cli("list", "--status", "running")[1]
        assert "No runs match." in cli("list", "--status", "failed")[1]

    def test_invalid_status_choice_is_a_usage_error(self, db_path, capsys):
        with pytest.raises(SystemExit) as excinfo:
            main(["list", "--status", "flying", "--db", db_path])
        assert excinfo.value.code == 2
        capsys.readouterr()


class TestDatetimeInputs:
    def test_z_suffix_and_naive_inputs_normalize_to_utc(self, cli):
        cli(*CREATE, "--started-at", "2026-07-01T12:00:00Z")
        cli(*CREATE, "--started-at", "2026-07-01 12:00:00")
        assert "2026-07-01 12:00 UTC" in cli("show", "1")[1]
        assert "2026-07-01 12:00 UTC" in cli("show", "2")[1]

    def test_date_only_means_midnight_utc(self, cli):
        cli(*CREATE, "--started-at", "2026-07-01")
        assert "2026-07-01 00:00 UTC" in cli("show", "1")[1]

    def test_offset_datetimes_convert_to_utc(self, cli):
        cli(*CREATE, "--started-at", "2026-07-01T17:30:00+05:30")
        assert "2026-07-01 12:00 UTC" in cli("show", "1")[1]


class TestFinishFamily:
    def test_complete_marks_succeeded_with_duration(self, cli):
        cli(*CREATE, "--started-at", "2026-07-01T12:00:00Z")
        code, out, _ = cli(
            "complete", "1",
            "--completed-at", "2026-07-01T12:12:04Z",
            "--cost", "1.07",
            "--friction", "2",
        )
        assert code == 0
        assert "Run 1 marked succeeded" in out
        assert "12m 04s" in out
        detail = cli("show", "1")[1]
        assert "succeeded" in detail and "1.07" in detail

    def test_fail_with_error_records_an_error_note(self, cli):
        cli(*CREATE)
        code, out, _ = cli("fail", "1", "--error", "rate limit after 40m")
        assert code == 0 and "Run 1 marked failed" in out
        detail = cli("show", "1")[1]
        assert "[error]" in detail and "rate limit after 40m" in detail

    def test_finish_supports_cancelled_and_incomplete(self, cli):
        cli(*CREATE)
        cli(*CREATE)
        assert "Run 1 marked cancelled" in cli("finish", "1", "--status", "cancelled")[1]
        assert "Run 2 marked incomplete" in cli("finish", "2", "--status", "incomplete")[1]

    def test_finish_rejects_running_as_a_choice(self, db_path, capsys):
        with pytest.raises(SystemExit) as excinfo:
            main(["finish", "1", "--status", "running", "--db", db_path])
        assert excinfo.value.code == 2
        capsys.readouterr()

    def test_refinishing_needs_force(self, cli):
        cli(*CREATE)
        cli("complete", "1")
        code, _, err = cli("fail", "1")
        assert code == 1 and "already finished" in err
        assert cli("fail", "1", "--force")[0] == 0
        assert "failed" in cli("show", "1")[1]

    def test_completion_before_start_exits_one(self, cli):
        cli(*CREATE, "--started-at", "2026-07-01T12:00:00Z")
        code, _, err = cli("complete", "1", "--completed-at", "2026-07-01T11:00:00Z")
        assert code == 1 and "completed_at" in err

    def test_finishing_a_missing_run_exits_one(self, cli):
        code, _, err = cli("complete", "42")
        assert code == 1 and "run 42 not found" in err


class TestUpdate:
    def test_update_changes_only_the_provided_fields(self, cli):
        cli(*CREATE, "--friction", "3")
        code, out, _ = cli("update", "1", "--cost", "0.42", "--input-tokens", "12000")
        assert code == 0 and "Updated run 1" in out
        detail = cli("show", "1")[1]
        assert "0.42" in detail and "12,000" in detail
        friction_line = next(line for line in detail.splitlines() if "friction" in line)
        assert friction_line.endswith("3"), "untouched field must survive a partial update"

    def test_update_with_no_flags_exits_one(self, cli):
        cli(*CREATE)
        code, _, err = cli("update", "1")
        assert code == 1 and "nothing to update" in err

    def test_update_clears_task_type_with_an_empty_string(self, cli):
        cli(*CREATE, "--task-type", "feature")
        assert "feature" in cli("show", "1")[1]
        cli("update", "1", "--task-type", "")
        assert "feature" not in cli("show", "1")[1]

    def test_update_unknown_run_exits_one(self, cli):
        code, _, err = cli("update", "999", "--cost", "1")
        assert code == 1 and "not found" in err


class TestEval:
    def test_eval_attaches_and_confirms(self, cli):
        cli(*CREATE)
        code, out, _ = cli(
            "eval", "1",
            "--evaluator", "rubric-v2",
            "--score", "87",
            "--criteria", "correctness",
            "--notes", "solid",
        )
        assert code == 0
        assert "score 87" in out
        assert "87 by rubric-v2 (correctness) — solid" in cli("show", "1")[1]

    def test_multiple_evaluations_average_in_views(self, cli):
        cli(*CREATE)
        cli("eval", "1", "--evaluator", "a", "--score", "80")
        cli("eval", "1", "--evaluator", "b", "--score", "90")
        assert "85.0 (2)" in cli("show", "1")[1]

    def test_boundary_score_passes_and_out_of_range_fails(self, cli):
        cli(*CREATE)
        assert cli("eval", "1", "--evaluator", "a", "--score", "100")[0] == 0
        code, _, err = cli("eval", "1", "--evaluator", "a", "--score", "101")
        assert code == 1 and "score" in err

    def test_fractional_score_is_a_usage_error(self, db_path, capsys):
        with pytest.raises(SystemExit) as excinfo:
            main(["eval", "1", "--evaluator", "a", "--score", "87.5", "--db", db_path])
        assert excinfo.value.code == 2
        capsys.readouterr()

    def test_evaluating_a_missing_run_exits_one(self, cli):
        code, _, err = cli("eval", "5", "--evaluator", "a", "--score", "50")
        assert code == 1 and "run 5 not found" in err


def test_nan_cost_parses_as_decimal_but_fails_domain_rules(cli):
    code, _, err = cli(*CREATE, "--cost", "NaN")
    assert code == 1
    assert "cost" in err


class TestAnnotations:
    def test_note_and_error_commands_attach_their_kinds(self, cli):
        cli(*CREATE)
        assert "Added note to run 1" in cli("note", "1", "user restarted the agent twice")[1]
        assert "Added error to run 1" in cli("error", "1", "TypeError in exporter")[1]
        detail = cli("show", "1")[1]
        assert "[note]" in detail and "user restarted the agent twice" in detail
        assert "[error]" in detail and "TypeError in exporter" in detail

    def test_artifact_attaches_a_verbatim_path(self, cli):
        cli(*CREATE)
        assert "Added artifact to run 1" in cli("artifact", "1", "./transcripts/run1.json")[1]
        assert "./transcripts/run1.json" in cli("show", "1")[1]

    def test_annotating_a_missing_run_exits_one(self, cli):
        assert cli("note", "9", "x")[0] == 1
        assert cli("error", "9", "x")[0] == 1
        assert cli("artifact", "9", "p")[0] == 1


class TestCompare:
    def test_compare_highlights_differences(self, cli):
        cli(*CREATE, "--started-at", "2026-07-01T12:00:00Z", "--cost", "0.85")
        cli(
            "create", "--project", "ledger", "--agent", "gpt-x", "--task", "same work",
            "--started-at", "2026-07-01T13:00:00Z", "--cost", "1.42",
        )
        code, out, _ = cli("compare", "1", "2")
        assert code == 0
        assert "Compare run 1 vs run 2" in out
        assert "* differs" in out  # agent row
        assert "* +0.57" in out
        assert "same" in out  # project row

    def test_compare_missing_run_exits_one(self, cli):
        cli(*CREATE)
        code, _, err = cli("compare", "1", "99")
        assert code == 1 and "run 99 not found" in err


class TestStats:
    def test_stats_by_agent_and_its_model_alias(self, cli):
        cli(*CREATE)
        cli("complete", "1")
        for by in ("agent", "model"):
            code, out, _ = cli("stats", "--by", by)
            assert code == 0
            assert "GROUP" in out and "claude-x" in out

    def test_stats_by_task_type_shows_the_none_group(self, cli):
        cli(*CREATE)
        cli(*CREATE, "--task-type", "feature")
        _, out, _ = cli("stats", "--by", "task-type")
        assert "(none)" in out and "feature" in out

    def test_stats_respect_filters(self, cli):
        cli(*CREATE)
        cli("create", "--project", "other", "--agent", "gpt", "--task", "t")
        _, out, _ = cli("stats", "--by", "agent", "--project", "other")
        assert "gpt" in out and "claude-x" not in out

    def test_stats_require_a_group_key(self, db_path, capsys):
        with pytest.raises(SystemExit) as excinfo:
            main(["stats", "--db", db_path])
        assert excinfo.value.code == 2
        capsys.readouterr()

    def test_stats_on_an_empty_ledger_is_fine(self, cli):
        code, out, _ = cli("stats", "--by", "agent")
        assert code == 0 and "No runs match." in out


class TestExport:
    def test_json_export_to_stdout(self, cli):
        cli(*CREATE)
        code, out, _ = cli("export", "--format", "json")
        assert code == 0
        assert json.loads(out)[0]["project"] == "ledger"

    def test_csv_export_to_stdout(self, cli):
        cli(*CREATE)
        _, out, _ = cli("export", "--format", "csv")
        lines = out.splitlines()
        assert lines[0].startswith("id,project,agent")
        assert len(lines) == 2

    def test_export_writes_to_a_file(self, cli, tmp_path):
        cli(*CREATE)
        target = tmp_path / "runs.json"
        code, out, _ = cli("export", "--format", "json", "-o", str(target))
        assert code == 0
        assert str(target) in out
        assert json.loads(target.read_text())[0]["project"] == "ledger"

    def test_export_respects_filters(self, cli):
        cli(*CREATE)
        cli("create", "--project", "other", "--agent", "gpt", "--task", "t")
        data = json.loads(cli("export", "--format", "json", "--project", "other")[1])
        assert [run["project"] for run in data] == ["other"]

    def test_export_requires_a_format(self, db_path, capsys):
        with pytest.raises(SystemExit) as excinfo:
            main(["export", "--db", db_path])
        assert excinfo.value.code == 2
        capsys.readouterr()


class TestFullLifecycle:
    def test_create_annotate_evaluate_complete_show_export(self, cli):
        cli(*CREATE, "--started-at", "2026-07-01T12:00:00Z", "--input-tokens", "1000")
        cli("note", "1", "went smoothly")
        cli("eval", "1", "--evaluator", "rubric", "--score", "90")
        cli(
            "complete", "1",
            "--completed-at", "2026-07-01T12:30:00Z",
            "--cost", "0.30",
            "--friction", "1",
            "--output-tokens", "500",
        )
        detail = cli("show", "1")[1]
        assert "succeeded" in detail
        assert "30m 00s" in detail
        assert "90.0 (1)" in detail
        (data,) = json.loads(cli("export", "--format", "json")[1])
        assert data["status"] == "succeeded"
        assert data["cost"] == "0.30"
        assert data["eval_score_avg"] == 90.0
        assert data["notes"][0]["text"] == "went smoothly"


def test_console_entry_point_reads_argv_and_exits_with_the_code(db_path, capsys, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["agent-ledger", "list", "--db", db_path])
    with pytest.raises(SystemExit) as excinfo:
        entry()
    assert excinfo.value.code == 0
    assert "No runs match." in capsys.readouterr().out


class TestDbResolution:
    def test_flag_beats_environment(self, tmp_path, capsys, monkeypatch):
        flag_db, env_db = tmp_path / "flag.db", tmp_path / "env.db"
        monkeypatch.setenv("AGENT_LEDGER_DB", str(env_db))
        assert main([*CREATE, "--db", str(flag_db)]) == 0
        capsys.readouterr()
        assert flag_db.exists() and not env_db.exists()

    def test_environment_beats_default(self, tmp_path, capsys, monkeypatch):
        env_db = tmp_path / "env.db"
        monkeypatch.setenv("AGENT_LEDGER_DB", str(env_db))
        assert main(list(CREATE)) == 0
        capsys.readouterr()
        assert env_db.exists()

    def test_blank_environment_falls_back_to_home_default(self, tmp_path, capsys, monkeypatch):
        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.setenv("AGENT_LEDGER_DB", "  ")
        assert main(list(CREATE)) == 0
        capsys.readouterr()
        assert (tmp_path / ".agent-ledger" / "ledger.db").exists()

    def test_nested_database_directories_are_created(self, tmp_path, capsys):
        deep = tmp_path / "a" / "b" / "ledger.db"
        assert main([*CREATE, "--db", str(deep)]) == 0
        capsys.readouterr()
        assert deep.exists()
