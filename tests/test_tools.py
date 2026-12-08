import json
import re
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from gameart import __main__ as cli
from gameart import tools

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def machine(tmp_path, monkeypatch):
    path = tmp_path / "config" / "machine.json"
    monkeypatch.setenv(tools.MACHINE_ENV, str(path))
    return path


def run(capsys, *argv):
    exit_code = cli.main(list(argv))
    return exit_code, capsys.readouterr()


def test_without_a_machine_file_the_listing_says_how_to_write_one(machine, capsys):
    exit_code, output = run(capsys, "tools")

    assert exit_code == cli.EXIT_USAGE
    assert "tools --init" in output.err


def test_init_writes_the_machine_file_and_the_listing_reports_what_exists(machine, tmp_path, capsys):
    project = tmp_path / "project"
    project.mkdir()

    exit_code, output = run(
        capsys, "tools", "--init", "--blender", sys.executable, "--unity-project", str(project),
        "--jobs-dir", str(tmp_path / "missing"), "--blender-mcp-port", "9",
    )
    listing = json.loads(output.out)

    assert exit_code == 0
    assert json.loads(machine.read_text(encoding="utf-8"))["blender"] == sys.executable
    assert listing["machine_file"] == str(machine)
    assert listing["programs"]["blender"]["exists"] is True
    assert listing["programs"]["blender"]["version"].startswith("Python")
    assert listing["directories"]["unity_project"]["exists"] is True
    assert listing["directories"]["jobs_dir"]["exists"] is False
    assert listing["running"]["blender_mcp"] == {"port": 9, "open": False}


def test_a_path_is_only_written_with_init(machine, capsys):
    run(capsys, "tools", "--init", "--blender", sys.executable)

    exit_code, output = run(capsys, "tools", "--blender", "other")

    assert exit_code == cli.EXIT_USAGE
    assert "--init" in output.err


def test_the_listing_names_every_command_and_skill(machine, capsys):
    _, output = run(capsys, "tools", "--init", "--blender", sys.executable)
    listing = json.loads(output.out)

    expected = {
        "evaluate", "settings", "gltf-measure", "review-sheet", "critique", "signoff", "job", "tools",
        "blender-start",
    }
    assert expected == set(listing["commands"]["python -m gameart"])
    assert all(listing["commands"]["python -m gameart"].values())
    assert {"measure", "uv", "bake", "export", "retopo", "rig-check"} <= set(listing["commands"]["blender run.py"])
    assert sorted(listing["skills"]) == sorted(path.parent.name for path in (ROOT / "skills").glob("*/SKILL.md"))
    assert all(listing["skills"].values())


def test_the_listing_gives_the_command_line_that_runs_the_cli_from_any_folder(machine, capsys, monkeypatch):
    run(capsys, "tools", "--init", "--blender", sys.executable)

    monkeypatch.setattr(tools.shutil, "which", lambda name: "uv.exe" if name == "uv" else None)
    _, output = run(capsys, "tools")
    assert json.loads(output.out)["invoke"] == f'uv run --project "{ROOT}" python -m gameart'

    monkeypatch.setattr(tools.shutil, "which", lambda name: None)
    _, output = run(capsys, "tools")
    assert json.loads(output.out)["invoke"] == f'"{sys.executable}" -m gameart'


def test_the_toolbox_skill_names_only_skills_that_exist():
    text = (ROOT / "skills" / "toolbox" / "SKILL.md").read_text(encoding="utf-8")
    table = text.split("## 3.")[1].split("## Rules")[0]
    named = set(re.findall(r"`([a-z0-9-]+)`", table))

    assert named == set(tools.skills()) - {"toolbox"}


def test_blender_is_not_started_twice(machine, capsys):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        run(capsys, "tools", "--init", "--blender", sys.executable, "--blender-mcp-port", str(port))

        exit_code, output = run(capsys, "blender-start")

    assert exit_code == 0
    assert json.loads(output.out) == {"started": False, "port": port, "open": True, "note": "The port already answers"}


def test_starting_blender_needs_a_blender_in_the_machine_file(machine, tmp_path, capsys):
    machine.parent.mkdir(parents=True)
    machine.write_text(json.dumps({"blender": str(tmp_path / "missing.exe"), "blender_mcp_port": 9}))

    exit_code, output = run(capsys, "blender-start")

    assert exit_code == cli.EXIT_USAGE
    assert "--blender" in output.err


@pytest.mark.skipif(shutil.which("uv") is None, reason="uv is not installed")
def test_the_invoke_line_runs_from_another_folder(tmp_path):
    completed = subprocess.run(
        ["uv", "run", "--project", str(ROOT), "python", "-m", "gameart", "settings", "--help"],
        cwd=tmp_path, capture_output=True, text=True,
    )

    assert completed.returncode == 0, completed.stderr
    assert "--profile" in completed.stdout
