"""Tests that commands refuse to write into the folders that belong to the toolkit."""
import json

import pytest

from gameart import __main__ as cli
from gameart import tools, workspace


@pytest.fixture
def machine(tmp_path, monkeypatch):
    reserved = tmp_path / "test_data"
    reserved.mkdir()
    unity = tmp_path / "unity_test"
    unity.mkdir()
    path = tmp_path / "config" / "machine.json"
    path.parent.mkdir()
    path.write_text(json.dumps({"unity_project": str(unity), "protected_dirs": [str(reserved)]}), encoding="utf-8")
    monkeypatch.setenv(tools.MACHINE_ENV, str(path))
    monkeypatch.delenv(workspace.DEV_ENV, raising=False)
    return tmp_path


def test_a_path_in_the_toolkit_folder_is_refused(machine):
    with pytest.raises(workspace.WorkspaceError, match="belongs to the toolkit"):
        workspace.check_output_path(tools.ROOT / "work" / "out.json")


def test_the_unity_test_project_and_listed_folders_are_refused(machine):
    for folder in ("unity_test", "test_data"):
        with pytest.raises(workspace.WorkspaceError):
            workspace.check_output_path(machine / folder / "a" / "b.png")


def test_a_path_elsewhere_is_allowed(machine):
    assert workspace.check_output_path(machine / "game" / "out.json") == machine / "game" / "out.json"


def test_a_folder_with_the_same_name_prefix_is_not_protected(machine):
    assert workspace.check_output_path(machine / "test_data_game" / "out.json")


def test_dev_mode_lifts_the_guard(machine, monkeypatch):
    monkeypatch.setenv(workspace.DEV_ENV, "1")
    assert workspace.check_output_path(machine / "test_data" / "out.json")


def test_without_a_machine_file_only_the_toolkit_folder_is_protected(tmp_path, monkeypatch):
    monkeypatch.setenv(tools.MACHINE_ENV, str(tmp_path / "missing.json"))
    monkeypatch.delenv(workspace.DEV_ENV, raising=False)
    assert workspace.protected_folders() == [tools.ROOT.resolve()]


def test_a_command_reports_the_refusal_as_a_usage_error(machine, capsys):
    measurements = machine / "m.json"
    measurements.write_text(json.dumps({"asset": "A", "measurements": {}}), encoding="utf-8")

    exit_code = cli.main(
        ["evaluate", "--measurements", str(measurements), "--output", str(machine / "test_data" / "report.json")]
    )

    assert exit_code == cli.EXIT_USAGE
    assert "belongs to the toolkit" in capsys.readouterr().err
    assert not (machine / "test_data" / "report.json").exists()
